from __future__ import annotations

import argparse
import contextlib
import copy
import json
import logging
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

from roulette import concept as concept_module
from roulette import deliver as deliver_module
from roulette import match as match_module
from roulette import state
from roulette.concept import providers
from roulette.concept.providers import file as file_provider
from roulette.config import Config, config_path, data_dir, load_config
from roulette.deliver import link, youtube
from roulette.match import search_ytm
from roulette.types import (
    Concept,
    Dropped,
    MatchedTrack,
    MatchResult,
    NotEnoughTracks,
    Playlist,
    RouletteError,
)

log = logging.getLogger("roulette")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="roulette")
    commands = parser.add_subparsers(dest="command", required=True)

    make = commands.add_parser("make")
    make.add_argument("--concept", metavar="PATH")
    make.add_argument("--date", dest="run_date")
    make.add_argument("--force", action="store_true")
    make.add_argument("--mode", choices=("link", "library"))
    make.add_argument("--no-send", action="store_true")
    make.add_argument("--json", action="store_true")

    preview = commands.add_parser("preview")
    preview.add_argument("--concept", metavar="PATH")

    commands.add_parser("prompt")

    concept = commands.add_parser("concept")
    concept.add_argument("--provider")
    concept.add_argument("-o", "--output", metavar="FILE")

    resend = commands.add_parser("resend")
    resend.add_argument("--date", dest="run_date")

    history = commands.add_parser("history")
    history.add_argument("-n", type=int, default=20)
    history.add_argument("--json", action="store_true")

    commands.add_parser("links")

    doctor = commands.add_parser("doctor")
    doctor.add_argument("--json", action="store_true")
    doctor.add_argument("--offline", action="store_true")
    doctor.add_argument("--deep", action="store_true")

    init = commands.add_parser("init")
    init.add_argument("--yes", action="store_true")
    init.add_argument("--providers")
    init.add_argument("--mode", choices=("link", "library"))
    init.add_argument("--slack", action="store_true")
    init.add_argument("--force", action="store_true")

    schedule = commands.add_parser("schedule")
    schedule.add_argument("--time", default="06:58")
    action = schedule.add_mutually_exclusive_group()
    action.add_argument("--install", action="store_true")
    action.add_argument("--uninstall", action="store_true")
    return parser


def _today(value: str | None) -> str:
    if value is None:
        return date.today().isoformat()
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise RouletteError(f"invalid date {value!r}; use YYYY-MM-DD") from exc


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stage(record: state.RunRecord, name: str, status: str, error: str = "") -> None:
    record.stages[name] = {"status": status, "error": error, "timestamp": _timestamp()}
    state.save(record)


def _restore_concept(raw: dict[str, Any] | None) -> Concept:
    if raw is None:
        raise RouletteError("run record has no saved concept")
    concept = concept_module.parse_concept(raw)
    concept.provider = str(raw.get("provider") or "")
    concept.model = str(raw.get("model") or "")
    concept.label = str(raw.get("label") or "")
    concept.fallback_reasons = [str(item) for item in raw.get("fallback_reasons") or []]
    return concept


def _restore_match(record: state.RunRecord) -> MatchResult:
    return MatchResult(
        [MatchedTrack(**item) for item in record.matched_tracks],
        [Dropped(**item) for item in record.dropped],
    )


def _restore_playlist(raw: dict[str, Any] | None) -> Playlist:
    if raw is None:
        raise RouletteError("run record has no saved playlist")
    return Playlist(**raw)


def _emit_record(record: state.RunRecord, as_json: bool) -> None:
    if as_json:
        print(json.dumps(record.to_dict(), separators=(",", ":")))
    elif record.playlist:
        print(record.playlist.get("url", ""))


