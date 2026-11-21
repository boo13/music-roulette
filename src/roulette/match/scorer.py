from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any


EXACT_MATCH_THRESHOLD = 0.80
_TRUST_PATTERNS = (
    re.compile(r"-\s*topic$", re.IGNORECASE),
    re.compile(r"\bvevo\b", re.IGNORECASE),
    re.compile(r"\bofficial\b", re.IGNORECASE),
)
_PENALTY_TERMS = {
    "cover": re.compile(r"\bcover\b", re.IGNORECASE),
    "reaction": re.compile(r"\b(?:reaction|reacts?\s+to)\b", re.IGNORECASE),
    "review": re.compile(r"\breview\b", re.IGNORECASE),
    "interview": re.compile(r"\binterview\b", re.IGNORECASE),
    "unreleased": re.compile(r"\bunreleased\b", re.IGNORECASE),
    "bootleg": re.compile(r"\bbootleg\b", re.IGNORECASE),
    "compilation": re.compile(r"\bcompilation\b", re.IGNORECASE),
    "sped up": re.compile(r"sped\s*up", re.IGNORECASE),
    "slowed": re.compile(r"\bslowed\b", re.IGNORECASE),
    "reverb": re.compile(r"\breverb\b", re.IGNORECASE),
    "karaoke": re.compile(r"\bkaraoke\b", re.IGNORECASE),
    "full album": re.compile(r"\b(?:full|complete)\s+album\b", re.IGNORECASE),
    "8d": re.compile(r"\b8d\b", re.IGNORECASE),
    "nightcore": re.compile(r"\bnightcore\b", re.IGNORECASE),
}
_VERSION_TERMS = {
    "remix": re.compile(r"\bre-?mix\b", re.IGNORECASE),
    "re-animation": re.compile(r"\bre[ -]?animation\b", re.IGNORECASE),
    "rework": re.compile(r"\bre-?work(?:ed)?\b", re.IGNORECASE),
    "edit": re.compile(r"\bedits?\b", re.IGNORECASE),
    "version": re.compile(r"\bversion\b", re.IGNORECASE),
    "mix": re.compile(r"\bmix\b", re.IGNORECASE),
    "live": re.compile(r"\blive\b", re.IGNORECASE),
    "demo": re.compile(r"\bdemos?\b", re.IGNORECASE),
    "acoustic": re.compile(r"\bacoustic\b", re.IGNORECASE),
    "instrumental": re.compile(r"\binstrumental\b", re.IGNORECASE),
    "soundtrack": re.compile(r"\bsoundtrack\b", re.IGNORECASE),
    "session": re.compile(r"\bsessions?\b", re.IGNORECASE),
}
_HARMLESS_VERSION = re.compile(
    r"^(?:(?:\d{4}\s+)?remaster(?:ed)?|single version|7[\"\u201d]? single|mono|stereo)$",
    re.IGNORECASE,
)
_GROUP_CONTENT_RE = re.compile(r"[\(\[\{]([^\)\]\}]+)[\)\]\}]")
_DASH_SPLIT_RE = re.compile(r"\s+[-\u2013\u2014]\s+")
_QUALIFIER_RE = re.compile(r"[\(\[\{].*?[\)\]\}]")
_FEAT_RE = re.compile(r"\b(feat\.?|ft\.?|featuring)\b.*", re.IGNORECASE)
_PUNCT_RE = re.compile(r"[^\w\s]")
_WS_RE = re.compile(r"\s+")
_HARMLESS_ARTIST_VARIANTS = {
    frozenset(("beat", "english beat")),
}


@dataclass
class MatchScore:
    score: float
    title_similarity: float
    artist_similarity: float
    artist_ok: bool
    artist_reason: str
    penalties: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    version_qualifiers: list[str] = field(default_factory=list)
    only_alternate: bool = False


def normalize_title(value: str) -> str:
    if not value:
        return ""
    dash_parts = _DASH_SPLIT_RE.split(value)
    if len(dash_parts) > 1:
        suffix = dash_parts[-1].strip()
        if _HARMLESS_VERSION.fullmatch(suffix) or any(pattern.search(suffix) for pattern in _VERSION_TERMS.values()):
            value = " - ".join(dash_parts[:-1])
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = _QUALIFIER_RE.sub(" ", value)
    value = _FEAT_RE.sub(" ", value)
    value = _PUNCT_RE.sub(" ", value)
    return _WS_RE.sub(" ", value).strip().casefold()


def similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


