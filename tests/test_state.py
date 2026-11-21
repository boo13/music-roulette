import json
from datetime import datetime, timezone

import pytest

from roulette import state
from roulette.types import RouletteError


def use_data_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(state, "data_dir", lambda: tmp_path)


def test_save_load_list_and_resume(monkeypatch, tmp_path):
    use_data_dir(monkeypatch, tmp_path)
    record = state.RunRecord("2026-11-20", concept={"genre": "Dunedin"})
    record.stages["concept"] = {"status": "done", "error": "", "timestamp": "now"}
    state.save(record)
    loaded = state.load("2026-11-20")
    assert loaded == record
    assert state.list_runs(1) == [record]
    assert state.recent_genres(10) == ["Dunedin"]
    assert state.next_unfinished_stage(record) == "match"


def test_record_link_check():
    record = state.RunRecord("2026-11-20")
    state.record_link_check(record, True, 12, datetime(2026, 11, 20, tzinfo=timezone.utc))
    assert record.link_checks[0]["alive"] is True
    assert record.link_checks[0]["tracks"] == 12


def test_corrupt_file_is_reported(monkeypatch, tmp_path):
    use_data_dir(monkeypatch, tmp_path)
    path = tmp_path / "runs" / "2026-11-20.json"
    path.parent.mkdir()
    path.write_text("not json")
    with pytest.raises(RouletteError, match="Corrupt run record"):
        state.load("2026-11-20")


def test_lists_skip_corrupt_records_and_log_filename(monkeypatch, tmp_path, caplog):
    use_data_dir(monkeypatch, tmp_path)
    valid = state.RunRecord("2026-11-19", concept={"genre": "Valid"})
    state.save(valid)
    corrupt = tmp_path / "runs" / "2026-11-20.json"
    corrupt.write_text("not json")
    assert state.list_runs(1) == [valid]
    assert state.recent_genres(1) == ["Valid"]
    assert "2026-11-20.json" in caplog.text
