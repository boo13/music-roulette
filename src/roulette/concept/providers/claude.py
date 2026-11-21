"""Claude: `claude -p` on the subscription, or the Anthropic API."""

from __future__ import annotations

import json
import os
import shutil
import tempfile

from roulette.concept.providers._common import ProviderError, api_key, binary, import_sdk, run, short
from roulette.concept.schema import JSON_SCHEMA
from roulette.config import ProviderConfig

NAME = "claude"


def generate(prompt: str, pc: ProviderConfig) -> str:
    """Return the model's raw answer text."""
    return _api(prompt, pc) if pc.route == "api" else _login(prompt, pc)


def login_command(prompt: str, pc: ProviderConfig) -> list[str]:
    return [
        binary(pc, "claude"),
        "-p",
        "--model",
        pc.model,
        "--output-format",
        "json",
        "--json-schema",
        json.dumps(JSON_SCHEMA),
        "--tools",
        "",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--disable-slash-commands",
        prompt,
    ]


def _login(prompt: str, pc: ProviderConfig) -> str:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("ANTHROPIC_API_KEY", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")
    }
    with tempfile.TemporaryDirectory(prefix="roulette-claude-") as tmp:
        result = run(login_command(prompt, pc), name=NAME, timeout=pc.timeout_s, cwd=tmp, env=env)
    return parse_login_output(result.stdout)


def parse_login_output(stdout: str) -> str:
    """Pull the answer out of `claude -p --output-format json`."""
    lines = [ln for ln in stdout.strip().splitlines() if ln.strip()]
    if not lines:
        raise ProviderError(f"{NAME}: empty response from claude -p")
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        try:
            data = json.loads(lines[-1])
        except json.JSONDecodeError as exc:
            raise ProviderError(f"{NAME}: claude -p did not return JSON: {short(stdout)}") from exc
    if isinstance(data, list):
        data = next((d for d in reversed(data) if isinstance(d, dict) and d.get("type") == "result"), {})
    if not isinstance(data, dict):
        raise ProviderError(f"{NAME}: unexpected claude -p output: {short(stdout)}")
    if data.get("is_error") or (data.get("subtype") and data.get("subtype") != "success"):
        detail = data.get("result") or data.get("error") or data.get("subtype") or "unknown error"
        raise ProviderError(f"{NAME}: {short(str(detail))}")
    structured = data.get("structured_output")
    if isinstance(structured, (dict, list)):
        return json.dumps(structured)
    text = data.get("result")
    if not isinstance(text, str) or not text.strip():
        raise ProviderError(f"{NAME}: empty answer from claude -p")
    return text


def _api(prompt: str, pc: ProviderConfig) -> str:
    anthropic = import_sdk("anthropic", NAME, "claude")
    client = anthropic.Anthropic(
        api_key=api_key("ANTHROPIC_API_KEY", NAME),
        timeout=pc.timeout_s,
        max_retries=0,
    )
    response = client.messages.create(
        model=pc.model,
        max_tokens=16000,
        messages=[{"role": "user", "content": prompt}],
        output_config={"format": {"type": "json_schema", "schema": JSON_SCHEMA}},
    )
    stop = getattr(response, "stop_reason", None)
    if stop == "refusal":
        raise ProviderError(f"{NAME}: the model refused the request")
    if stop not in ("end_turn", "stop_sequence"):
        raise ProviderError(f"{NAME}: answer stopped early (stop_reason {stop}); invalid output")
    text = "".join(getattr(b, "text", "") for b in response.content if getattr(b, "type", "") == "text")
    if not text.strip():
        raise ProviderError(f"{NAME}: empty answer from the API")
    return text


def check_login(pc: ProviderConfig) -> tuple[bool, str]:
    exe = binary(pc, "claude")
    if not shutil.which(exe):
        return False, f"{NAME}: command {exe} is not installed; install Claude Code or set [concept.{NAME}].command"
    try:
        result = run([exe, "auth", "status"], name=NAME, timeout=30)
        status = json.loads(result.stdout)
    except (ProviderError, json.JSONDecodeError) as exc:
        return False, f"{NAME}: could not read sign-in status: {short(str(exc))}"
    if not status.get("loggedIn"):
        return False, f"{NAME}: not signed in; run `claude auth login`"
    return True, f"{NAME}: claude is installed and signed in; model {pc.model} is not verified until first use or `roulette doctor --deep`"


def list_api_models(pc: ProviderConfig) -> list[str]:
    anthropic = import_sdk("anthropic", NAME, "claude")
    client = anthropic.Anthropic(
        api_key=api_key("ANTHROPIC_API_KEY", NAME),
        timeout=pc.timeout_s,
        max_retries=0,
    )
    return [m.id for m in client.models.list(limit=1000)]


def deep_check(pc: ProviderConfig, timeout_s: int) -> None:
    if pc.route == "api":
        anthropic = import_sdk("anthropic", NAME, "claude")
        client = anthropic.Anthropic(
            api_key=api_key("ANTHROPIC_API_KEY", NAME),
            timeout=timeout_s,
            max_retries=0,
        )
        client.messages.create(
            model=pc.model,
            max_tokens=4,
            messages=[{"role": "user", "content": "Reply with the single word ok."}],
        )
        return
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("ANTHROPIC_API_KEY", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")
    }
    command = [
        binary(pc, "claude"),
        "-p",
        "--model",
        pc.model,
        "--output-format",
        "text",
        "--tools",
        "",
        "--no-session-persistence",
        "Reply with the single word ok.",
    ]
    with tempfile.TemporaryDirectory(prefix="roulette-claude-") as tmp:
        run(command, name=NAME, timeout=timeout_s, cwd=tmp, env=env)