def _artist_names(candidate: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for artist in candidate.get("artists") or []:
        name = artist.get("name", "") if isinstance(artist, dict) else artist
        if str(name).strip():
            names.append(str(name).strip())
    uploader = str(candidate.get("uploader") or "").strip()
    if uploader:
        names.append(re.sub(r"\s*-\s*Topic$", "", uploader, flags=re.IGNORECASE))
        names.append(re.sub(r"VEVO$", "", uploader, flags=re.IGNORECASE))
    title = str(candidate.get("title") or "")
    prefix = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
    if len(prefix) == 2 and prefix[0].strip():
        names.append(prefix[0].strip())
    return names


def artist_match(query_artist: str, candidate: dict[str, Any], title_similarity: float) -> tuple[float, bool, str]:
    query = normalize_title(query_artist)
    if not query:
        return 0.0, False, "artist missing"
    best = 0.0
    query_tokens = set(query.removeprefix("the ").split())
    for raw_name in _artist_names(candidate):
        name = normalize_title(raw_name)
        best = max(best, similarity(query, name))
        if name == query:
            return 1.0, True, "exact artist"
        name_tokens = set(name.removeprefix("the ").split())
        if query_tokens and name_tokens == query_tokens:
            return 1.0, True, "normalised whole artist name"
        pair = frozenset((query.removeprefix("the "), name.removeprefix("the ")))
        if pair in _HARMLESS_ARTIST_VARIANTS and title_similarity >= 0.90:
            return max(best, 0.90), True, "known artist-name variant accepted because title match is very high"
    return best, False, "artist name did not match as a whole name"


def _qualifier_segments(title: str) -> list[str]:
    segments = [match.group(1).strip() for match in _GROUP_CONTENT_RE.finditer(title)]
    dash_parts = _DASH_SPLIT_RE.split(title)
    if len(dash_parts) > 1:
        segments.append(dash_parts[-1].strip())
    return segments


def version_qualifiers(title: str, seed_title: str = "", want_instrumental: bool = False) -> list[str]:
    seed_kinds = {
        kind
        for segment in _qualifier_segments(seed_title)
        if not _HARMLESS_VERSION.fullmatch(segment)
        for kind, pattern in _VERSION_TERMS.items()
        if pattern.search(segment)
    }
    found: list[str] = []
    for segment in _qualifier_segments(title):
        if _HARMLESS_VERSION.fullmatch(segment):
            continue
        kinds = {kind for kind, pattern in _VERSION_TERMS.items() if pattern.search(segment)}
        if want_instrumental:
            kinds.discard("instrumental")
        if kinds - seed_kinds:
            found.append(segment)
    return found


def _penalties(
    query_title: str,
    candidate: dict[str, Any],
    want_instrumental: bool,
) -> tuple[list[str], list[str]]:
    raw_title = str(candidate.get("title") or "")
    found: list[str] = []
    for term, pattern in _PENALTY_TERMS.items():
        if pattern.search(raw_title):
            found.append(term)
    qualifiers = version_qualifiers(raw_title, query_title, want_instrumental)
    for qualifier in qualifiers:
        term = next((kind for kind, pattern in _VERSION_TERMS.items() if pattern.search(qualifier)), "version")
        found.append(term)
    return found, qualifiers


def score_candidate(
    query_artist: str,
    query_title: str,
    candidate: dict[str, Any],
    target_duration_s: float | None = None,
    want_instrumental: bool = False,
) -> MatchScore:
    del target_duration_s
    normal_title = normalize_title(str(candidate.get("title") or ""))
    title_sim = similarity(normalize_title(query_title), normal_title)
    artist_prefix = normalize_title(query_artist) + " "
    if normal_title.startswith(artist_prefix):
        title_sim = max(title_sim, similarity(normalize_title(query_title), normal_title[len(artist_prefix) :]))
    artist_sim, artist_ok, artist_reason = artist_match(query_artist, candidate, title_sim)
    penalties, qualifiers = _penalties(query_title, candidate, want_instrumental)
    base = title_sim * 0.65 + artist_sim * 0.35
    uploader = str(candidate.get("uploader") or "")
    reasons = [f"title similarity {title_sim:.2f}", f"artist match {artist_sim:.2f}: {artist_reason}"]
    if any(pattern.search(uploader) for pattern in _TRUST_PATTERNS):
        base += 0.08
        reasons.append("trusted uploader +0.08")
    score = max(0.0, min(1.0, base - 0.30 * len(penalties)))
    return MatchScore(
        score,
        title_sim,
        artist_sim,
        artist_ok,
        artist_reason,
        penalties,
        reasons,
        qualifiers,
    )


def rank_candidates(
    query_artist: str,
    query_title: str,
    candidates: list[dict[str, Any]],
    target_duration_s: float | None = None,
    want_instrumental: bool = False,
) -> list[tuple[dict[str, Any], MatchScore]]:
    scored = [
        (candidate, score_candidate(query_artist, query_title, candidate, target_duration_s, want_instrumental))
        for candidate in candidates
    ]
    scored.sort(key=lambda item: item[1].score, reverse=True)
    return scored