def _make(args: argparse.Namespace) -> int:
    config = load_config()
    if args.mode:
        config.mode = args.mode
    run_date = _today(args.run_date)
    record = None if args.force else state.load(run_date)
    if record is None:
        record = state.RunRecord(run_date)
    if state.next_unfinished_stage(record) is None:
        _emit_record(record, args.json)
        return 0

    if record.stages["concept"]["status"] != "done":
        try:
            concept = (
                file_provider.load(args.concept)
                if args.concept is not None
                else concept_module.generate(
                    config,
                    today=run_date,
                    recent_genres=state.recent_genres(config.recent_genres),
                )
            )
            record.concept = concept.to_dict()
            _stage(record, "concept", "done")
        except RouletteError as exc:
            _stage(record, "concept", "failed", str(exc))
            if args.json:
                _emit_record(record, True)
            print(str(exc), file=sys.stderr)
            return 1
    else:
        concept = _restore_concept(record.concept)

    if record.stages["match"]["status"] != "done":
        try:
            result = match_module.match_concept(concept, config)
            record.matched_tracks = [asdict(track) for track in result.tracks]
            record.dropped = [asdict(item) for item in result.dropped]
            _stage(record, "match", "done")
        except NotEnoughTracks as exc:
            _stage(record, "match", "failed", str(exc))
            if args.json:
                _emit_record(record, True)
            print(str(exc), file=sys.stderr)
            return 3
        except RouletteError as exc:
            _stage(record, "match", "failed", str(exc))
            if args.json:
                _emit_record(record, True)
            print(str(exc), file=sys.stderr)
            return 2
    else:
        result = _restore_match(record)

    if record.stages["playlist"]["status"] != "done":
        try:
            playlist = deliver_module.deliver(concept, result, config)
            record.playlist = asdict(playlist)
            _stage(record, "playlist", "done")
        except Exception as exc:
            _stage(record, "playlist", "failed", str(exc))
            if args.json:
                _emit_record(record, True)
            print(str(exc), file=sys.stderr)
            return 2
    else:
        playlist = _restore_playlist(record.playlist)

    terminal_just_sent = False
    if record.stages["delivered"]["status"] != "done":
        if args.no_send:
            _stage(record, "delivered", "done")
        else:
            pending = [name for name in config.outputs if not record.outputs_sent.get(name)]
            retry_config = copy.copy(config)
            retry_config.outputs = pending
            text = deliver_module.message(concept, result, playlist, config)
            redirect = contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext()
            try:
                with redirect:
                    sent = deliver_module.send_outputs(text, retry_config)
            except Exception as exc:
                error = f"delivery failed: {exc}"
                _stage(record, "delivered", "failed", error)
                if args.json:
                    _emit_record(record, True)
                print(error, file=sys.stderr)
                return 2
            record.outputs_sent.update(sent)
            failed = [name for name in config.outputs if not record.outputs_sent.get(name)]
            if failed:
                error = "delivery failed for: " + ", ".join(failed)
                _stage(record, "delivered", "failed", error)
                if args.json:
                    _emit_record(record, True)
                print(error, file=sys.stderr)
                return 2
            _stage(record, "delivered", "done")
            terminal_just_sent = not args.json and "terminal" in pending
    if not terminal_just_sent:
        _emit_record(record, args.json)
    return 0


def _get_concept(config: Config, path: str | None, today: str | None = None) -> Concept:
    if path is not None:
        return file_provider.load(path)
    run_date = today or date.today().isoformat()
    return concept_module.generate(
        config,
        today=run_date,
        recent_genres=state.recent_genres(config.recent_genres),
    )


def _preview(args: argparse.Namespace) -> int:
    config = load_config()
    concept = _get_concept(config, args.concept)
    result = match_module.match_concept(concept, config)
    headers = ("Seed artist", "Seed title", "Found title", "Found artist", "Score", "Source", "Reason")
    rows = [headers]
    rows.extend(
        (
            item.artist,
            item.title,
            item.found_title,
            item.found_artist,
            f"{item.score:.3f}",
            item.source,
            item.reason,
        )
        for item in result.tracks
    )
    widths = [max(len(str(row[index])) for row in rows) for index in range(len(headers))]
    for row in rows:
        print("  ".join(str(value).ljust(widths[index]) for index, value in enumerate(row)).rstrip())
    for item in result.dropped:
        print(f"DROPPED  {item.artist}  {item.title}  {item.reason}")
    return 0


def _prompt(_: argparse.Namespace) -> int:
    config = load_config()
    print(
        concept_module.build_prompt(
            today=date.today(),
            recent_genres=state.recent_genres(config.recent_genres),
            taste=config.taste,
        )
    )
    print("Paste the JSON answer back with: roulette make --concept -")
    return 0


