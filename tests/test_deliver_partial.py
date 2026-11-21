from types import SimpleNamespace

import pytest

from roulette.deliver import youtube
from roulette.types import DeliveryError, MatchedTrack


class _Call:
    def __init__(self, result=None, fail=False):
        self.result, self.fail = result, fail

    def execute(self):
        if self.fail:
            raise RuntimeError("videoNotFound")
        return self.result


class _Client:
    def __init__(self, bad):
        self.bad = bad

    def playlists(self):
        return SimpleNamespace(insert=lambda **_: _Call({"id": "PL1"}))

    def playlistItems(self):
        return SimpleNamespace(insert=lambda part, body: _Call(fail=body["snippet"]["resourceId"]["videoId"] in self.bad))


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(youtube, "RETRY_DELAY_S", 0)


def _tracks(n):
    return [MatchedTrack(f"A{i}", f"T{i}", f"v{i}", 1.0, "", "ytm") for i in range(n)]


def test_one_refused_track_keeps_the_library_playlist(monkeypatch):
    monkeypatch.setattr(youtube, "get_client", lambda config: _Client({"v3"}))
    playlist = youtube.create_playlist("t", "d", _tracks(15), SimpleNamespace(privacy="unlisted", min_tracks=8))
    assert playlist.mode == "library" and playlist.playlist_id == "PL1"
    assert "14 of 15" in playlist.note and "A3 - T3" in playlist.note


def test_too_few_added_tracks_is_an_error(monkeypatch):
    monkeypatch.setattr(youtube, "get_client", lambda config: _Client({f"v{i}" for i in range(10)}))
    with pytest.raises(DeliveryError) as err:
        youtube.create_playlist("t", "d", _tracks(15), SimpleNamespace(privacy="unlisted", min_tracks=8))
    assert err.value.playlist_id == "PL1"


def test_a_first_insert_that_fails_once_is_retried(monkeypatch):
    class Flaky(_Client):
        seen = 0

        def playlistItems(self):
            def insert(part, body):
                Flaky.seen += 1
                return _Call(fail=Flaky.seen == 1)
            return SimpleNamespace(insert=insert)

    monkeypatch.setattr(youtube, "get_client", lambda config: Flaky(set()))
    playlist = youtube.create_playlist("t", "d", _tracks(5), SimpleNamespace(privacy="unlisted", min_tracks=3))
    assert playlist.mode == "library" and playlist.note == ""
