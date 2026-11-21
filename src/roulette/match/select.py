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
    eligible: list[tuple[int, dict[str, Any], MatchScore]] = []
    for rank, candidate in enumerate(candidates):
        if not candidate.get("videoId") or not candidate.get("title"):
            continue
        scored = score_candidate(artist, title, candidate)
        if scored.title_similarity < title_floor:
            continue
        if not scored.artist_ok or scored.artist_similarity < artist_floor:
            continue
        eligible.append((rank, candidate, scored))
    if not eligible:
        return None
    eligible.sort(
        key=lambda item: (
            -item[2].score,
            bool(item[2].version_qualifiers),
            item[0],
            not (120 <= (_duration(item[1]) or 0) <= 480),
            abs((_duration(item[1]) or 240) - 240),
        ),
    )
    _, candidate, scored = eligible[0]
    scored.only_alternate = bool(scored.version_qualifiers) and not any(
        not item_score.version_qualifiers for _, _, item_score in eligible
    )
    return candidate, scored
