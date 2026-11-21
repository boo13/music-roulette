from __future__ import annotations

from pathlib import Path
from typing import Any

from roulette.types import Concept, MatchResult, Playlist

from . import link, slack, youtube


def playlist_title(concept: Concept, config: Any) -> str:
    if config.title_prefix and concept.label:
        return f"{concept.label}: {concept.playlist_name}"
    return concept.playlist_name


def message(concept: Concept, match_result: MatchResult, playlist: Playlist) -> str:
    lines = [playlist.title or concept.playlist_name, concept.description, playlist.url, f"{len(match_result.tracks)} tracks"]
    if concept.fallback_reasons:
        lines.append("Fallback: " + "; ".join(concept.fallback_reasons))
    return "\n".join(lines)


def _link_playlist(concept: Concept, match_result: MatchResult, config: Any, note: str = "") -> Playlist:
    playlist_id, url = link.mint_link([track.video_id for track in match_result.tracks])
    return Playlist("link", url, playlist_id, playlist_title(concept, config), note)


def deliver(concept: Concept, match_result: MatchResult, config: Any) -> Playlist:
    title = playlist_title(concept, config)
    if config.mode == "library":
        ok, reason = youtube.check(config)
        if ok:
            return youtube.create_playlist(title, concept.description, match_result.tracks, config)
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
