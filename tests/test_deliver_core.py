from pathlib import Path
from types import SimpleNamespace

from roulette.deliver import deliver, message, playlist_title, send_outputs
from roulette.types import Concept, DeliveryError, MatchedTrack, MatchResult, Playlist, Seed


def objects(tmp_path):
    concept = Concept("g", "Sentence one. Sentence two.", "Morning", [Seed("A", "B")], label="Sol")
    track = MatchedTrack("A", "B", "vid", 1, "exact", "ytm", 100, "B", "A")
    config = SimpleNamespace(
        title_prefix=True, mode="link", outputs=["terminal"], slack_webhook_url="", raw={},
        oauth_path=tmp_path / "oauth.json", privacy="unlisted", providers=["claude", "codex"],
    )
    return concept, MatchResult([track], []), config


def test_title_message_and_link_delivery(monkeypatch, tmp_path):
    concept, result, config = objects(tmp_path)
    monkeypatch.setattr("roulette.deliver.link.mint_link", lambda ids: ("L", "https://music.example/L"))
    monkeypatch.setattr("roulette.deliver.link.resolve_queue", lambda *args: [("vid", "title")])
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
    monkeypatch.setattr("roulette.deliver.link.resolve_queue", lambda *args: [("vid", "title")])
    playlist = deliver(concept, result, config)
    assert playlist.mode == "link"
    assert "authorization rejected" in playlist.note


def test_library_creation_failure_falls_back_and_preserves_partial_id(monkeypatch, tmp_path):
    concept, result, config = objects(tmp_path)
    config.mode = "library"
    error = DeliveryError("inserts failed", playlist_id="partial-id")
    monkeypatch.setattr("roulette.deliver.youtube.check", lambda config: (True, "ok"))
    monkeypatch.setattr("roulette.deliver.youtube.create_playlist", lambda *args: (_ for _ in ()).throw(error))
    monkeypatch.setattr("roulette.deliver.link.mint_link", lambda ids: ("link-id", "https://music.example/?v=vid"))
    monkeypatch.setattr("roulette.deliver.link.resolve_queue", lambda *args: [("vid", "title")])
    playlist = deliver(concept, result, config)
    assert error.playlist_id == "partial-id"
    assert playlist.mode == "link"
    assert "inserts failed" in playlist.note and "partial-id" in playlist.note
    assert playlist.note in message(concept, result, playlist, config).splitlines()


def test_link_uses_resolved_count_and_survives_resolution_failure(monkeypatch, tmp_path):
    concept, result, config = objects(tmp_path)
    result.tracks.append(MatchedTrack("C", "D", "vid2", 1, "exact", "ytm"))
    calls = []
    monkeypatch.setattr("roulette.deliver.link.mint_link", lambda ids: ("L", "https://music.example/?v=vid"))
    monkeypatch.setattr("roulette.deliver.link.resolve_queue", lambda *args: calls.append(args) or [("vid", "title")])
    playlist = deliver(concept, result, config)
    assert len(calls) == 1
    assert "1 tracks" in message(concept, result, playlist, config)
    assert "1 of 2 tracks are playable" in playlist.note
    restored = Playlist(playlist.mode, playlist.url, playlist.playlist_id, playlist.title, playlist.note)
    assert "1 tracks" in message(concept, result, restored, config)

    monkeypatch.setattr("roulette.deliver.link.resolve_queue", lambda *args: (_ for _ in ()).throw(RuntimeError("down")))
    playlist = deliver(concept, result, config)
    assert "2 tracks" in message(concept, result, playlist, config)


def test_fallback_line_only_for_last_provider(tmp_path):
    concept, result, config = objects(tmp_path)
    concept.fallback_reasons = ["first failed"]
    playlist = Playlist("link", "url", title="title")
    concept.provider = "claude"
    assert "Fallback:" not in message(concept, result, playlist, config)
    concept.provider = "codex"
    assert "Fallback: first failed" in message(concept, result, playlist, config)


def test_send_outputs_writes_file_and_tracks_separate_results(tmp_path):
    output = tmp_path / "message.txt"
    config = SimpleNamespace(outputs=["file", "slack"], slack_webhook_url="", raw={"deliver": {"file": {"path": str(output)}}})
    assert send_outputs("hello", config) == {"file": True, "slack": False}
    assert output.read_text() == "hello\n"
