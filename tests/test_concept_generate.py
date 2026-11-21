import json
import logging
import subprocess
from types import SimpleNamespace

import pytest

from roulette import concept as concept_pkg
from roulette.concept import providers
from roulette.concept.providers import ProviderError
from roulette.config import from_dict, load_defaults
from roulette.types import ConceptError

GOOD = json.dumps(
    {
        "genre": "Dunedin sound",
        "description": "Jangle.",
        "playlist_name": "Jangle South",
        "quote": "",
        "quote_source": "",
        "tracks": [{"artist": f"Band {i}", "title": f"Song {i}"} for i in range(15)],
    }
)
BAD = json.dumps({"genre": "", "description": "x", "playlist_name": "y", "tracks": ["The Clean"]})


@pytest.fixture
def config():
    return from_dict(load_defaults())


def fake(monkeypatch, name, *answers):
    calls = []

    def generate(prompt, pc):
        calls.append(prompt)
        answer = answers[min(len(calls), len(answers)) - 1]
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setitem(providers.MODULES, name, SimpleNamespace(generate=generate))
    return calls


def run(config):
    return concept_pkg.generate(config, today="2026-11-20", recent_genres=["Zouk"])


def test_first_provider_wins(config, monkeypatch):
    calls = fake(monkeypatch, "claude", GOOD)
    other = fake(monkeypatch, "gemini", GOOD)
    c = run(config)
    assert (c.provider, c.model, c.label) == ("claude", "claude-opus-5-5", "Opus 5.5")
    assert c.fallback_reasons == []
    assert len(calls) == 1 and not other
    assert "Zouk" in calls[0]


def test_repair_retry_once(config, monkeypatch):
    calls = fake(monkeypatch, "claude", BAD, GOOD)
    c = run(config)
    assert c.provider == "claude" and len(calls) == 2
    assert "rejected" in calls[1] and "genre is missing or empty" in calls[1]
    assert "bare artist name" in calls[1]
    assert c.fallback_reasons == []


def test_repair_fails_then_falls_through(config, monkeypatch, caplog):
    claude_calls = fake(monkeypatch, "claude", BAD, BAD)
    fake(monkeypatch, "gemini", GOOD)
    with caplog.at_level(logging.WARNING, logger="roulette.concept"):
        c = run(config)
    assert len(claude_calls) == 2
    assert c.provider == "gemini" and c.label == "Argon"
    assert len(c.fallback_reasons) == 1 and c.fallback_reasons[0].startswith("claude failed (invalid_output)")
    assert any(r.levelno == logging.WARNING and "claude" in r.getMessage() for r in caplog.records)


def test_fallback_order_with_reasons(config, monkeypatch, caplog):
    fake(monkeypatch, "claude", ProviderError("claude: exit 1: You've hit your usage limit. Try again at 11:35 PM."))
    fake(monkeypatch, "gemini", ProviderError("gemini: 404 NOT_FOUND. This model models/gemini-2.0-flash is no longer available."))
    codex_calls = fake(monkeypatch, "codex", GOOD)
    with caplog.at_level(logging.WARNING, logger="roulette.concept"):
        c = run(config)
    assert c.provider == "codex" and c.model == "gpt-5.6-sol" and c.label == "Sol"
    assert len(codex_calls) == 1
    assert c.fallback_reasons[0].startswith("claude failed (usage_limit): exit 1: You've hit")
    assert c.fallback_reasons[1].startswith("gemini failed (model_retired)")
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2 and "usage_limit" in warnings[0] and "model_retired" in warnings[1]


def test_timeout_falls_through(config, monkeypatch):
    err = ProviderError("claude: timed out after 240s")
    err.__cause__ = subprocess.TimeoutExpired(["claude"], 240)
    fake(monkeypatch, "claude", err)
    fake(monkeypatch, "gemini", GOOD)
    c = run(config)
    assert c.provider == "gemini"
    assert c.fallback_reasons == ["claude failed (timeout): timed out after 240s"]


def test_unexpected_exception_falls_through(config, monkeypatch):
    fake(monkeypatch, "claude", RuntimeError("boom"))
    fake(monkeypatch, "gemini", GOOD)
    c = run(config)
    assert c.fallback_reasons == ["claude failed (other): boom"]


def test_all_fail(config, monkeypatch):
    fake(monkeypatch, "claude", ProviderError("claude: command claude is not installed; install it"))
    fake(monkeypatch, "gemini", ProviderError("gemini: 429 RESOURCE_EXHAUSTED quota exceeded"))
    fake(monkeypatch, "codex", BAD, BAD)
    with pytest.raises(ConceptError) as err:
        run(config)
    msg = str(err.value)
    assert "claude failed (not_installed)" in msg
    assert "gemini failed (usage_limit)" in msg
    assert "codex failed (invalid_output)" in msg


def test_unknown_and_unconfigured_providers(config, monkeypatch):
    config.providers = ["mistral", "claude"]
    del config.provider["claude"]
    with pytest.raises(ConceptError) as err:
        run(config)
    assert "mistral" in str(err.value) and "no [concept.claude] section" in str(err.value)


def test_taste_reaches_prompt(config, monkeypatch):
    config.taste = "more women, no metal"
    calls = fake(monkeypatch, "claude", GOOD)
    run(config)
    assert "more women, no metal" in calls[0]
