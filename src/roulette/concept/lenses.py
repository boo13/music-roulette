"""Random creative lenses that push each day's concept somewhere different."""

from __future__ import annotations

import random

ERA_LENSES = [
    "Favor genres rooted in the early 1970s.",
    "Favor genres from the mid-1980s synthesizer explosion.",
    "Favor genres that emerged in the late 1990s.",
    "Favor genres from the post-war 1950s underground.",
    "Favor genres from the 2000s blog era.",
    "Favor genres born in the analog 1960s counterculture.",
    "Favor genres shaped by early 2010s internet culture.",
    "Favor genres carrying the spirit of the late 1970s.",
    "Favor genres distinctly mid-1990s in character.",
    "Favor genres with roots in the pre-rock 1940s or earlier.",
]

GEOGRAPHY_LENSES = [
    "Favor genres from the UK post-punk diaspora.",
    "Favor genres rooted in the American Deep South.",
    "Favor genres originating in West Africa.",
    "Favor genres from the Brazilian underground.",
    "Favor genres tied to the Berlin or Düsseldorf electronic scene.",
    "Favor genres emerging from the Caribbean diaspora.",
    "Favor genres rooted in Scandinavian or Nordic musical traditions.",
    "Favor genres from the Japanese experimental underground.",
    "Favor genres originating in the American Midwest or Great Plains.",
    "Favor genres tied to Jamaican sound system culture.",
    "Favor genres from the New York loft jazz scene.",
    "Favor genres from the Australian or New Zealand indie underground.",
]

SONIC_LENSES = [
    "Favor genres characterized by lo-fi four-track recording aesthetics.",
    "Favor genres defined by lush, layered studio production.",
    "Favor genres built on heavy distortion and feedback.",
    "Favor genres marked by pristine acoustic clarity.",
    "Favor genres driven by repetition and gradual transformation.",
    "Favor genres shaped by sampling and collage techniques.",
    "Favor genres centered on drone and sustained tones.",
    "Favor genres featuring radical dynamic contrasts between quiet and loud.",
    "Favor genres built on polyrhythmic complexity.",
    "Favor genres defined by spacious reverb and echo effects.",
]

INSTRUMENT_LENSES = [
    "Favor genres built around prominent bass lines.",
    "Favor genres driven by brass or horn sections.",
    "Favor genres anchored by pedal steel or slide guitar.",
    "Favor genres centered on keyboard or organ textures.",
    "Favor genres dominated by percussion and drum patterns.",
    "Favor genres featuring prominent strings or orchestration.",
    "Favor genres built around vocal harmonies as the primary instrument.",
    "Favor genres driven by woodwinds — saxophone, flute, or clarinet.",
    "Favor genres anchored by fingerpicked or arpeggiated guitar.",
    "Favor genres centered on electronic synthesis and sequencing.",
]

INFLUENCE_LENSES = [
    "Favor a genre that directly influenced hip-hop but is rarely credited.",
    "Favor a genre that was a precursor to ambient music.",
    "Favor a genre that punk borrowed from heavily.",
    "Favor a genre that fed directly into modern R&B production.",
    "Favor a genre that shaped electronic dance music before the term existed.",
    "Favor a genre that indie rock rediscovered decades later.",
    "Favor a genre whose ideas were absorbed into film scoring.",
    "Favor a genre that country music co-opted and smoothed over.",
    "Favor a genre that directly shaped what became post-rock.",
    "Favor a genre that influenced modern jazz fusion.",
]

CULTURAL_LENSES = [
    "Favor a genre tied to a specific subculture or political movement.",
    "Favor a genre made for a specific physical context — a dance hall, church, or protest.",
    "Favor a genre emerging from a diaspora community preserving identity through sound.",
    "Favor a genre created as deliberate opposition to mainstream commercial music.",
    "Favor a genre tied to a regional identity that never crossed over nationally.",
    "Favor a genre born from the collision of two distinct musical traditions.",
    "Favor a genre created within an insular artistic community or collective.",
    "Favor a genre that was censored, banned, or suppressed.",
    "Favor a genre tied to a specific technological shift — a new instrument, format, or distribution method.",
    "Favor a genre created by artists who were self-taught or working outside formal training.",
]

AXES: list[list[str]] = [
    ERA_LENSES,
    GEOGRAPHY_LENSES,
    SONIC_LENSES,
    INSTRUMENT_LENSES,
    INFLUENCE_LENSES,
    CULTURAL_LENSES,
]


def pick_lens(rng: random.Random | None = None) -> str:
    """Pick an axis, then one directive sentence from it."""
    r = rng or random
    return r.choice(r.choice(AXES))
