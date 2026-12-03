import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from roulette.concept import providers
from roulette.concept.providers import ProviderError, claude, codex, file, gemini
from roulette.concept.providers import _common
from roulette.config import ProviderConfig
from roulette.types import ConceptInvalid

ANSWER = json.dumps(
    {
        "genre": "g",
        "description": "d",
        "playlist_name": "n",
        "quote": "",
        "quote_source": "",
        "tracks": [{"artist": f"A{i}", "title": f"T{i}"} for i in range(10)],
    }
)


def pc(name, route="login", model="model-x", **kw):
    return ProviderConfig(name=name, route=route, model=model, label=name.title(), **kw)


class FakeRun:
    def __init__(self, stdout="", stderr="", returncode=0, exc=None, on_call=None):
        self.stdout, self.stderr, self.returncode, self.exc, self.on_call = stdout, stderr, returncode, exc, on_call
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        if self.on_call:
            self.on_call(cmd, kw)
        parent = self

        class Process:
            pid = 1234
            returncode = parent.returncode

            def communicate(self, timeout=None):
                if timeout is not None:
                    parent.calls[-1][1]["timeout"] = timeout
                if parent.exc and timeout is not None:
                    raise parent.exc
                return parent.stdout, parent.stderr

        return Process()


@pytest.fixture
def fake_run(monkeypatch):
    def install(**kw):
        fr = FakeRun(**kw)
        monkeypatch.setattr(_common.subprocess, "Popen", fr)
        monkeypatch.setattr(_common.os, "killpg", lambda *args: None)
        return fr

    return install


# --- classify -------------------------------------------------------------


@pytest.mark.parametrize(
    "text, reason",
    [
        ("404 NOT_FOUND. {'error': {'code': 404, 'message': 'This model models/gemini-2.0-flash is no longer available "
         "to new users.', 'status': 'NOT_FOUND'}}", "model_retired"),
        ("codex: exit 1: ERROR: You've hit your usage limit. Upgrade to Pro or try again at 11:35 PM.", "usage_limit"),
        ("gemini: 429 RESOURCE_EXHAUSTED quota exceeded", "usage_limit"),
        ("claude: timed out after 240s", "timeout"),
        ("claude: command claude is not installed; install it", "not_installed"),
        ("claude: the anthropic SDK is not installed; run `uv sync --extra claude`", "not_installed"),
        ("Invalid API key · Please run /login", "not_signed_in"),
        ("claude: ANTHROPIC_API_KEY is not set; export it", "not_signed_in"),
        ("codex: codex exec finished without an answer (empty response)", "invalid_output"),
        ("something odd", "other"),
    ],
)
def test_classify_text(text, reason):
    assert providers.classify(text) == reason


def test_classify_exceptions():
    assert providers.classify(subprocess.TimeoutExpired(["x"], 1)) == "timeout"
    assert providers.classify(ConceptInvalid(["genre is missing"])) == "invalid_output"
    assert providers.classify(FileNotFoundError("claude")) == "not_installed"
    assert providers.classify(ProviderError("gemini: 404 ... is no longer available")) == "model_retired"


def test_run_wraps_timeout_and_missing(fake_run):
    fake_run(exc=subprocess.TimeoutExpired(["codex"], 5))
    with pytest.raises(ProviderError) as err:
        _common.run(["codex"], name="codex", timeout=5)
    assert providers.classify(err.value) == "timeout"
    fake_run(exc=FileNotFoundError("nope"))
    with pytest.raises(ProviderError) as err:
        _common.run(["/no/codex"], name="codex", timeout=5)
    assert providers.classify(err.value) == "not_installed"
    assert "[concept.codex].command" in str(err.value)


def test_run_starts_session_and_kills_process_group_on_timeout(fake_run, monkeypatch):
    killed = []
    fr = fake_run(exc=subprocess.TimeoutExpired(["tool"], 5))
    monkeypatch.setattr(_common.os, "killpg", lambda pid, sig: killed.append((pid, sig)))
    with pytest.raises(ProviderError):
        _common.run(["tool"], name="provider", timeout=5)
    assert fr.calls[0][1]["start_new_session"] is True
    assert killed == [(1234, _common.signal.SIGKILL)]


