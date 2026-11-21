"""Model providers: each turns the prompt into raw answer text."""

from __future__ import annotations

from types import ModuleType

from roulette.concept.providers import claude, codex, gemini
from roulette.concept.providers._common import ProviderError, classify, short
from roulette.config import ProviderConfig

MODULES: dict[str, ModuleType] = {"claude": claude, "gemini": gemini, "codex": codex}

__all__ = ["MODULES", "ProviderError", "check", "classify", "deep_check", "get"]


def get(name: str) -> ModuleType:
    try:
        return MODULES[name]
    except KeyError:
        raise ProviderError(f"{name}: unknown provider; use one of {', '.join(MODULES)}") from None


def check(pc: ProviderConfig) -> tuple[bool, str]:
    """For doctor: can this provider run, and is its configured model still offered?"""
    try:
        module = get(pc.name)
    except ProviderError as exc:
        return False, str(exc)
    if not pc.model:
        return False, f"{pc.name}: no model set; set [concept.{pc.name}].model"
    if pc.route == "login":
        return module.check_login(pc)
    if pc.route != "api":
        return False, f"{pc.name}: route {pc.route!r} is not one of login, api"
    try:
        models = module.list_api_models(pc)
    except ProviderError as exc:
        return False, str(exc)
    except Exception as exc:  # noqa: BLE001 - SDK errors vary by vendor
        reason = classify(exc)
        return False, f"{pc.name}: could not list models ({reason}): {short(str(exc), 160)}"
    if pc.model not in models:
        return False, f"{pc.name}: model {pc.model} is no longer offered; set [concept.{pc.name}].model"
    return True, f"{pc.name}: API key works and model {pc.model} is offered"


def deep_check(pc: ProviderConfig, timeout_s: int = 60) -> tuple[bool, str]:
    try:
        module = get(pc.name)
        module.deep_check(pc, timeout_s)
    except Exception as exc:
        reason = classify(exc)
        fix = (
            f"; set [concept.{pc.name}].model to a supported model"
            if reason == "model_retired"
            else ""
        )
        return False, f"{pc.name}: configured model failed a real call ({reason}): {short(str(exc), 160)}{fix}"
    return True, f"{pc.name}: configured model completed a real call"