def _concept(args: argparse.Namespace) -> int:
    config = load_config()
    if args.provider:
        if args.provider not in config.provider:
            raise RouletteError(f"unknown provider {args.provider!r}")
        config.providers = [args.provider]
    concept = _get_concept(config, None)
    payload = json.dumps(concept.to_dict(), indent=2) + "\n"
    if args.output:
        try:
            Path(args.output).expanduser().write_text(payload)
        except OSError as exc:
            raise RouletteError(f"cannot write concept file {args.output}: {exc}") from exc
    print(payload, end="")
    return 0


def _find_resend_record(run_date: str | None) -> state.RunRecord:
    if run_date:
        record = state.load(_today(run_date))
        if record is None:
            raise RouletteError(f"no run found for {run_date}")
        return record
    records = [item for item in state.list_runs() if item.stages["delivered"]["status"] != "done"]
    if not records:
        raise RouletteError("no undelivered run found")
    return records[0]


def _resend(args: argparse.Namespace) -> int:
    config = load_config()
    record = _find_resend_record(args.run_date)
    if record.stages["playlist"]["status"] != "done":
        raise RouletteError(f"run {record.date} has no completed playlist")
    concept = _restore_concept(record.concept)
    result = _restore_match(record)
    playlist = _restore_playlist(record.playlist)
    pending = [name for name in config.outputs if not record.outputs_sent.get(name)]
    if not pending:
        _stage(record, "delivered", "done")
        print(playlist.url)
        return 0
    retry_config = copy.copy(config)
    retry_config.outputs = pending
    try:
        record.outputs_sent.update(deliver_module.send_outputs(deliver_module.message(concept, result, playlist, config), retry_config))
    except Exception as exc:
        error = f"delivery failed: {exc}"
        _stage(record, "delivered", "failed", error)
        print(error, file=sys.stderr)
        return 2
    failed = [name for name in config.outputs if not record.outputs_sent.get(name)]
    if failed:
        error = "delivery failed for: " + ", ".join(failed)
        _stage(record, "delivered", "failed", error)
        print(error, file=sys.stderr)
        return 2
    _stage(record, "delivered", "done")
    print(playlist.url)
    return 0


def _history(args: argparse.Namespace) -> int:
    records = state.list_runs(args.n)
    rows = []
    for record in records:
        concept = record.concept or {}
        playlist = record.playlist or {}
        rows.append(
            {
                "date": record.date,
                "model": concept.get("label") or concept.get("model") or concept.get("provider") or "",
                "genre": concept.get("genre", ""),
                "kept": len(record.matched_tracks),
                "dropped": len(record.dropped),
                "mode": playlist.get("mode", ""),
                "url": playlist.get("url", ""),
                "delivered": record.stages["delivered"]["status"],
            }
        )
    if args.json:
        print(json.dumps(rows, separators=(",", ":")))
        return 0
    table = [("date", "model", "genre", "kept/dropped", "mode", "url", "delivered")]
    table.extend(
        (row["date"], row["model"], row["genre"], f"{row['kept']}/{row['dropped']}", row["mode"], row["url"], row["delivered"])
        for row in rows
    )
    _print_table(table)
    return 0


def _links(_: argparse.Namespace) -> int:
    now = datetime.now(timezone.utc)
    rows: list[tuple[Any, ...]] = [("date", "age", "state", "tracks")]
    for record in state.list_runs():
        playlist = record.playlist or {}
        if playlist.get("mode") != "link" or not playlist.get("playlist_id"):
            continue
        query = urllib.parse.parse_qs(urllib.parse.urlparse(str(playlist.get("url") or "")).query)
        first_id = (query.get("v") or [""])[0]
        tracks = link.resolve_queue(str(playlist["playlist_id"]), first_id)
        alive = bool(tracks)
        state.record_link_check(record, alive, len(tracks), now)
        state.save(record)
        age = (now.date() - date.fromisoformat(record.date)).days
        rows.append((record.date, age, "alive" if alive else "dead", len(tracks)))
    _print_table(rows)
    return 0


def _print_table(rows: list[tuple[Any, ...]]) -> None:
    widths = [max(len(str(row[index])) for row in rows) for index in range(len(rows[0]))]
    for row in rows:
        print("  ".join(str(value).ljust(widths[index]) for index, value in enumerate(row)).rstrip())


def _check_data_dir() -> tuple[bool, str]:
    directory = data_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(prefix=".doctor-", dir=directory)
        os.close(descriptor)
        Path(name).unlink()
    except OSError as exc:
        return False, f"data directory is not writable ({directory}): {exc}; fix its permissions"
    return True, f"data directory is writable: {directory}"


