"""Gemini: Antigravity's `agy` on the Google login, or the Gemini API."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile

from roulette.concept.providers._common import GRACE_S, ProviderError, api_key, binary, import_sdk, run, short
from roulette.concept.schema import JSON_SCHEMA
from roulette.config import ProviderConfig

NAME = "gemini"
PREFACE = "Answer directly in your reply. Do not write a plan, create files or run shell commands."
DEFAULT_EFFORT = "medium"
_EFFORT_SUFFIX = re.compile(r"-(?:low|medium|high|xhigh|max)$")


def generate(prompt: str, pc: ProviderConfig) -> str:
    """Return the model's raw answer text."""
    return _api(prompt, pc) if pc.route == "api" else _login(prompt, pc)


def agy_model(model: str) -> str:
    """agy lists each model once per effort level, so a bare name gets the default effort."""
    return model if _EFFORT_SUFFIX.search(model) else f"{model}-{DEFAULT_EFFORT}"


def login_command(prompt: str, pc: ProviderConfig) -> list[str]:
    return [
        binary(pc, "agy"),
        "--model",
        agy_model(pc.model),
        "--mode",
        "plan",
        "--print-timeout",
        f"{int(pc.timeout_s)}s",
        "--output-format",
        "json",
        "-p",
        f"{PREFACE}\n\n{prompt}",
    ]


def _env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}


def _login(prompt: str, pc: ProviderConfig) -> str:
    with tempfile.TemporaryDirectory(prefix="roulette-gemini-") as tmp:
        result = run(login_command(prompt, pc), name=NAME, timeout=pc.timeout_s + GRACE_S, cwd=tmp, env=_env())
    return parse_login_output(result.stdout)


def parse_login_output(stdout: str) -> str:
    """agy can exit 0 with no answer, so the payload's status decides."""
    lines = [ln for ln in stdout.strip().splitlines() if ln.strip()]
    try:
        data = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise ProviderError(f"{NAME}: agy did not return JSON: {short(stdout) or 'empty response'}") from exc
    if not isinstance(data, dict):
        raise ProviderError(f"{NAME}: unexpected agy output: {short(stdout)}")
    response = data.get("response")
    if data.get("status") != "SUCCESS" or not isinstance(response, str) or not response.strip():
        raise ProviderError(f"{NAME}: no answer from agy (status {data.get('status')}): {short(str(data.get('error', '')))}")
    return response


def _api(prompt: str, pc: ProviderConfig) -> str:
    genai = import_sdk("google.genai", NAME, "gemini")
    client = genai.Client(
        api_key=api_key("GEMINI_API_KEY", NAME),
        http_options={"timeout": pc.timeout_s * 1000},
    )
    response = client.models.generate_content(
        model=pc.model,
        contents=prompt,
        config={"response_mime_type": "application/json", "response_json_schema": JSON_SCHEMA},
    )
    text = getattr(response, "text", None) or ""
    if not text.strip():
        raise ProviderError(f"{NAME}: empty answer from the API")
    return text


def list_login_models(pc: ProviderConfig) -> list[str]:
    result = run([binary(pc, "agy"), "models"], name=NAME, timeout=60, env=_env())
    return [ln.split()[0] for ln in result.stdout.splitlines() if ln.strip() and not ln.startswith("Fetching")]


def check_login(pc: ProviderConfig) -> tuple[bool, str]:
    exe = binary(pc, "agy")
    if not shutil.which(exe):
        return False, f"{NAME}: command {exe} is not installed; install Antigravity or set [concept.{NAME}].command"
    try:
        models = list_login_models(pc)
    except ProviderError as exc:
        return False, f"{NAME}: agy could not list models; is it signed in? ({short(str(exc), 160)})"
    wanted = agy_model(pc.model)
    if wanted not in models:
        return False, f"{NAME}: model {pc.model} is no longer offered by agy; set [concept.{NAME}].model"
    return True, f"{NAME}: agy is installed and signed in; model {wanted} is offered"


def list_api_models(pc: ProviderConfig) -> list[str]:
    genai = import_sdk("google.genai", NAME, "gemini")
    client = genai.Client(
        api_key=api_key("GEMINI_API_KEY", NAME),
        http_options={"timeout": pc.timeout_s * 1000},
    )
    return [str(m.name).removeprefix("models/") for m in client.models.list()]


def deep_check(pc: ProviderConfig, timeout_s: int) -> None:
    if pc.route == "api":
        genai = import_sdk("google.genai", NAME, "gemini")
        client = genai.Client(
            api_key=api_key("GEMINI_API_KEY", NAME),
            http_options={"timeout": timeout_s * 1000},
        )
        client.models.generate_content(model=pc.model, contents="Reply with the single word ok.")
        return
    probe = ProviderConfig(**{**pc.__dict__, "timeout_s": timeout_s})
    with tempfile.TemporaryDirectory(prefix="roulette-gemini-") as tmp:
        run(login_command("Reply with the single word ok.", probe), name=NAME, timeout=timeout_s, cwd=tmp, env=_env())
