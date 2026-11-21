from __future__ import annotations

import json
import subprocess
from typing import Any


def search(query: str, n: int = 10) -> list[dict[str, Any]]:
    command = ["yt-dlp", f"ytsearch{n}:{query}", "--dump-json", "--skip-download", "--ignore-errors", "--no-warnings"]
    result = None
    for attempt in range(2):
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
            break
        except FileNotFoundError as exc:
            raise RuntimeError("yt-dlp not found; install it with `brew install yt-dlp`") from exc
        except subprocess.TimeoutExpired as exc:
            if attempt:
                raise RuntimeError("yt-dlp search timed out after one retry") from exc
    found: list[dict[str, Any]] = []
    for line in (result.stdout if result else "").splitlines():
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        video_id = str(item.get("id") or "").strip()
        title = str(item.get("title") or "").strip()
        if video_id and title:
            uploader = str(item.get("uploader") or item.get("channel") or "").strip()
            found.append({
                "videoId": video_id,
                "title": title,
                "artists": [],
                "album": "",
                "duration_s": item.get("duration"),
                "uploader": uploader,
            })
    return found


search_ytdlp = search
