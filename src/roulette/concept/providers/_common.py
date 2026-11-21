"""Shared plumbing for the provider modules."""

from __future__ import annotations

import importlib
import os
import re
import signal
import subprocess
from pathlib import Path
from typing import Any

from roulette.config import ProviderConfig
from roulette.types import ConceptInvalid, RouletteError

GRACE_S = 30


class ProviderError(RouletteError):
    """A provider call failed; the message is safe to show and to classify."""


def binary(pc: ProviderConfig, default: str) -> str:
    return str(Path(pc.command).expanduser()) if pc.command else default


def short(text: str, limit: int = 300) -> str:
    one = " ".join(text.split())
    return one if len(one) <= limit else one[: limit - 1] + "…"


def run(
    cmd: list[str],
    *,
    name: str,
    timeout: float,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a CLI headless and raise ProviderError with its output on failure."""
    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
        stdout, stderr = process.communicate(timeout=timeout)
        result = subprocess.CompletedProcess(cmd, process.returncode, stdout, stderr)
    except FileNotFoundError as exc:
        raise ProviderError(
            f"{name}: command {cmd[0]} is not installed; install it or set [concept.{name}].command"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
        raise ProviderError(f"{name}: timed out after {int(timeout)}s") from exc
    if result.returncode != 0:
        detail = tail(result.stderr) or tail(result.stdout)
        raise ProviderError(f"{name}: exit {result.returncode}: {detail or 'no output'}")
    return result


def tail(text: str, lines: int = 2, limit: int = 300) -> str:
    """The end of a CLI's output, where the error is; banners and echoed prompts come first."""
    kept = [ln.strip() for ln in text.strip().splitlines() if ln.strip()][-lines:]
    one = " ".join(" ".join(kept).split())
    return one if len(one) <= limit else "…" + one[-(limit - 1) :]


def import_sdk(module: str, name: str, extra: str) -> Any:
    try:
        return importlib.import_module(module)
    except ImportError as exc:
        raise ProviderError(f"{name}: the {module} SDK is not installed; run `uv sync --extra {extra}`") from exc


def api_key(var: str, name: str) -> str:
    key = os.environ.get(var, "").strip()
    if not key:
        raise ProviderError(f"{name}: {var} is not set; export it or set [concept.{name}].route = \"login\"")
    return key


_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "not_installed",
        re.compile(r"is not installed|command not found|no such file or directory|uv sync --extra", re.I),
    ),
    (
        "model_retired",
        re.compile(
            r"no longer (?:available|offered|supported)|model\b.*\b(?:not found|does not exist|not supported|"
            r"is deprecated|has been deprecated|retired|not available)|"
            r"(?:unknown|invalid|unsupported) model|not_found_error|404 not_found",
            re.I,
        ),
    ),
    (
        "usage_limit",
        re.compile(
            r"usage limit|rate.?limit|\b429\b|quota|resource_exhausted|too many requests|credit balance|"
            r"limit reached|hit your .*limit|out of credits|overloaded",
            re.I,
        ),
    ),
    ("timeout", re.compile(r"timed out|time ?out|deadline exceeded", re.I)),
    (
        "not_signed_in",
        re.compile(
            r"not (?:logged|signed) in|please (?:log|sign) ?in|/login|unauthenticated|unauthori[sz]ed|\b401\b|"
            r"invalid api key|invalid_api_key|authentication|is not set|login required|credentials",
            re.I,
        ),
    ),
    ("invalid_output", re.compile(r"json|invalid output|empty (?:answer|response)|no answer", re.I)),
]


def classify(exc_or_text: BaseException | str) -> str:
    """Name why a provider failed: one of the fixed reason codes."""
    if isinstance(exc_or_text, BaseException):
        if isinstance(exc_or_text, ConceptInvalid):
            return "invalid_output"
        if isinstance(exc_or_text, (subprocess.TimeoutExpired, TimeoutError)):
            return "timeout"
        if isinstance(exc_or_text, FileNotFoundError):
            return "not_installed"
        cause = exc_or_text.__cause__
        if isinstance(cause, (subprocess.TimeoutExpired, TimeoutError)):
            return "timeout"
        if isinstance(cause, FileNotFoundError):
            return "not_installed"
        text = f"{type(exc_or_text).__name__}: {exc_or_text}"
    else:
        text = exc_or_text
    for reason, pattern in _PATTERNS:
        if pattern.search(text):
            return reason
    return "other"
