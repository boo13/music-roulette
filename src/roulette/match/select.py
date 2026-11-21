from __future__ import annotations

from typing import Any

from .scorer import MatchScore, score_candidate


def _duration(candidate: dict[str, Any]) -> int | None:
    value = candidate.get("duration_s", candidate.get("duration"))
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def select_candidate(
    artist: str,
    title: str,
    candidates: list[dict[str, Any]],
    *,
    title_floor: float,
    artist_floor: float,
) -> tuple[dict[str, Any], MatchScore] | None:
    eligible: list[tuple[dict[str, Any], MatchScore]] = []
    for candidate in candidates:
        if not candidate.get("videoId") or not candidate.get("title"):
            continue
        scored = score_candidate(artist, title, candidate)
        if scored.title_similarity < title_floor:
            continue
        if not scored.artist_ok or scored.artist_similarity < artist_floor:
            continue
        eligible.append((candidate, scored))
    if not eligible:
        return None
    eligible.sort(
        key=lambda item: (
            item[1].score,
            _duration(item[0]) is not None,
            -abs((_duration(item[0]) or 240) - 240),
        ),
        reverse=True,
    )
    return eligible[0]
