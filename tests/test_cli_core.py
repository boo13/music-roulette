import json
from pathlib import Path

import pytest

from roulette import cli, state
from roulette.config import load_config
from roulette.types import (
    Concept,
    ConceptError,
    DeliveryError,
    Dropped,
    MatchedTrack,
    MatchResult,
    NotEnoughTracks,
    Playlist,
    Seed,
)


def config_text(outputs='["terminal"]'):
    return f'''[concept]
providers = ["claude"]

[match]
search = ["ytm"]
min_tracks = 1
max_tracks = 24

[deliver]
mode = "link"
outputs = {outputs}
'''


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    config = tmp_path / "config.toml"
    config.write_text(config_text())
    data = tmp_path / "data"
    monkeypatch.setenv("ROULETTE_CONFIG", str(config))
    monkeypatch.setenv("ROULETTE_DATA_DIR", str(data))
    return config, data


@pytest.fixture
def objects():
    concept = Concept(
        "Dunedin",
        "A bright southern jangle.",
        "South",
        [Seed(f"Artist {index}", f"Song {index}") for index in range(8)],
        provider="claude",
        model="model",
        label="Label",
    )
    result = MatchResult(
        [MatchedTrack("Artist 0", "Song 0", "v1", 1.0, "exact", "ytm", 180, "Song 0", "Artist 0")],
        [Dropped("Artist 1", "Song 1", "not found")],
    )
    playlist = Playlist("link", "https://music.example/list", "list", "Label: South")
    return concept, result, playlist


def install_fakes(monkeypatch, objects, sent=None):
    concept, result, playlist = objects
    calls = {"concept": 0, "match": 0, "playlist": 0, "send": []}

    def generate(*args, **kwargs):
        calls["concept"] += 1
        return concept

    def match(*args, **kwargs):
        calls["match"] += 1
        return result

    def deliver(*args, **kwargs):
        calls["playlist"] += 1
        return playlist

    def send(text, config):
        calls["send"].append(list(config.outputs))
        if sent is not None:
            return sent(config, len(calls["send"]))
        return {name: True for name in config.outputs}

    monkeypatch.setattr(cli.concept_module, "generate", generate)
    monkeypatch.setattr(cli.match_module, "match_concept", match)
    monkeypatch.setattr(cli.deliver_module, "deliver", deliver)
    monkeypatch.setattr(cli.deliver_module, "send_outputs", send)
    return calls


def test_full_make_and_second_make_reuses_playlist(monkeypatch, isolated, objects, capsys):
    calls = install_fakes(monkeypatch, objects)
    assert cli.main(["make", "--date", "2026-11-20"]) == 0
    assert cli.main(["make", "--date", "2026-11-20"]) == 0
    assert calls == {"concept": 1, "match": 1, "playlist": 1, "send": [["terminal"]]}
    record = state.load("2026-11-20")
    assert record is not None
    assert all(stage["status"] == "done" for stage in record.stages.values())
    assert "https://music.example/list" in capsys.readouterr().out


def test_make_terminal_prints_url_once(monkeypatch, isolated, objects, capsys):
    install_fakes(monkeypatch, objects)

    def send(text, config):
        print(text)
        return {name: True for name in config.outputs}

    monkeypatch.setattr(cli.deliver_module, "send_outputs", send)
    assert cli.main(["make", "--date", "2026-11-20"]) == 0
    assert capsys.readouterr().out.count("https://music.example/list") == 1


def test_failed_output_retries_only_failure_without_rebuilding(monkeypatch, isolated, objects):
    config, _ = isolated
    config.write_text(config_text('["terminal", "slack"]'))

    def outcomes(config, attempt):
        if attempt == 1:
            return {name: name != "slack" for name in config.outputs}
        return {name: True for name in config.outputs}

    calls = install_fakes(monkeypatch, objects, outcomes)
    assert cli.main(["make", "--date", "2026-11-20"]) == 2
    assert cli.main(["make", "--date", "2026-11-20"]) == 0
    assert calls["playlist"] == 1
    assert calls["send"] == [["terminal", "slack"], ["slack"]]
    assert state.load("2026-11-20").outputs_sent == {"slack": True, "terminal": True}