def _doctor_results(config: Config, offline: bool, deep: bool = False) -> list[dict[str, str]]:
    checks: list[dict[str, str]] = []

    def add(status: str, name: str, detail: str) -> None:
        checks.append({"status": status, "check": name, "detail": detail})

    path = config_path()
    add("OK" if path.exists() else "WARN", "config", f"using {path}" if path.exists() else "defaults in use; run `roulette init`")
    writable, detail = _check_data_dir()
    add("OK" if writable else "FAIL", "data", detail)

    if offline:
        for name in config.providers:
            add("WARN", f"provider {name}", "not checked offline; run `roulette doctor`")
    else:
        provider_results: list[tuple[str, bool, str]] = []
        for name in config.providers:
            pc = config.provider.get(name)
            if pc and deep:
                ok, reason = providers.deep_check(pc)
            else:
                ok, reason = providers.check(pc) if pc else (False, f"missing [concept.{name}] config")
            provider_results.append((name, ok, reason))
        any_ok = any(ok for _, ok, _ in provider_results)
        for index, (name, ok, reason) in enumerate(provider_results):
            later_ok = any(item[1] for item in provider_results[index + 1 :])
            unverified = ok and "not verified until" in reason
            retired = not ok and "(model_retired)" in reason
            status = "FAIL" if retired else ("WARN" if unverified else ("OK" if ok else ("WARN" if later_ok or any_ok else "FAIL")))
            add(status, f"provider {name}", reason)

    if "ytm" in config.search:
        if offline:
            add("WARN", "ytm search", "not checked offline; run `roulette doctor`")
        else:
            try:
                answered = bool(search_ytm.search("The Clean Tally Ho", 1))
                add("OK" if answered else "FAIL", "ytm search", "search answered" if answered else "no result; check the network")
            except Exception as exc:
                add("FAIL", "ytm search", f"search failed: {exc}; check the network and ytmusicapi")
    if "ytdlp" in config.search:
        installed = shutil.which("yt-dlp") is not None
        add("OK" if installed else "FAIL", "yt-dlp", "installed" if installed else "not installed; run `brew install yt-dlp`")

    if offline:
        add("WARN", "temporary link", "not checked offline; run `roulette doctor`")
    else:
        try:
            list_id, url = link.mint_link(["dQw4w9WgXcQ"])
            first = (urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("v") or [""])[0]
            resolved = link.resolve_queue(list_id, first)
            add("OK" if resolved else "FAIL", "temporary link", "minted and resolved" if resolved else "minted but did not resolve; YouTube may have changed")
        except Exception as exc:
            add("FAIL", "temporary link", f"failed: {exc}; check the network")

    if config.mode == "library":
        if offline:
            add("WARN", "library", "not checked offline; run `roulette doctor`")
        else:
            ok, reason = youtube.check(config)
            add("OK" if ok and "7 days" not in reason else ("WARN" if ok else "FAIL"), "library", reason)
    if "slack" in config.outputs:
        present = bool(config.slack_webhook_url)
        add("OK" if present else "FAIL", "Slack", f"{config.slack_webhook_env} is set" if present else f"export {config.slack_webhook_env}=... then rerun doctor")
    if "file" in config.outputs:
        output = str(config.raw.get("deliver", {}).get("file", {}).get("path", "")).strip()
        add("OK" if output else "FAIL", "file output", f"writes to {output}" if output else "set [deliver.file].path in the config")
    return checks


def _doctor(args: argparse.Namespace) -> int:
    if args.offline and args.deep:
        raise RouletteError("--deep cannot be combined with --offline")
    results = _doctor_results(load_config(), args.offline, args.deep)
    if args.json:
        print(json.dumps(results, separators=(",", ":")))
    else:
        for item in results:
            print(f"{item['status']} {item['check']}: {item['detail']}")
    return 1 if any(item["status"] == "FAIL" for item in results) else 0


def _toml_array(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value) for value in values) + "]"


