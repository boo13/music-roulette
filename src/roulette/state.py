from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import date as date_type
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from roulette.config import data_dir
from roulette.types import RouletteError

STAGE_NAMES = ("concept", "match", "playlist", "delivered")
log = logging.getLogger(__name__)


def _pending_stages() -> dict[str, dict[str, str | None]]:
    return {name: {"status": "pending", "error": "", "timestamp": None} for name in STAGE_NAMES}


@dataclass
class RunRecord:
    date: str
    stages: dict[str, dict[str, Any]] = field(default_factory=_pending_stages)
    concept: dict[str, Any] | None = None
    matched_tracks: list[dict[str, Any]] = field(default_factory=list)
    dropped: list[dict[str, Any]] = field(default_factory=list)
    playlist: dict[str, Any] | None = None
    outputs_sent: dict[str, bool] = field(default_factory=dict)
    link_checks: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        for name in STAGE_NAMES:
            self.stages.setdefault(name, {"status": "pending", "error": "", "timestamp": None})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunRecord:
        if not isinstance(data, dict) or not isinstance(data.get("date"), str):
            raise RouletteError("Corrupt run record: date is missing")
        stages = data.get("stages")
        if not isinstance(stages, dict):
            raise RouletteError("Corrupt run record: stages are missing")
        if set(stages) != set(STAGE_NAMES):
            raise RouletteError("Corrupt run record: all four stages are required")
        for name, stage in stages.items():
            if name not in STAGE_NAMES or not isinstance(stage, dict) or stage.get("status") not in {"pending", "done", "failed"}:
                raise RouletteError(f"Corrupt run record: invalid stage {name}")
        if data.get("concept") is not None and not isinstance(data.get("concept"), dict):
            raise RouletteError("Corrupt run record: concept must be an object")
        if not isinstance(data.get("matched_tracks", []), list) or not isinstance(data.get("dropped", []), list):
            raise RouletteError("Corrupt run record: track fields must be lists")
        if data.get("playlist") is not None and not isinstance(data.get("playlist"), dict):
            raise RouletteError("Corrupt run record: playlist must be an object")
        if not isinstance(data.get("outputs_sent", {}), dict) or not isinstance(data.get("link_checks", []), list):
            raise RouletteError("Corrupt run record: output and link-check fields are invalid")
        return cls(
            date=data["date"],
            stages=stages,
            concept=data.get("concept"),
            matched_tracks=list(data.get("matched_tracks") or []),
            dropped=list(data.get("dropped") or []),
            playlist=data.get("playlist"),
            outputs_sent=dict(data.get("outputs_sent") or {}),
            link_checks=list(data.get("link_checks") or []),
        )


def _date_string(value: str | date_type) -> str:
    return value.isoformat() if isinstance(value, date_type) else str(value)


def _runs_dir() -> Path:
    return data_dir() / "runs"


def _path(value: str | date_type) -> Path:
    return _runs_dir() / f"{_date_string(value)}.json"


def load(date: str | date_type) -> RunRecord | None:
    path = _path(date)
    try:
        raw = json.loads(path.read_text())
    except FileNotFoundError:
        return None
    except (json.JSONDecodeError, UnicodeError, OSError) as exc:
        raise RouletteError(f"Corrupt run record {path}: {exc}") from exc
    try:
        return RunRecord.from_dict(raw)
    except RouletteError as exc:
        raise RouletteError(f"Corrupt run record {path}: {exc}") from exc


def save(record: RunRecord) -> None:
    directory = _runs_dir()
    directory.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(record.to_dict(), indent=2, sort_keys=True) + "\n"
    descriptor, temp_name = tempfile.mkstemp(prefix=f".{record.date}.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(descriptor, "w") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, _path(record.date))
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def list_runs(limit: int | None = None) -> list[RunRecord]:
    if limit is not None and limit <= 0:
        return []
    directory = _runs_dir()
    if not directory.exists():
        return []
    paths = sorted(directory.glob("*.json"), reverse=True)
    records: list[RunRecord] = []
    for path in paths:
        try:
            record = load(path.stem)
        except RouletteError as exc:
            log.warning("Skipping corrupt run record %s: %s", path, exc)
            continue
        if record is not None:
            records.append(record)
        if limit is not None and len(records) >= max(0, limit):
            break
    return records


def recent_genres(limit: int) -> list[str]:
    genres: list[str] = []
    for record in list_runs():
        genre = str((record.concept or {}).get("genre") or "").strip()
        if genre and genre not in genres:
            genres.append(genre)
        if len(genres) >= limit:
            break
    return genres


def next_unfinished_stage(record: RunRecord) -> str | None:
    for name in STAGE_NAMES:
        if record.stages.get(name, {}).get("status") != "done":
            return name
    return None


def record_link_check(record: RunRecord, alive: bool, tracks: int, when: str | datetime) -> None:
    if isinstance(when, datetime):
        timestamp = when.astimezone(timezone.utc).isoformat() if when.tzinfo else when.replace(tzinfo=timezone.utc).isoformat()
    else:
        timestamp = str(when)
    record.link_checks.append({"alive": bool(alive), "tracks": int(tracks), "timestamp": timestamp})


__all__ = ["RunRecord", "list_runs", "load", "next_unfinished_stage", "recent_genres", "record_link_check", "save"]