def test_no_send_and_json(monkeypatch, isolated, objects, capsys):
    calls = install_fakes(monkeypatch, objects)
    assert cli.main(["make", "--date", "2026-11-20", "--no-send", "--json"]) == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["stages"]["delivered"]["status"] == "done"
    assert calls["send"] == []


def test_json_keeps_output_messages_off_stdout(monkeypatch, isolated, objects, capsys):
    install_fakes(monkeypatch, objects)

    def send(text, config):
        print("delivered message")
        return {name: True for name in config.outputs}

    monkeypatch.setattr(cli.deliver_module, "send_outputs", send)
    assert cli.main(["make", "--date", "2026-11-20", "--json"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["stages"]["delivered"]["status"] == "done"
    assert captured.err.strip() == "delivered message"


@pytest.mark.parametrize(
    ("where", "error", "code"),
    [
        ("concept", ConceptError("no provider"), 1),
        ("match", DeliveryError("matching failed"), 2),
        ("match", NotEnoughTracks("only 2"), 3),
        ("playlist", DeliveryError("playlist failed"), 2),
    ],
)
def test_make_exit_codes(monkeypatch, isolated, objects, where, error, code):
    install_fakes(monkeypatch, objects)
    if where == "concept":
        monkeypatch.setattr(cli.concept_module, "generate", lambda *a, **k: (_ for _ in ()).throw(error))
    elif where == "match":
        monkeypatch.setattr(cli.match_module, "match_concept", lambda *a, **k: (_ for _ in ()).throw(error))
    else:
        monkeypatch.setattr(cli.deliver_module, "deliver", lambda *a, **k: (_ for _ in ()).throw(error))
    assert cli.main(["make", "--date", "2026-11-20"]) == code


def test_playlist_runtime_failure_is_readable_and_returns_two(monkeypatch, isolated, objects, capsys):
    install_fakes(monkeypatch, objects)
    monkeypatch.setattr(cli.deliver_module, "deliver", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("link mint failed")))
    assert cli.main(["make", "--date", "2026-11-20"]) == 2
    assert capsys.readouterr().err.strip() == "link mint failed"


def test_output_runtime_failure_marks_delivery_failed(monkeypatch, isolated, objects, capsys):
    install_fakes(monkeypatch, objects)
    monkeypatch.setattr(cli.deliver_module, "send_outputs", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("post failed")))
    assert cli.main(["make", "--date", "2026-11-20"]) == 2
    record = state.load("2026-11-20")
    assert record.stages["delivered"]["status"] == "failed"
    assert capsys.readouterr().err.strip() == "delivery failed: post failed"


def test_preview_prints_all_rows_and_writes_no_record(monkeypatch, isolated, objects, capsys):
    install_fakes(monkeypatch, objects)
    assert cli.main(["preview"]) == 0
    output = capsys.readouterr().out
    assert "Seed artist" in output
    assert "DROPPED" in output
    assert state.list_runs() == []


def test_resend_uses_saved_run(monkeypatch, isolated, objects):
    calls = install_fakes(monkeypatch, objects)
    assert cli.main(["make", "--date", "2026-11-20", "--no-send"]) == 0
    record = state.load("2026-11-20")
    record.stages["delivered"]["status"] = "failed"
    record.outputs_sent = {}
    state.save(record)
    assert cli.main(["resend", "--date", "2026-11-20"]) == 0
    assert calls["send"] == [["terminal"]]


