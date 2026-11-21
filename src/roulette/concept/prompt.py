"""The one prompt every provider and the paste mode share."""

from __future__ import annotations

import datetime as dt

from roulette.concept.lenses import pick_lens

_TEMPLATE = """\
Today is {today}. Pick one obscure or underappreciated music subgenre and build a playlist around it. {lens}

Return ONLY valid JSON, with no markdown fences and no text before or after it, using exactly these keys: "genre", "description", "playlist_name", "quote", "quote_source", "tracks".

- "genre": the subgenre's name.
- "description": 2 to 3 plain-English sentences about the sound and where it came from.
- "playlist_name": a short, evocative playlist title. Do not put a date in it.
- "quote": a short pull quote or vivid historical or critical line about the genre.
- "quote_source": who said or wrote the quote. If you are not sure, use an empty string rather than inventing one.
- "tracks": an array of 14 to 18 objects, each with exactly two string keys: "artist" (the artist or band name) and "title" (one specific, canonical studio song by that artist).

Rules for tracks:
- Never return bare artist-name strings.
- Titles must be real released songs, not albums. Give the song title alone: no artist prefix, no "official video" suffix, no remix or live qualifier.
- Use at most two entries per artist, with different songs.
- Favor artists whose canonical studio recordings are easy to find on YouTube Music. Avoid acts whose results are mostly live videos, demos, bootlegs, reactions or full-album uploads.

Be opinionated, specific and enthusiastic.{taste}

Avoid repeating these recently used genres: {recent}."""


def build_prompt(
    *,
    today: dt.date | str,
    recent_genres: list[str],
    taste: str = "",
    lens: str | None = None,
) -> str:
    """Build the concept prompt; lens is random unless given."""
    recent = ", ".join(g.strip() for g in recent_genres if g and g.strip()) or "none"
    note = taste.strip()
    return _TEMPLATE.format(
        today=today.isoformat() if isinstance(today, dt.date) else str(today),
        lens=lens if lens is not None else pick_lens(),
        taste=f"\n\nThe listener's taste note: {note}" if note else "",
        recent=recent,
    )


def repair_prompt(prompt: str, reasons: list[str]) -> str:
    """Append validation errors so the provider can fix its previous answer."""
    listed = "\n".join(f"- {r}" for r in reasons)
    return (
        f"{prompt}\n\nYour previous answer was rejected for these reasons:\n{listed}\n"
        "Write a new answer that fixes every one of them. Return only the JSON object."
    )
