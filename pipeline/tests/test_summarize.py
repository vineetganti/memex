"""The claude -p backend (summarize/backend.py): the locked-down command, the environment, errors raised, the token
checks, and no email ever in a message."""
import json
import subprocess

import pytest

from memex.summarize.backend import (
    ClaudeCliBackend,
    ClaudeUnavailable,
    LLMError,
    child_env,
)


class FakeRunner:
    """Stands in for subprocess.run; records the call and replays a canned response."""

    def __init__(self, stdout="", returncode=0, stderr=""):
        self.cp = subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        return self.cp


def backend(runner):
    return ClaudeCliBackend(claude_bin="claude", runner=runner, log_usage=False)


def ok_response(data):
    return json.dumps({"type": "result", "is_error": False, "structured_output": data, "total_cost_usd": 0.01, "usage": {"input_tokens": 5, "output_tokens": 7}})


def run(runner):
    return backend(runner).run(system="sys", prompt="the document", schema={"type": "object"}, model="sonnet", effort="low")


def test_command_is_locked_down():
    runner = FakeRunner(ok_response({"a": 1}))
    result = run(runner)
    cmd, kwargs = runner.calls[0]
    assert result.data == {"a": 1} and result.cost_usd == 0.01
    assert cmd[cmd.index("--tools") + 1] == ""  # all tools disabled
    for flag in ("--no-session-persistence", "--disable-slash-commands", "--strict-mcp-config"):
        assert flag in cmd
    assert cmd[cmd.index("--setting-sources") + 1] == ""
    assert json.loads(cmd[cmd.index("--json-schema") + 1]) == {"type": "object"}
    assert kwargs["input"] == "the document"  # untrusted text goes via stdin, never into the command line
    assert "the document" not in cmd


def test_env_drops_api_key_but_keeps_subscription_token():
    env = child_env({"ANTHROPIC_API_KEY": "k", "CLAUDE_CODE_OAUTH_TOKEN": "t", "CLAUDE_CODE_SESSION_ID": "s", "CLAUDECODE": "1", "PATH": "p"})
    assert env == {"CLAUDE_CODE_OAUTH_TOKEN": "t", "PATH": "p"}
    assert "ANTHROPIC_API_KEY" in child_env({"ANTHROPIC_API_KEY": "k"}, allow_api_key=True)


def test_errors_are_raised_not_swallowed():
    with pytest.raises(LLMError, match="exited 1"):
        run(FakeRunner(returncode=1, stderr="boom"))
    with pytest.raises(LLMError, match="no structured_output"):
        run(FakeRunner(json.dumps({"is_error": False, "result": "plain text"})))
    with pytest.raises(LLMError, match="reported an error"):
        run(FakeRunner(json.dumps({"is_error": True, "result": "rate limited"})))
    with pytest.raises(LLMError, match="did not return JSON"):
        run(FakeRunner("not json"))


def test_check_auth_accepts_the_subscription_login_and_the_setup_token_and_never_returns_the_email():
    good = FakeRunner(json.dumps({"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "pro", "email": "a@b.co"}))
    assert backend(good).check_auth() == {"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "pro"}
    token = FakeRunner(json.dumps({"loggedIn": True, "authMethod": "oauth_token"}))  # what CI reports with CLAUDE_CODE_OAUTH_TOKEN
    assert backend(token).check_auth()["authMethod"] == "oauth_token"
    with pytest.raises(LLMError, match="subscription"):
        backend(FakeRunner(json.dumps({"loggedIn": True, "authMethod": "api_key"}))).check_auth()
    with pytest.raises(LLMError, match="Not logged in"):
        backend(FakeRunner(json.dumps({"loggedIn": False}))).check_auth()
    with pytest.raises(LLMError) as err:  # unreadable output is quoted in the error, with any email masked
        backend(FakeRunner("Logged in as someone@example.com")).check_auth()
    assert "someone@example.com" not in str(err.value) and "<email>" in str(err.value)


def test_error_messages_never_carry_an_email_since_the_daily_logs_are_public():
    for runner in (FakeRunner(returncode=1, stderr="token for someone@example.com expired"),
                   FakeRunner(json.dumps({"is_error": True, "result": "account someone@example.com is over its limit"}))):
        with pytest.raises(LLMError) as err:
            run(runner)
        assert "@" not in str(err.value) and "<email>" in str(err.value)


def test_an_api_error_reports_claudes_reason_and_a_refusal_every_call_shares_stops_the_run():
    # what `claude -p` prints, exit 1, for a bad CLAUDE_CODE_OAUTH_TOKEN (trimmed): the reason is at the end
    bad_token = json.dumps({"duration_api_ms": 0, "usage": {"input_tokens": 0}, "is_error": True, "api_error_status": 401,
                            "api_error_type": "authentication_error", "type": "result",
                            "result": "Failed to authenticate. API Error: 401 OAuth access token is invalid."})
    with pytest.raises(ClaudeUnavailable) as err:
        run(FakeRunner(bad_token, returncode=1))
    assert err.value.status == 401 and "OAuth access token is invalid" in str(err.value) and "duration_api_ms" not in str(err.value)
    limit = json.dumps({"is_error": True, "api_error_status": 429, "result": "usage limit reached"})
    with pytest.raises(ClaudeUnavailable) as err:
        run(FakeRunner(limit, returncode=1))
    assert err.value.status == 429
    with pytest.raises(LLMError) as err:  # a server error may pass: the next call is tried
        run(FakeRunner(json.dumps({"is_error": True, "api_error_status": 529, "result": "overloaded"}), returncode=1))
    assert not isinstance(err.value, ClaudeUnavailable) and "overloaded" in str(err.value)


def test_a_token_pasted_with_a_line_break_is_joined_back_into_one_line():
    env = child_env({"CLAUDE_CODE_OAUTH_TOKEN": " sk-ant-oat01-abc\ndef \n", "PATH": "p"})
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == "sk-ant-oat01-abcdef"