def test_history_plain_and_json(monkeypatch, isolated, objects, capsys):
    install_fakes(monkeypatch, objects)
    assert cli.main(["make", "--date", "2026-11-20", "--no-send"]) == 0
    capsys.readouterr()
    assert cli.main(["history", "-n", "1"]) == 0
    assert "Dunedin" in capsys.readouterr().out
    assert cli.main(["history", "-n", "1", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["kept"] == 1


def test_history_columns_are_padded(monkeypatch, isolated, objects, capsys):
    install_fakes(monkeypatch, objects)
    assert cli.main(["make", "--date", "2026-11-20", "--no-send"]) == 0
    capsys.readouterr()
    assert cli.main(["history"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].index("genre") == lines[1].index("Dunedin")
    assert lines[0].index("delivered") == lines[1].index("done")


def test_links_columns_are_padded(monkeypatch, isolated, objects, capsys):
    concept, result, playlist = objects
    playlist.url = "https://music.example/?v=v1&list=list"
    install_fakes(monkeypatch, (concept, result, playlist))
    assert cli.main(["make", "--date", "2026-11-20", "--no-send"]) == 0
    capsys.readouterr()
    monkeypatch.setattr(cli.link, "resolve_queue", lambda *args: [("v1", "title")])
    assert cli.main(["links"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].index("state") == lines[1].index("alive")
    assert lines[0].index("tracks") == lines[1].rindex("1")


def test_doctor_offline_skips_network(monkeypatch, isolated, capsys):
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/usr/bin/yt-dlp")
    monkeypatch.setattr(cli.search_ytm, "search", lambda *a: pytest.fail("network search called"))
    monkeypatch.setattr(cli.link, "mint_link", lambda *a: pytest.fail("link network called"))
    assert cli.main(["doctor", "--offline"]) == 0
    output = capsys.readouterr().out
    assert "WARN provider claude" in output
    assert "WARN temporary link" in output


def test_doctor_warns_for_unverified_login_model_and_deep_calls_provider(monkeypatch, isolated, capsys):
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/usr/bin/tool")
    monkeypatch.setattr(cli.providers, "check", lambda pc: (True, "signed in; model is not verified until first use or `roulette doctor --deep`"))
    monkeypatch.setattr(cli.search_ytm, "search", lambda *args: [{"videoId": "v"}])
    monkeypatch.setattr(cli.link, "mint_link", lambda ids: ("list", "https://music.example/?v=v"))
    monkeypatch.setattr(cli.link, "resolve_queue", lambda *args: [("v", "title")])
    assert cli.main(["doctor"]) == 0
    assert "WARN provider claude" in capsys.readouterr().out

    called = []
    monkeypatch.setattr(cli.providers, "deep_check", lambda pc: called.append(pc.model) or (True, "real call completed"))
    assert cli.main(["doctor", "--deep"]) == 0
    assert called
    assert "OK provider claude" in capsys.readouterr().out


def test_doctor_rejects_deep_offline(isolated, capsys):
    assert cli.main(["doctor", "--deep", "--offline"]) == 1
    assert "cannot be combined" in capsys.readouterr().err


def test_doctor_deep_retired_model_is_fail_even_with_fallback(monkeypatch, isolated):
    config, _ = isolated
    config.write_text(config_text().replace('providers = ["claude"]', 'providers = ["claude", "codex"]'))
    monkeypatch.setattr(cli.providers, "deep_check", lambda pc: (
        (False, f"{pc.name}: configured model failed a real call (model_retired); set [concept.{pc.name}].model")
        if pc.name == "claude"
        else (True, "real call completed")
    ))
    monkeypatch.setattr(cli.search_ytm, "search", lambda *args: [{"videoId": "v"}])
    monkeypatch.setattr(cli.link, "mint_link", lambda ids: ("list", "https://music.example/?v=v"))
    monkeypatch.setattr(cli.link, "resolve_queue", lambda *args: [("v", "title")])
    assert cli.main(["doctor", "--deep"]) == 1


def test_init_yes_writes_loadable_overrides(monkeypatch, tmp_path, capsys):
    config = tmp_path / "new" / "config.toml"
    monkeypatch.setenv("ROULETTE_CONFIG", str(config))
    monkeypatch.setenv("ROULETTE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(cli.providers, "check", lambda pc: (pc.name == "claude", "ok"))
    monkeypatch.setattr(cli, "_doctor", lambda args: 0)
    assert cli.main(["init", "--yes", "--mode", "link"]) == 0
    loaded = load_config()
    assert loaded.providers == ["claude"]
    assert loaded.mode == "link"
    assert config.exists()


def test_schedule_prints_plist_without_installing(monkeypatch, isolated, capsys):
    monkeypatch.setattr(cli.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: pytest.fail("launchctl called"))
    assert cli.main(["schedule", "--time", "07:42"]) == 0
    output = capsys.readouterr().out
    assert "<key>Hour</key><integer>7</integer>" in output
    assert "<key>Minute</key><integer>42</integer>" in output
    assert "roulette.out.log" in output
