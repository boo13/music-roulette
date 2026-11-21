"""Codex: `codex exec` on the ChatGPT login, or the OpenAI API."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

from roulette.concept.providers._common import ProviderError, api_key, binary, import_sdk, run, short
from roulette.concept.schema import JSON_SCHEMA
from roulette.config import ProviderConfig

NAME = "codex"


def generate(prompt: str, pc: ProviderConfig) -> str:
    """Return the model's raw answer text."""
    return _api(prompt, pc) if pc.route == "api" else _login(prompt, pc)


def login_command(prompt: str, pc: ProviderConfig, workdir: Path) -> list[str]:
    cmd = [
        binary(pc, "codex"),
        "exec",
        "--sandbox",
        "read-only",
        "--skip-git-repo-check",
        "--ephemeral",
        "--cd",
        str(workdir),
        "--output-schema",
        str(workdir / "schema.json"),
        "--output-last-message",
        str(workdir / "last_message.txt"),
    ]
    if pc.model:
        cmd.extend(["--model", pc.model])
    cmd.append(prompt)
    return cmd


def _login(prompt: str, pc: ProviderConfig) -> str:
    with tempfile.TemporaryDirectory(prefix="roulette-codex-") as tmp:
        workdir = Path(tmp)
        (workdir / "schema.json").write_text(json.dumps(JSON_SCHEMA))
        env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"}
        run(login_command(prompt, pc, workdir), name=NAME, timeout=pc.timeout_s, cwd=workdir, env=env)
        out = workdir / "last_message.txt"
        text = out.read_text().strip() if out.exists() else ""
    if not text:
        raise ProviderError(f"{NAME}: codex exec finished without an answer (empty response)")
    return text


def _api(prompt: str, pc: ProviderConfig) -> str:
    openai = import_sdk("openai", NAME, "openai")
    client = openai.OpenAI(
        api_key=api_key("OPENAI_API_KEY", NAME),
        timeout=pc.timeout_s,
        max_retries=0,
    )
    response = client.responses.create(
        model=pc.model,
        input=prompt,
        text={"format": {"type": "json_schema", "name": "concept", "schema": JSON_SCHEMA, "strict": True}},
    )
    status = getattr(response, "status", "completed")
    if status not in (None, "completed"):
        raise ProviderError(f"{NAME}: answer did not complete (status {status}); invalid output")
    text = getattr(response, "output_text", "") or ""
    if not text.strip():
        raise ProviderError(f"{NAME}: empty answer from the API")
    return text


def check_login(pc: ProviderConfig) -> tuple[bool, str]:
    exe = binary(pc, "codex")
    if not shutil.which(exe):
        return False, f"{NAME}: command {exe} is not installed; install Codex or set [concept.{NAME}].command"
    try:
        result = run([exe, "login", "status"], name=NAME, timeout=30)
    except ProviderError as exc:
        return False, f"{NAME}: not signed in; run `codex login` ({short(str(exc), 120)})"
    status = (result.stdout + result.stderr).strip()
    if "not logged in" in status.lower():
        return False, f"{NAME}: not signed in; run `codex login`"
    return True, f"{NAME}: codex is installed and signed in ({short(status, 60)}); model {pc.model} is not verified until first use or `roulette doctor --deep`"


def list_api_models(pc: ProviderConfig) -> list[str]:
    openai = import_sdk("openai", NAME, "openai")
    client = openai.OpenAI(
        api_key=api_key("OPENAI_API_KEY", NAME),
        timeout=pc.timeout_s,
        max_retries=0,
    )
    return [m.id for m in client.models.list()]


def deep_check(pc: ProviderConfig, timeout_s: int) -> None:
    if pc.route == "api":
        openai = import_sdk("openai", NAME, "openai")
        client = openai.OpenAI(
            api_key=api_key("OPENAI_API_KEY", NAME),
            timeout=timeout_s,
            max_retries=0,
        )
        client.responses.create(model=pc.model, input="Reply with the single word ok.", max_output_tokens=4)
        return
    with tempfile.TemporaryDirectory(prefix="roulette-codex-") as tmp:
        workdir = Path(tmp)
        output = workdir / "last_message.txt"
        command = [
            binary(pc, "codex"),
            "exec",
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
            "--ephemeral",
            "--cd",
            str(workdir),
            "--output-last-message",
            str(output),
            "--model",
            pc.model,
            "Reply with the single word ok.",
        ]
        env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"}
        run(command, name=NAME, timeout=timeout_s, cwd=workdir, env=env)