def _init(args: argparse.Namespace) -> int:
    path = config_path()
    if path.exists() and not args.force:
        raise RouletteError(f"config already exists at {path}; use --force to replace it")
    defaults = load_config(Path("/__roulette_missing_config__"))
    working = []
    for name in defaults.providers:
        pc = defaults.provider.get(name)
        if pc and providers.check(pc)[0]:
            working.append(name)
    if args.providers:
        selected = [name.strip() for name in args.providers.split(",") if name.strip()]
        unavailable = [name for name in selected if name not in working]
        if unavailable:
            raise RouletteError("provider is not working: " + ", ".join(unavailable))
    elif args.yes:
        selected = working
    else:
        offered = ",".join(working)
        raw = input(f"Providers in order [{offered}]: ").strip()
        selected = [name.strip() for name in (raw or offered).split(",") if name.strip()]
    if not selected:
        raise RouletteError("no working concept provider found; sign in to one and run `roulette doctor`")
    mode = args.mode or ("link" if args.yes else (input("Delivery mode [link/library] (link): ").strip() or "link"))
    if mode not in ("link", "library"):
        raise RouletteError("delivery mode must be link or library")
    slack = args.slack
    if not args.yes and not args.slack:
        slack = input("Post to Slack? [y/N]: ").strip().casefold() in ("y", "yes")
    outputs = ["terminal"] + (["slack"] if slack else [])
    payload = f"[concept]\nproviders = {_toml_array(selected)}\n\n[deliver]\nmode = {json.dumps(mode)}\noutputs = {_toml_array(outputs)}\n"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload)
    except OSError as exc:
        raise RouletteError(f"cannot write config {path}: {exc}") from exc
    print(f"Wrote {path}")
    if slack:
        env_name = defaults.slack_webhook_env
        print(f"export {env_name}='https://hooks.slack.com/services/...'")
    if mode == "library":
        guide = Path(__file__).resolve().parents[2] / "docs" / "library-setup.md"
        if guide.exists():
            print(guide.read_text())
        if not args.yes and input("Run YouTube sign-in setup now? [y/N]: ").strip().casefold() in ("y", "yes"):
            youtube.setup(load_config())
    return _doctor(argparse.Namespace(json=False, offline=False, deep=False))


def _schedule_text(time_value: str) -> tuple[str, Path | None]:
    try:
        hour_text, minute_text = time_value.split(":", 1)
        hour, minute = int(hour_text), int(minute_text)
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError
    except ValueError as exc:
        raise RouletteError(f"invalid time {time_value!r}; use HH:MM") from exc
    executable = Path(sys.argv[0]).resolve()
    if platform.system() == "Darwin":
        logs = data_dir() / "logs"
        plist = f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.music-roulette.daily</string>
  <key>ProgramArguments</key><array><string>{executable}</string><string>make</string></array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>{hour}</integer><key>Minute</key><integer>{minute}</integer></dict>
  <key>StandardOutPath</key><string>{logs / 'roulette.out.log'}</string>
  <key>StandardErrorPath</key><string>{logs / 'roulette.err.log'}</string>
</dict></plist>'''
        return plist, Path.home() / "Library" / "LaunchAgents" / "com.music-roulette.daily.plist"
    return f"{minute} {hour} * * * {executable} make", None


def _schedule(args: argparse.Namespace) -> int:
    text, plist_path = _schedule_text(args.time)
    if args.uninstall:
        if plist_path is None:
            raise RouletteError("automatic uninstall is available only for launchd on macOS")
        if plist_path.exists():
            subprocess.run(["launchctl", "unload", str(plist_path)], check=False)
            plist_path.unlink()
        print(f"Removed {plist_path}")
        return 0
    print(text)
    if args.install:
        if plist_path is None:
            raise RouletteError("on Linux, add the printed line to crontab")
        plist_path.parent.mkdir(parents=True, exist_ok=True)
        (data_dir() / "logs").mkdir(parents=True, exist_ok=True)
        plist_path.write_text(text + "\n")
        subprocess.run(["launchctl", "load", str(plist_path)], check=True)
        print(f"Installed {plist_path}")
    return 0


_COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "make": _make,
    "preview": _preview,
    "prompt": _prompt,
    "concept": _concept,
    "resend": _resend,
    "history": _history,
    "links": _links,
    "doctor": _doctor,
    "init": _init,
    "schedule": _schedule,
}


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    args = _parser().parse_args(argv)
    try:
        return _COMMANDS[args.command](args)
    except RouletteError as exc:
        if os.environ.get("ROULETTE_DEBUG") == "1":
            raise
        print(str(exc).replace("\n", " "), file=sys.stderr)
        return 1
    except Exception as exc:
        if os.environ.get("ROULETTE_DEBUG") == "1":
            raise
        print(str(exc).replace("\n", " ") or type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
