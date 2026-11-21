"""Validate and normalise a playlist concept from any source."""

from __future__ import annotations

import json
import re
from typing import Any

from roulette.types import Concept, ConceptInvalid, Seed

MIN_TRACKS = 8
MAX_TRACKS = 24
MAX_PER_ARTIST = 2

JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "genre": {"type": "string"},
        "description": {"type": "string"},
        "playlist_name": {"type": "string"},
        "quote": {"type": "string"},
        "quote_source": {"type": "string"},
        "tracks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "artist": {"type": "string"},
                    "title": {"type": "string"},
                },
                "required": ["artist", "title"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["genre", "description", "playlist_name", "quote", "quote_source", "tracks"],
    "additionalProperties": False,
}

_CONCEPT_KEYS = {"genre", "tracks", "artists", "playlist_name"}
_SPLIT = re.compile(r"\s+[—–-]\s+")
_JUNK_WORDS = (
    r"official(?:\s+(?:music|lyric|hd|4k))?\s+(?:video|audio|visuali[sz]er)|official|"
    r"(?:music|lyric|lyrics)\s+video|lyrics?|audio(?:\s+only)?|video|visuali[sz]er|"
    r"hd|hq|4k|(?:\d{4}\s+)?remaster(?:ed)?(?:\s+\d{4})?(?:\s+version)?"
)
_JUNK_SUFFIX = re.compile(rf"\s*[\(\[]\s*(?:{_JUNK_WORDS})\s*[\)\]]\s*$", re.IGNORECASE)


def _strip_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```\s*$", "", cleaned)
    return cleaned.strip()


def _strip_citations(text: str) -> str:
    return re.sub(r"(?:\s*\[\d+\]\s*)+$", "", text).strip()


def extract_json_object(text: str) -> dict[str, Any]:
    """Return the last complete JSON object in model text; raise ConceptInvalid if none."""
    lines = [ln for ln in text.splitlines() if not ln.startswith(("DEBUG:", "Generating"))]
    cleaned = _strip_citations(_strip_fences("\n".join(lines)))
    fenced = re.findall(r"```(?:json)?\s*(.*?)```", cleaned, re.DOTALL)
    candidates = [c.strip() for c in reversed(fenced)] + [cleaned]
    decoder = json.JSONDecoder()
    for body in candidates:
        found: list[dict[str, Any]] = []
        index = body.find("{")
        while index != -1:
            try:
                obj, end = decoder.raw_decode(body, index)
            except json.JSONDecodeError:
                index = body.find("{", index + 1)
                continue
            if isinstance(obj, dict):
                found.append(obj)
            index = body.find("{", end)
        likely = [o for o in found if _CONCEPT_KEYS & o.keys()]
        if likely or found:
            return (likely or found)[-1]
    raise ConceptInvalid(["the answer did not contain a JSON object"])


def clean_title(title: str, artist: str) -> str:
    """Strip an 'Artist - ' prefix and '(Official Video)'-style suffixes from a title."""
    out = title.strip().strip('"').strip()
    parts = _SPLIT.split(out, maxsplit=1)
    if len(parts) == 2 and parts[0].strip().casefold() == artist.strip().casefold():
        out = parts[1].strip()
    while True:
        stripped = _JUNK_SUFFIX.sub("", out).strip()
        if stripped == out:
            break
        out = stripped
    return out.strip().strip('"').strip()


def _text(obj: dict[str, Any], key: str) -> str:
    value = obj.get(key)
    return value.strip() if isinstance(value, str) else ""


def _seed(item: Any, n: int, problems: list[str]) -> Seed | None:
    if isinstance(item, str):
        parts = _SPLIT.split(item.strip(), maxsplit=1)
        if len(parts) == 2 and parts[0].strip() and parts[1].strip():
            artist, title = parts[0].strip(), parts[1].strip()
        else:
            problems.append(f'track {n} is a bare artist name ("{item.strip()}"); give an artist and a song title')
            return None
    elif isinstance(item, dict):
        artist = str(item.get("artist") or "").strip()
        title = str(item.get("title") or "").strip()
    else:
        problems.append(f"track {n} is not an object with artist and title")
        return None
    if not artist:
        problems.append(f"track {n} has no artist")
        return None
    if not title:
        problems.append(f'track {n} ("{artist}") has no song title')
        return None
    title = clean_title(title, artist)
    if not title:
        problems.append(f'track {n} ("{artist}") has no song title once cleaned')
        return None
    return Seed(artist=artist, title=title)


def parse_concept(obj_or_text: dict[str, Any] | str) -> Concept:
    """Turn a dict or raw model text into a normalised Concept, or raise ConceptInvalid."""
    obj = extract_json_object(obj_or_text) if isinstance(obj_or_text, str) else obj_or_text
    if not isinstance(obj, dict):
        raise ConceptInvalid(["the concept must be a JSON object"])

    problems: list[str] = []
    fields = {key: _text(obj, key) for key in ("genre", "description", "playlist_name")}
    for key, value in fields.items():
        if not value:
            problems.append(f"{key} is missing or empty")

    raw_tracks = obj.get("tracks") if "tracks" in obj else obj.get("artists")
    seeds: list[Seed] = []
    if not isinstance(raw_tracks, list):
        problems.append("tracks is missing or is not a list")
    else:
        seen: set[tuple[str, str]] = set()
        per_artist: dict[str, int] = {}
        for n, item in enumerate(raw_tracks, 1):
            seed = _seed(item, n, problems)
            if seed is None:
                continue
            key = (seed.artist.casefold(), seed.title.casefold())
            if key in seen:
                continue
            if per_artist.get(key[0], 0) >= MAX_PER_ARTIST:
                continue
            seen.add(key)
            per_artist[key[0]] = per_artist.get(key[0], 0) + 1
            seeds.append(seed)
        if not problems and len(seeds) < MIN_TRACKS:
            problems.append(
                f"only {len(seeds)} usable tracks; need at least {MIN_TRACKS} (ask for 14 to 18, at most two per artist)"
            )

    if problems:
        raise ConceptInvalid(problems)

    return Concept(
        genre=fields["genre"],
        description=fields["description"],
        playlist_name=fields["playlist_name"],
        tracks=seeds[:MAX_TRACKS],
        quote=_text(obj, "quote"),
        quote_source=_text(obj, "quote_source"),
    )