def test_run_nonzero_includes_stdout_and_stderr(fake_run):
    fake_run(returncode=1, stdout="You've hit your usage limit. Try again at 11:35 PM.", stderr="")
    with pytest.raises(ProviderError) as err:
        _common.run(["codex"], name="codex", timeout=5)
    assert providers.classify(err.value) == "usage_limit"


# --- claude login ---------------------------------------------------------


def test_claude_login_command_and_structured_output(fake_run, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    out = {"type": "result", "subtype": "success", "is_error": False, "result": "", "structured_output": json.loads(ANSWER)}
    fr = fake_run(stdout=json.dumps(out))
    text = claude.generate("PROMPT", pc("claude", model="claude-opus-5-5", timeout_s=99))
    assert json.loads(text)["genre"] == "g"
    cmd, kw = fr.calls[0]
    assert cmd[:2] == ["claude", "-p"]
    assert cmd[cmd.index("--model") + 1] == "claude-opus-5-5"
    assert cmd[cmd.index("--output-format") + 1] == "json"
    assert json.loads(cmd[cmd.index("--json-schema") + 1])["required"]
    assert cmd[cmd.index("--tools") + 1] == ""
    assert cmd[-1] == "PROMPT"
    assert kw["timeout"] == 99 and "CLAUDECODE" not in kw["env"]
    assert "ANTHROPIC_API_KEY" not in kw["env"]
    assert kw["cwd"] and not Path(kw["cwd"]).exists()


def test_claude_login_result_text_and_command_override(fake_run):
    fr = fake_run(stdout=json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": ANSWER}))
    assert claude.generate("P", pc("claude", command="/opt/bin/claude")) == ANSWER
    assert fr.calls[0][0][0] == "/opt/bin/claude"


def test_claude_login_is_error(fake_run):
    fake_run(stdout=json.dumps({"type": "result", "subtype": "success", "is_error": True, "result": "Not logged in · Please run /login"}))
    with pytest.raises(ProviderError) as err:
        claude.generate("P", pc("claude"))
    assert providers.classify(err.value) == "not_signed_in"


# --- codex login ----------------------------------------------------------


def test_codex_login_reads_last_message(fake_run):
    seen = {}

    def write(cmd, kw):
        seen["schema"] = json.loads(Path(cmd[cmd.index("--output-schema") + 1]).read_text())
        Path(cmd[cmd.index("--output-last-message") + 1]).write_text(ANSWER)

    fr = fake_run(on_call=write)
    assert codex.generate("PROMPT", pc("codex", model="gpt-5.6-sol")) == ANSWER
    cmd, _ = fr.calls[0]
    assert cmd[:4] == ["codex", "exec", "--sandbox", "read-only"]
    assert "--skip-git-repo-check" in cmd and "--ephemeral" in cmd
    assert cmd[cmd.index("--model") + 1] == "gpt-5.6-sol" and cmd[-1] == "PROMPT"
    assert seen["schema"]["additionalProperties"] is False


def test_codex_login_removes_api_key(fake_run, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret")

    def write(cmd, kw):
        Path(cmd[cmd.index("--output-last-message") + 1]).write_text(ANSWER)

    fr = fake_run(on_call=write)
    codex.generate("PROMPT", pc("codex"))
    assert "OPENAI_API_KEY" not in fr.calls[0][1]["env"]


def test_codex_login_usage_limit(fake_run):
    fake_run(returncode=1, stderr="ERROR: You've hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/pro), or try again at 11:35 PM.")
    with pytest.raises(ProviderError) as err:
        codex.generate("P", pc("codex"))
    assert providers.classify(err.value) == "usage_limit"


def test_codex_usage_limit_after_banner_and_prompt(fake_run):
    banner = "\n".join(
        ["OpenAI Codex v1.0", "--------", "workdir: /tmp/roulette-codex-x", "model: gpt-5.6-sol", "sandbox: read-only",
         "--------", "user", "Return ONLY valid JSON " + "with these keys and rules " * 40]
    )
    fake_run(returncode=1, stderr=banner + "\nERROR: You've hit your usage limit. Try again at 11:35 PM.\n")
    with pytest.raises(ProviderError) as err:
        codex.generate("P", pc("codex"))
    assert providers.classify(err.value) == "usage_limit"
    assert "usage limit" in str(err.value) and "workdir" not in str(err.value)


def test_codex_login_no_message(fake_run):
    fake_run()
    with pytest.raises(ProviderError) as err:
        codex.generate("P", pc("codex"))
    assert providers.classify(err.value) == "invalid_output"


def test_codex_timeout(fake_run):
    fake_run(exc=subprocess.TimeoutExpired(["codex"], 240))
    with pytest.raises(ProviderError) as err:
        codex.generate("P", pc("codex"))
    assert providers.classify(err.value) == "timeout"


# --- gemini login ---------------------------------------------------------


def test_gemini_login_command_and_payload(fake_run, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    payload = json.dumps({"status": "SUCCESS", "response": ANSWER})
    fr = fake_run(stdout="some log line\n" + payload + "\n")
    assert gemini.generate("PROMPT", pc("gemini", model="gemini-4-argon", timeout_s=100)) == ANSWER
    cmd, kw = fr.calls[0]
    assert cmd[0] == "agy"
    assert cmd[cmd.index("--model") + 1] == "gemini-4-argon-medium"
    assert cmd[cmd.index("--mode") + 1] == "plan"
    assert cmd[cmd.index("--print-timeout") + 1] == "100s"
    assert cmd[cmd.index("--output-format") + 1] == "json"
    assert cmd[-1].startswith(gemini.PREFACE) and cmd[-1].endswith("PROMPT")
    assert "GEMINI_API_KEY" not in kw["env"]
    assert kw["timeout"] > 100


def test_agy_model_keeps_explicit_effort():
    assert gemini.agy_model("gemini-4-argon-high") == "gemini-4-argon-high"
    assert gemini.agy_model("gemini-4-argon") == "gemini-4-argon-medium"


def test_gemini_login_exit_zero_without_answer(fake_run):
    fake_run(stdout=json.dumps({"status": "ERROR", "response": "", "error": "tool denied"}))
    with pytest.raises(ProviderError) as err:
        gemini.generate("P", pc("gemini"))
    assert "no answer" in str(err.value)
    assert providers.classify(err.value) == "invalid_output"


def test_gemini_login_garbage(fake_run):
    fake_run(stdout="not json at all")
    with pytest.raises(ProviderError):
        gemini.generate("P", pc("gemini"))


# --- api routes -----------------------------------------------------------


class FakeAnthropicMessages:
    def __init__(self, stop_reason, text=ANSWER):
        self.stop_reason, self.text, self.kwargs = stop_reason, text, None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(stop_reason=self.stop_reason, content=[SimpleNamespace(type="text", text=self.text)])


def install_anthropic(monkeypatch, stop_reason="end_turn", models=("claude-opus-5-5",)):
    messages = FakeAnthropicMessages(stop_reason)
    client = SimpleNamespace(
        messages=messages, models=SimpleNamespace(list=lambda **kw: [SimpleNamespace(id=m) for m in models])
    )
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=lambda **kw: client))
    return messages


def test_claude_api_structured_output(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    messages = install_anthropic(monkeypatch)
    assert claude.generate("P", pc("claude", route="api", model="claude-opus-5-5")) == ANSWER
    kw = messages.kwargs
    assert kw["model"] == "claude-opus-5-5" and kw["max_tokens"] == 16000
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["output_config"]["format"]["schema"]["required"]
    assert not {"temperature", "top_p", "thinking"} & set(kw)
    assert [m["role"] for m in kw["messages"]] == ["user"]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_claude_api_bad_stop_reason(monkeypatch, stop):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    install_anthropic(monkeypatch, stop_reason=stop)
    with pytest.raises(ProviderError) as err:
        claude.generate("P", pc("claude", route="api"))
    assert stop in str(err.value) or "refused" in str(err.value)


def test_api_missing_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    install_anthropic(monkeypatch)
    with pytest.raises(ProviderError) as err:
        claude.generate("P", pc("claude", route="api"))
    assert "ANTHROPIC_API_KEY is not set" in str(err.value)
    assert "\n" not in str(err.value)


def test_api_missing_sdk(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    monkeypatch.setitem(sys.modules, "openai", None)
    with pytest.raises(ProviderError) as err:
        codex.generate("P", pc("codex", route="api"))
    assert "uv sync --extra openai" in str(err.value)
    assert providers.classify(err.value) == "not_installed"


def test_gemini_api(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    seen = {}

    def generate_content(**kw):
        seen.update(kw)
        return SimpleNamespace(text=ANSWER)

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    client_options = []
    monkeypatch.setitem(sys.modules, "google.genai", SimpleNamespace(Client=lambda **kw: client_options.append(kw) or client))
    assert gemini.generate("P", pc("gemini", route="api", model="configured-model", timeout_s=17)) == ANSWER
    assert seen["model"] == "configured-model"
    assert seen["config"]["response_mime_type"] == "application/json"
    assert client_options[0]["http_options"] == {"timeout": 17000}


def test_gemini_model_list_has_timeout(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    options = []
    client = SimpleNamespace(models=SimpleNamespace(list=lambda: []))
    monkeypatch.setitem(sys.modules, "google.genai", SimpleNamespace(Client=lambda **kw: options.append(kw) or client))
    gemini.list_api_models(pc("gemini", route="api", timeout_s=9))
    assert options[0]["http_options"] == {"timeout": 9000}


def test_gemini_api_retired_model_error_classified(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")

    def generate_content(**kw):
        raise RuntimeError("404 NOT_FOUND. This model models/gemini-2.0-flash is no longer available.")

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setitem(sys.modules, "google.genai", SimpleNamespace(Client=lambda **kw: client))
    with pytest.raises(RuntimeError) as err:
        gemini.generate("P", pc("gemini", route="api", model="gemini-2.0-flash"))
    assert providers.classify(err.value) == "model_retired"


def test_openai_api(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    seen = {}

    def create(**kw):
        seen.update(kw)
        return SimpleNamespace(status="completed", output_text=ANSWER)

    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    options = []
    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=lambda **kw: options.append(kw) or client))
    assert codex.generate("P", pc("codex", route="api", model="gpt-5.6-sol")) == ANSWER
    assert seen["text"]["format"]["type"] == "json_schema" and seen["model"] == "gpt-5.6-sol"
    assert options[0]["max_retries"] == 0


def test_anthropic_api_disables_retries(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    options = []
    messages = FakeAnthropicMessages("end_turn")
    client = SimpleNamespace(messages=messages)
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=lambda **kw: options.append(kw) or client))
    claude.generate("P", pc("claude", route="api"))
    assert options[0]["max_retries"] == 0


# --- check ----------------------------------------------------------------


def test_check_api_model_present_and_retired(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    install_anthropic(monkeypatch, models=("claude-opus-5-5",))
    ok, msg = providers.check(pc("claude", route="api", model="claude-opus-5-5"))
    assert ok, msg
    ok, msg = providers.check(pc("claude", route="api", model="claude-old"))
    assert not ok and msg == "claude: model claude-old is no longer offered; set [concept.claude].model"


def test_check_gemini_api_retired(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    client = SimpleNamespace(models=SimpleNamespace(list=lambda: [SimpleNamespace(name="models/gemini-2.5-flash")]))
    monkeypatch.setitem(sys.modules, "google.genai", SimpleNamespace(Client=lambda **kw: client))
    ok, msg = providers.check(pc("gemini", route="api", model="gemini-2.0-flash"))
    assert not ok
    assert msg == "gemini: model gemini-2.0-flash is no longer offered; set [concept.gemini].model"


def test_check_api_no_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(codex, "import_sdk", lambda *a: SimpleNamespace(OpenAI=lambda **kw: None))
    ok, msg = providers.check(pc("codex", route="api"))
    assert not ok and "OPENAI_API_KEY" in msg


def test_check_login_not_installed(monkeypatch):
    monkeypatch.setattr(claude.shutil, "which", lambda exe: None)
    ok, msg = providers.check(pc("claude"))
    assert not ok and "not installed" in msg


def test_check_login_claude_signed_in_and_out(monkeypatch, fake_run):
    monkeypatch.setattr(claude.shutil, "which", lambda exe: "/bin/claude")
    fake_run(stdout=json.dumps({"loggedIn": True}))
    assert providers.check(pc("claude"))[0]
    assert "not verified until first use or `roulette doctor --deep`" in providers.check(pc("claude"))[1]
    fake_run(stdout=json.dumps({"loggedIn": False}))
    ok, msg = providers.check(pc("claude"))
    assert not ok and "claude auth login" in msg


def test_check_login_codex(monkeypatch, fake_run):
    monkeypatch.setattr(codex.shutil, "which", lambda exe: "/bin/codex")
    fake_run(stdout="Logged in using ChatGPT\n")
    assert providers.check(pc("codex"))[0]
    assert "not verified until first use or `roulette doctor --deep`" in providers.check(pc("codex"))[1]
    fake_run(stdout="Not logged in\n", returncode=1)
    assert not providers.check(pc("codex"))[0]


def test_check_login_gemini_models(monkeypatch, fake_run):
    monkeypatch.setattr(gemini.shutil, "which", lambda exe: "/bin/agy")
    fake_run(stdout="Fetching available models...\ngemini-4-argon-medium\tGemini 4 Argon (Medium)\n")
    ok, msg = providers.check(pc("gemini", model="gemini-4-argon"))
    assert ok, msg
    ok, msg = providers.check(pc("gemini", model="gemini-2.0-flash"))
    assert not ok and "gemini-2.0-flash is no longer offered" in msg and "[concept.gemini].model" in msg


def test_check_unknown_route_and_provider():
    assert not providers.check(pc("claude", route="carrier-pigeon"))[0]
    assert not providers.check(pc("mistral"))[0]


def test_deep_check_reports_retired_model_with_fix(monkeypatch):
    module = SimpleNamespace(deep_check=lambda pc, timeout: (_ for _ in ()).throw(RuntimeError("unsupported model")))
    monkeypatch.setitem(providers.MODULES, "test", module)
    ok, message = providers.deep_check(pc("test"))
    assert not ok
    assert "model_retired" in message
    assert "[concept.test].model" in message


# --- file -----------------------------------------------------------------


def test_file_provider_path_and_stdin(tmp_path, monkeypatch):
    p = tmp_path / "c.json"
    p.write_text("```json\n" + ANSWER + "\n```")
    c = file.load(p)
    assert (c.provider, c.label, c.model) == ("file", "", "")
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=lambda: ANSWER))
    assert file.load("-").genre == "g"


def test_file_provider_missing(tmp_path):
    with pytest.raises(Exception) as err:
        file.load(tmp_path / "nope.json")
    assert "cannot read concept file" in str(err.value)


@pytest.mark.live
@pytest.mark.skipif(os.environ.get("ROULETTE_LIVE") != "1", reason="needs ROULETTE_LIVE=1")
@pytest.mark.parametrize("name", ["claude", "gemini", "codex"])
def test_live_login_route(name):
    from roulette.concept.prompt import build_prompt
    from roulette.concept.schema import parse_concept
    from roulette.config import from_dict, load_defaults

    cfg = from_dict(load_defaults())
    text = providers.get(name).generate(build_prompt(today="2026-11-20", recent_genres=[], taste=""), cfg.provider[name])
    assert len(parse_concept(text).tracks) >= 8
