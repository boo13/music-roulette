from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from roulette.types import RouletteError

MAX_IDS = 50
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def build_mint_url(video_ids: list[str]) -> str:
    if len(video_ids) > MAX_IDS:
        raise RouletteError(f"Temporary links support at most {MAX_IDS} tracks; got {len(video_ids)}")
    return "https://www.youtube.com/watch_videos?video_ids=" + ",".join(video_ids)


def music_url_from_location(location: str) -> tuple[str, str]:
    query = urllib.parse.parse_qs(urllib.parse.urlparse(location).query)
    list_id = (query.get("list") or [""])[0]
    first_id = (query.get("v") or [""])[0]
    if not list_id or not first_id:
        raise ValueError(f"No temporary playlist in redirect: {location}")
    return list_id, f"https://music.youtube.com/watch?v={first_id}&list={list_id}"


def mint_link(video_ids: list[str]) -> tuple[str, str]:
    if not video_ids:
        raise ValueError("At least one video ID is required")
    opener = urllib.request.build_opener(_NoRedirect)
    request = urllib.request.Request(build_mint_url(video_ids), headers={"User-Agent": USER_AGENT})
    try:
        opener.open(request, timeout=20)
    except urllib.error.HTTPError as exc:
        location = exc.headers.get("Location", "")
        if exc.code in (301, 302, 303) and location:
            return music_url_from_location(location)
        raise
    raise RuntimeError("YouTube did not redirect to a temporary playlist")


def resolve_queue(list_id: str, first_id: str) -> list[tuple[str, str]]:
    body = {
        "context": {"client": {"clientName": "WEB_REMIX", "clientVersion": "1.20261104.01.00", "hl": "en", "gl": "US"}},
        "playlistId": list_id,
        "videoId": first_id,
        "isAudioOnly": True,
        "enablePersistentPlaylistPanel": True,
    }
    request = urllib.request.Request(
        "https://music.youtube.com/youtubei/v1/next?prettyPrint=false",
        data=json.dumps(body).encode(),
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/json", "Origin": "https://music.youtube.com"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        payload = json.loads(response.read())
    found: list[tuple[str, str]] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            item = node.get("playlistPanelVideoRenderer")
            if isinstance(item, dict):
                title = "".join(run.get("text", "") for run in item.get("title", {}).get("runs", []))
                found.append((str(item.get("videoId", "")), title))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(payload)
    return found
