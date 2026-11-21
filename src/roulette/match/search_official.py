from __future__ import annotations

import os
from typing import Any

from roulette.types import RouletteError


def search(query: str, n: int = 10) -> list[dict[str, Any]]:
    api_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not api_key:
        raise RouletteError("Official YouTube search needs YOUTUBE_API_KEY")
    try:
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise RouletteError("Official YouTube search needs the library extra: `uv sync --extra library`") from exc
    response = build("youtube", "v3", developerKey=api_key).search().list(
        part="snippet", q=query, type="video", maxResults=n
    ).execute()
    found = []
    for item in response.get("items", []):
        video_id = str((item.get("id") or {}).get("videoId") or "").strip()
        snippet = item.get("snippet") or {}
        title = str(snippet.get("title") or "").strip()
        uploader = str(snippet.get("channelTitle") or "").strip()
        if video_id and title:
            found.append({"videoId": video_id, "title": title, "artists": [], "album": "", "duration_s": None, "uploader": uploader})
    return found


search_official = search
