from __future__ import annotations

from typing import Any


def search(query: str, n: int = 10) -> list[dict[str, Any]]:
    try:
        from ytmusicapi import YTMusic
    except ImportError as exc:
        raise RuntimeError("ytmusicapi is not installed; run `uv sync`") from exc
    results = YTMusic().search(query, filter="songs", limit=n)
    found: list[dict[str, Any]] = []
    for item in results:
        video_id = str(item.get("videoId") or "").strip()
        title = str(item.get("title") or "").strip()
        if not video_id or not title:
            continue
        artists = [str(a.get("name") or "").strip() for a in item.get("artists") or [] if a.get("name")]
        album_obj = item.get("album") or {}
        found.append({
            "videoId": video_id,
            "title": title,
            "artists": artists,
            "album": str(album_obj.get("name") or ""),
            "duration_s": item.get("duration_seconds"),
            "uploader": artists[0] if artists else "",
        })
    return found


search_ytm = search
