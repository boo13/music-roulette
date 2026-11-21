from pathlib import Path
from types import SimpleNamespace

from roulette.deliver import deliver, message, playlist_title, send_outputs
from roulette.types import Concept, MatchedTrack, MatchResult, Playlist, Seed


def objects(tmp_path):
    concept = Concept("g", "Sentence one. Sentence two.", "Morning", [Seed("A", "B")], label="Sol")
    track = MatchedTrack("A", "B", "vid", 1, "exact", "ytm", 100, "B", "A")
    config = SimpleNamespace(
        title_prefix=True, mode="link", outputs=["terminal"], slack_webhook_url="", raw={},
        oauth_path=tmp_path / "oauth.json", privacy="unlisted",
    )
    return concept, MatchResult([track], []), config


def test_title_message_and_link_delivery(monkeypatch, tmp_path):
    concept, result, config = objects(tmp_path)
    monkeypatch.setattr("roulette.deliver.link.mint_link", lambda ids: ("L", "https://music.example/L"))
    playlist = deliver(concept, result, config)
    assert playlist.title == "Sol: Morning"
    assert playlist_title(concept, config) == "Sol: Morning"
    text = message(concept, result, playlist)
    assert "Sentence one. Sentence two." in text
    assert "1 tracks" in text


def test_library_failure_falls_back_with_note(monkeypatch, tmp_path):
    concept, result, config = objects(tmp_path)
    config.mode = "library"
    monkeypatch.setattr("roulette.deliver.youtube.check", lambda config: (False, "authorization rejected"))
    monkeypatch.setattr("roulette.deliver.link.mint_link", lambda ids: ("L", "url"))
    playlist = deliver(concept, result, config)
    assert playlist.mode == "link"
    assert "authorization rejected" in playlist.note


def test_send_outputs_writes_file_and_tracks_separate_results(tmp_path):
    output = tmp_path / "message.txt"
    config = SimpleNamespace(outputs=["file", "slack"], slack_webhook_url="", raw={"deliver": {"file": {"path": str(output)}}})
    assert send_outputs("hello", config) == {"file": True, "slack": False}
    assert output.read_text() == "hello\n"
