"""Write the day's concept with the first provider that produces a valid one."""

from __future__ import annotations

import datetime as dt
import logging

from roulette.concept import providers
from roulette.concept.prompt import build_prompt, repair_prompt
from roulette.concept.providers import classify, short
from roulette.concept.schema import parse_concept
from roulette.config import Config
from roulette.types import Concept, ConceptError, ConceptInvalid

log = logging.getLogger("roulette.concept")

__all__ = ["build_prompt", "generate", "parse_concept"]


def _attempt(name: str, prompt: str, config: Config) -> Concept:
    pc = config.provider.get(name)
    if pc is None:
        raise providers.ProviderError(f"{name}: no [concept.{name}] section in the config")
    module = providers.get(name)
    try:
        concept = parse_concept(module.generate(prompt, pc))
    except ConceptInvalid as first:
        log.info("%s: invalid concept, asking once more: %s", name, first)
        concept = parse_concept(module.generate(repair_prompt(prompt, first.reasons), pc))
    concept.provider = name
    concept.model = pc.model
    concept.label = pc.label
    return concept


def generate(config: Config, *, today: dt.date | str, recent_genres: list[str]) -> Concept:
    """Try config.providers in order; raise ConceptError if none succeeds."""
    prompt = build_prompt(today=today, recent_genres=recent_genres, taste=config.taste)
    reasons: list[str] = []
    for name in config.providers:
        try:
            concept = _attempt(name, prompt, config)
        except Exception as exc:  # noqa: BLE001 - every failure is a reason to fall through
            reason = classify(exc)
            message = short(str(exc), 200).removeprefix(f"{name}: ")
            log.warning("concept provider %s failed (%s): %s", name, reason, message)
            reasons.append(f"{name} failed ({reason}): {message}")
            continue
        concept.fallback_reasons = reasons
        return concept
    listed = "; ".join(reasons) or "no providers configured in [concept].providers"
    raise ConceptError(f"no provider produced a valid concept: {listed}")
