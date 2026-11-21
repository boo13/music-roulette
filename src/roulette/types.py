"""Shared data shapes. Every package talks to the others only through these."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Seed:
    artist: str
    title: str


@dataclass
class Concept:
    genre: str
    description: str
    playlist_name: str
    tracks: list[Seed]
    quote: str = ""
    quote_source: str = ""
    provider: str = ""  # "claude", "gemini", "codex", "file" or "paste"
    model: str = ""
    label: str = ""  # "Opus 5.5"; empty when a person supplied the concept
    fallback_reasons: list[str] = field(default_factory=list)  # one line per provider that failed first

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MatchedTrack:
    artist: str
    title: str
    video_id: str
    score: float
    reason: str
    source: str  # "ytm", "ytdlp" or "official"
    duration_s: int | None = None
    found_title: str = ""
    found_artist: str = ""


@dataclass
class Dropped:
    artist: str
    title: str
    reason: str


@dataclass
class MatchResult:
    tracks: list[MatchedTrack]
    dropped: list[Dropped]


@dataclass
class Playlist:
    mode: str  # "link" or "library"
    url: str
    playlist_id: str = ""
    title: str = ""
    note: str = ""  # e.g. why library mode fell back to a link


class RouletteError(Exception):
    """Base for errors the CLI prints as one readable line."""


class ConceptInvalid(RouletteError):
    def __init__(self, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


class ConceptError(RouletteError):
    """No provider produced a valid concept."""


class NotEnoughTracks(RouletteError):
    pass


class DeliveryError(RouletteError):
    def __init__(self, message: str, *, playlist_id: str = ""):
        super().__init__(message)
        self.playlist_id = playlist_id
