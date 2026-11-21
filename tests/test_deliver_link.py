import json
from types import SimpleNamespace

import pytest

from roulette.deliver import link


def test_build_mint_url_rejects_more_than_fifty_ids():
    with pytest.raises(Exception, match="at most 50 tracks"):
        link.build_mint_url([f"id{number:02d}" for number in range(60)])


def test_music_url_from_location_rewrites_host():
    list_id, url = link.music_url_from_location("https://www.youtube.com/watch?v=abc123&list=TLGGxyz")
    assert (list_id, url) == ("TLGGxyz", "https://music.youtube.com/watch?v=abc123&list=TLGGxyz")


def test_music_url_from_location_rejects_missing_list():
    with pytest.raises(ValueError):
        link.music_url_from_location("https://www.youtube.com/watch?v=abc123")


def test_resolve_queue_walks_nested_response(monkeypatch):
    payload = {"x": [{"playlistPanelVideoRenderer": {"videoId": "v1", "title": {"runs": [{"text": "Song"}]}}}]}

    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): return None
        def read(self): return json.dumps(payload).encode()

    monkeypatch.setattr(link.urllib.request, "urlopen", lambda request, timeout: Response())
    assert link.resolve_queue("list", "v1") == [("v1", "Song")]
