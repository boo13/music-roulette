from __future__ import annotations

import re
import urllib.parse
from pathlib import Path
from typing import Any

from roulette.types import Concept, DeliveryError, MatchResult, Playlist

from . import link, slack, youtube


def playlist_title(concept: Concept, config: Any) -> str:
    if config.title_prefix and concept.label:
        return f"{concept.label}: {concept.playlist_name}"
    return concept.playlist_name


def message(concept: Concept, match_result: MatchResult, playlist: Playlist, config: Any | None = None) -> str:
    count = getattr(playlist, "_resolved_count", None)
    if count is None:
        playable = re.search(r"(?:^|; )(\d+) of \d+ tracks are playable", playlist.note)
        count = int(playable.group(1)) if playable else len(match_result.tracks)
    lines = [playlist.title or concept.playlist_name, concept.description, playlist.url, f"{count} tracks"]
    if playlist.note:
        lines.append(playlist.note)
    providers = list(getattr(config, "providers", []))
    if concept.fallback_reasons and providers and concept.provider == providers[-1]:
        lines.append("Fallback: " + "; ".join(concept.fallback_reasons))
    return "\n".join(lines)


def _link_playlist(concept: Concept, match_result: MatchResult, config: Any, note: str = "") -> Playlist:
    playlist_id, url = link.mint_link([track.video_id for track in match_result.tracks])
    playlist = Playlist("link", url, playlist_id, playlist_title(concept, config), note)
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    first_id = (query.get("v") or [match_result.tracks[0].video_id])[0]
    try:
        resolved_count = len(link.resolve_queue(playlist_id, first_id))
    except Exception:
        return playlist
    playlist._resolved_count = resolved_count
    matched_count = len(match_result.tracks)
    if resolved_count != matched_count:
        count_note = f"{resolved_count} of {matched_count} tracks are playable"
        playlist.note = f"{playlist.note}; {count_note}" if playlist.note else count_note
    return playlist


def deliver(concept: Concept, match_result: MatchResult, config: Any) -> Playlist:
    title = playlist_title(concept, config)
    if config.mode == "library":
        ok, reason = youtube.check(config)
        if ok:
            try:
                return youtube.create_playlist(title, concept.description, match_result.tracks, config)
            except DeliveryError as exc:
                partial = f" Partial library playlist: {exc.playlist_id}." if exc.playlist_id else ""
                note = f"Library mode fell back to a link: {exc}.{partial}".strip()
                return _link_playlist(concept, match_result, config, note)
        return _link_playlist(concept, match_result, config, f"Library mode fell back to a link: {reason}")
    return _link_playlist(concept, match_result, config)


def send_outputs(text: str, config: Any) -> dict[str, bool]:
    results: dict[str, bool] = {}
    for output in config.outputs:
        if output == "terminal":
            print(text)
            results[output] = True
        elif output == "slack":
            results[output] = slack.post(text, config.slack_webhook_url)
        elif output == "file":
            raw_path = config.raw.get("deliver", {}).get("file", {}).get("path", "")
            if not raw_path:
                results[output] = False
                continue
            try:
                path = Path(raw_path).expanduser()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text + "\n")
                results[output] = True
            except OSError:
                results[output] = False
        else:
            results[output] = False
    return results


__all__ = ["deliver", "message", "playlist_title", "send_outputs"]
