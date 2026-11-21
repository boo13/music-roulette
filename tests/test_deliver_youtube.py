import json
from types import SimpleNamespace

from roulette.deliver import youtube
from roulette.types import MatchedTrack


class Execute:
    def __init__(self, value): self.value = value
    def execute(self): return self.value


class Client:
    def channels(self): return self
    def list(self, **kwargs): return Execute({"items": [{"id": "channel"}]})


def test_check_warns_about_testing_expiry(monkeypatch, tmp_path):
    path = tmp_path / "oauth.json"
    path.write_text(json.dumps({"refresh_token": "r", "client_id": "i", "client_secret": "s", "refresh_token_expires_in": 604800}))
    config = SimpleNamespace(oauth_path=path)
    monkeypatch.setattr(youtube, "get_client", lambda config: Client())
    ok, message = youtube.check(config)
    assert ok
    assert "Testing" in message and "7 days" in message


def test_check_distinguishes_missing_setup(tmp_path):
    ok, message = youtube.check(SimpleNamespace(oauth_path=tmp_path / "missing.json"))
    assert not ok
    assert "Setup missing" in message


def test_bulk_add_uses_resolved_ids():
    calls = []

    class Items:
        def insert(self, **kwargs):
            calls.append(kwargs["body"])
            return Execute({"id": "x"})

    class YT:
        def playlistItems(self): return Items()

    tracks = [MatchedTrack("A", "B", "v1", 1, "r", "ytm")]
    assert youtube.bulk_add_video_ids(YT(), "PL", tracks) == (1, 0)
    assert calls[0]["snippet"]["resourceId"]["videoId"] == "v1"
