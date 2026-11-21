from __future__ import annotations

from collections.abc import Callable
from typing import Any

from roulette.types import Concept, Dropped, MatchedTrack, MatchResult, NotEnoughTracks

from .scorer import normalize_title
from .select import select_candidate

SearchFn = Callable[[str, int], list[dict[str, Any]]]


def _default_searches() -> dict[str, SearchFn]:
    from .search_official import search as official
    from .search_ytdlp import search as ytdlp
    from .search_ytm import search as ytm

    return {"ytm": ytm, "ytdlp": ytdlp, "official": official}


def _found_artist(candidate: dict[str, Any]) -> str:
    artists = candidate.get("artists") or []
    if artists:
        first = artists[0]
        return str(first.get("name", "") if isinstance(first, dict) else first).strip()
    return str(candidate.get("uploader") or "").strip()


def match_concept(concept: Concept, config: Any, *, search_fns: dict[str, SearchFn] | None = None) -> MatchResult:
    searches = _default_searches() if search_fns is None else search_fns
    tracks: list[MatchedTrack] = []
    dropped: list[Dropped] = []
    seen_ids: set[str] = set()
    seen_titles: set[tuple[str, str]] = set()
    for seed in concept.tracks:
        selected = None
        alternate = None
        failures: list[str] = []
        for source in config.search:
            search_fn = searches.get(source)
            if search_fn is None:
                failures.append(f"unknown search source {source}")
                continue
            try:
                candidates = search_fn(f"{seed.artist} {seed.title}", 10)
            except Exception as exc:
                failures.append(f"{source} failed: {exc}")
                continue
            picked = select_candidate(
                seed.artist,
                seed.title,
                candidates,
                title_floor=config.title_floor,
                artist_floor=config.artist_floor,
            )
            if picked is not None:
                candidate, scored = picked
                if scored.only_alternate:
                    alternate = alternate or (source, candidate, scored)
                    failures.append(f"{source} found only an alternate version")
                    continue
                selected = (source, candidate, scored)
                break
            failures.append(f"{source} found no candidate above the title and artist floors")
        selected = selected or alternate
        if selected is None:
            dropped.append(Dropped(seed.artist, seed.title, "; ".join(failures) or "no search sources configured"))
            continue
        source, candidate, scored = selected
        video_id = str(candidate["videoId"])
        title_key = (normalize_title(seed.artist), normalize_title(str(candidate["title"])))
        if video_id in seen_ids or title_key in seen_titles:
            dropped.append(Dropped(seed.artist, seed.title, "duplicate video or artist/title"))
            continue
        if scored.only_alternate:
            reason = f"only an alternate version was found: {', '.join(scored.version_qualifiers)}"
        else:
            penalties = f"; penalties: {', '.join(scored.penalties)}" if scored.penalties else ""
            reason = f"title {scored.title_similarity:.2f}, {scored.artist_reason}{penalties}"
        tracks.append(MatchedTrack(
            artist=seed.artist,
            title=seed.title,
            video_id=video_id,
            score=round(scored.score, 3),
            reason=reason,
            source=source,
            duration_s=candidate.get("duration_s", candidate.get("duration")),
            found_title=str(candidate["title"]),
            found_artist=_found_artist(candidate),
        ))
        seen_ids.add(video_id)
        seen_titles.add(title_key)
        if len(tracks) >= config.max_tracks:
            break
    if len(tracks) < config.min_tracks:
        raise NotEnoughTracks(f"Only {len(tracks)} tracks matched; need at least {config.min_tracks}")
    return MatchResult(tracks, dropped)


__all__ = ["match_concept"]
