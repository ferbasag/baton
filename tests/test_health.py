"""Tests for scripts/health.py: the self-check against changes in Claude Code.

Run: python3 -m pytest tests  (or: uvx pytest tests)
Every hook runs as Claude Code runs it, in a throwaway home; nothing here reads or writes the
real ~/.baton or ~/.claude. The transcript lines are made up but have the real shape.
"""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESUME = os.path.join(ROOT, "scripts", "resume.py")
REMINDER = os.path.join(ROOT, "scripts", "reminder.py")
BATON = os.path.join(ROOT, "scripts", "baton.py")
HEALTH = os.path.join(ROOT, "scripts", "health.py")


def answer(tokens=1000, usage=True, version="2.1.353"):
    message = {"model": "m", "content": []}
    if usage:
        message["usage"] = {"input_tokens": 2, "cache_read_input_tokens": tokens, "cache_creation_input_tokens": 10}
    return {"type": "assistant", "isSidechain": False, "timestamp": "2026-12-21T10:00:00Z", "entrypoint": "cli",
            "version": version, "message": message}


class World:
    def __init__(self, tmp):
        self.tmp = tmp
        self.home = os.path.join(tmp, "baton")
        os.makedirs(self.home)
        self.projects = os.path.join(tmp, ".claude", "projects", "p1")
        os.makedirs(self.projects)
        self.transcript = os.path.join(self.projects, "s1.jsonl")
        self.write([answer()])
        self.env = {"HOME": tmp, "USERPROFILE": tmp, "PATH": os.environ.get("PATH", ""), "BATON_HOME": self.home,
                    "CLAUDE_PID": "4242", "CLAUDE_CODE_ENTRYPOINT": "cli", "AI_AGENT": "claude-code_2-1-353_agent",
                    "SYSTEMROOT": os.environ.get("SYSTEMROOT")}

    def write(self, entries, path=None):
        with open(path or self.transcript, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(e) + "\n" for e in entries))

    def run(self, script, data=None, *args, **env):
        e = {k: v for k, v in {**self.env, **env}.items() if v is not None}
        r = subprocess.run([sys.executable, "-I", script, *args], input=json.dumps(data) if data is not None else "",
                           capture_output=True, text=True, encoding="utf-8", env=e, timeout=30)
        assert r.stderr == "", r.stderr
        return r

    def hook(self, script, data, **env):
        r = self.run(script, data, **env)
        assert r.returncode == 0
        return json.loads(r.stdout) if r.stdout else None

    def start(self, source="startup", **env):
        data = {"hook_event_name": "SessionStart", "session_id": "s1", "transcript_path": self.transcript}
        if source is not None:
            data["source"] = source
        return self.hook(RESUME, data, **env)

    def prompt(self, event="UserPromptSubmit", **more):
        data = {"hook_event_name": event, "session_id": "s1", "transcript_path": self.transcript, "prompt": "go on"}
        data.update(more)
        return self.hook(REMINDER, data)

    def state(self):
        with open(os.path.join(self.home, "health.json"), encoding="utf-8") as f:
            return json.load(f)


@pytest.fixture
def w(tmp_path):
    return World(str(tmp_path))


def told(out, check):
    return out is not None and check in out.get("systemMessage", "") and "`/baton doctor`" in out["systemMessage"]


def test_all_well_stays_silent(w):
    assert w.start() is None
    assert w.prompt() is None
    assert w.prompt("PostToolBatch", tool_calls=[{"tool_name": "Read", "tool_input": {"file_path": "x"}}]) is None
    state = w.state()
    assert state["broken"] == {} and state["newest"] == "2.1.353" and state["due"] is True  # one answer: wait
    assert set(state["seen"]) == {"SessionStart", "UserPromptSubmit", "PostToolBatch"}
    w.write([answer() for _ in range(3)])
    assert w.start() is None and w.state()["due"] is False


def test_missing_source_is_told_once_and_heals(w):
    out = w.start(source=None)
    assert told(out, "hook.session_start")
    assert out["systemMessage"].startswith("🤝 baton: Claude Code 2.1.353 changed something")
    assert w.start(source=None) is None  # once
    assert w.start() is None
    assert w.state()["broken"] == {}


def test_missing_claude_pid_counts_only_in_the_terminal(w):
    assert w.start(CLAUDE_PID=None, CLAUDE_CODE_ENTRYPOINT="claude-desktop") is None
    assert told(w.start(CLAUDE_PID=None), "env.claude_pid")


def test_answers_without_usage(w):
    w.write([answer(usage=False) for _ in range(3)])
    assert told(w.prompt(), "transcript.usage")
    w.write([answer()])
    assert w.prompt() is None and "transcript.usage" not in w.state()["broken"]


def test_a_fresh_chat_gives_no_verdict(w):
    w.write([])
    assert w.prompt() is None and w.state()["broken"] == {}


def test_changed_tool_calls(w):
    assert told(w.prompt("PostToolBatch", tool_calls=[{"name": "Read", "input": {}}]), "hook.tool_calls")
    assert w.prompt("PostToolBatch", tool_calls=[]) is None  # no verdict either way


def test_compaction_without_boundary(w):
    """Claude Code writes the boundary after the SessionStart hook, so the verdict waits for the next call."""
    w.write([answer(), {"type": "user", "isCompactSummary": True, "message": {"content": "summary"}}])
    assert w.start(source="compact") is None and w.state()["broken"] == {}
    assert told(w.prompt(), "transcript.compact")
    assert w.start(source="compact") is None
    w.write([answer(), {"type": "user", "isCompactSummary": True, "message": {"content": "summary"}},
             {"type": "system", "subtype": "compact_boundary", "timestamp": "2026-12-21T10:01:00Z",
              "compactMetadata": {"trigger": "auto", "preTokens": 300000}}])   # appended after the hook
    assert w.prompt() is None and w.state()["broken"] == {}


def test_compaction_boundary_written_after_the_hook(w):
    w.write([answer()])
    assert w.start(source="compact") is None
    w.write([answer(), {"type": "system", "subtype": "compact_boundary", "timestamp": "2026-12-21T10:01:00Z",
                        "compactMetadata": {"trigger": "auto", "preTokens": 300000}}, answer()])
    assert w.prompt() is None and w.state()["broken"] == {}
    assert w.state()["ok"]["transcript.compact"] == "2.1.353"
    with open(os.path.join(w.home, "learned.json"), encoding="utf-8") as f:
        assert json.load(f)["compact_at"] == 300000


def test_update_runs_the_active_checks_once(w):
    w.start()
    w.write([answer(usage=False, version="2.2.0") for _ in range(3)])
    out = w.start(AI_AGENT="claude-code_2-2-0_agent")
    assert told(out, "transcript.usage") and "Claude Code 2.2.0" in out["systemMessage"]
    assert w.state()["due"] is False and w.state()["broken"]["transcript.usage"]["since"] == "2.2.0"


def test_tool_runs_without_any_answer_in_the_transcript(w):
    w.write([{"type": "assistant-message", "version": "2.1.353", "message": {}} for _ in range(3)])
    calls = [{"tool_name": "Read", "tool_input": {}}]
    outs = [w.prompt("PostToolBatch", tool_calls=calls) for _ in range(5)]
    assert not any(outs[:4]) and told(outs[4], "transcript.answers")
    w.write([answer()])
    w.prompt("PostToolBatch", tool_calls=calls)
    assert "transcript.answers" not in w.state()["broken"]


def test_old_answers_with_usage_do_not_hide_new_ones_without(w):
    w.write([answer() for _ in range(5)] + [answer(usage=False) for _ in range(3)])
    assert told(w.prompt(), "transcript.usage")


def test_an_old_window_does_not_heal_what_a_new_version_broke(w):
    w.prompt("PostToolBatch", tool_calls=[{"tool_name": "Read", "tool_input": {}}])
    w.env["AI_AGENT"] = "claude-code_2-2-0_agent"
    assert told(w.prompt("PostToolBatch", tool_calls=[{"name": "Read"}]), "hook.tool_calls")
    for _ in range(5):  # an old window and the new one take turns: one line, no flapping
        w.env["AI_AGENT"] = "claude-code_2-1-353_agent"
        assert w.prompt("PostToolBatch", tool_calls=[{"tool_name": "Read", "tool_input": {}}]) is None
        w.env["AI_AGENT"] = "claude-code_2-2-0_agent"
        assert w.prompt("PostToolBatch", tool_calls=[{"name": "Read"}]) is None
    assert w.state()["broken"]["hook.tool_calls"]["since"] == "2.2.0" and w.state()["newest"] == "2.2.0"
    assert w.prompt("PostToolBatch", tool_calls=[{"tool_name": "Read", "tool_input": {}}]) is None
    assert w.state()["broken"] == {}  # the new version itself heals it


def test_several_windows_at_once_tell_it_once(w):
    data = json.dumps({"hook_event_name": "SessionStart", "session_id": "s1", "transcript_path": w.transcript})
    env = {k: v for k, v in w.env.items() if v is not None}
    procs = [subprocess.Popen([sys.executable, "-I", RESUME], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=env) for _ in range(8)]
    outs = [p.communicate(data.encode(), timeout=30) for p in procs]
    assert all(err == b"" for _, err in outs)
    assert sum(b"hook.session_start" in out for out, _ in outs) == 1


def test_the_active_checks_wait_for_answers_of_the_new_version(w):
    w.write([answer() for _ in range(3)])
    w.start()
    assert w.state()["due"] is False
    w.env["AI_AGENT"] = "claude-code_2-2-0_agent"
    assert w.start() is None and w.state()["due"] is True  # only answers of 2.1.353 so far
    w.write([answer() for _ in range(3)] + [answer(usage=False, version="2.2.0") for _ in range(3)])
    assert told(w.start(), "transcript.usage") and w.state()["due"] is False


def test_version_from_the_transcript_without_ai_agent(w):
    w.write([answer(version="2.3.1")])
    assert told(w.start(source=None, AI_AGENT=None), "hook.session_start")
    assert w.state()["newest"] == "2.3.1"


def test_sdk_runs_record_but_never_speak(w):
    assert w.start(source=None, CLAUDE_CODE_ENTRYPOINT="sdk-cli") is None
    assert "hook.session_start" in w.state()["broken"]


def test_broken_state_file_is_replaced(w):
    with open(os.path.join(w.home, "health.json"), "w") as f:
        f.write("[1, 2")
    assert w.start() is None and w.state()["broken"] == {}


def test_doctor(w):
    r = w.run(BATON, None, "doctor", CLAUDECODE="1")
    assert r.returncode == 0, r.stdout
    assert "Claude Code 2.1.353, baton tested with" in r.stdout
    for check in ("hook.session_start", "hook.prompt", "hook.tool_calls", "env.claude_pid", "transcript.answers",
                  "transcript.usage", "transcript.compact", "accounts"):
        assert check in r.stdout
    w.write([answer(usage=False) for _ in range(3)])
    r = w.run(BATON, None, "doctor", CLAUDECODE="1", CLAUDE_PID=None, CLAUDE_CODE_ENTRYPOINT="claude-desktop")
    assert any(line.startswith("not checked here") and "env.claude_pid" in line for line in r.stdout.splitlines())
    r = w.run(BATON, None, "doctor", CLAUDECODE="1", CLAUDE_PID=None)
    assert r.returncode == 1
    assert any(line.startswith("BROKEN since 2.1.353") and "transcript.usage" in line for line in r.stdout.splitlines())
    assert any(line.startswith("BROKEN") and "env.claude_pid" in line for line in r.stdout.splitlines())


def test_doctor_survives_a_hand_edited_state(w):
    with open(os.path.join(w.home, "health.json"), "w") as f:
        json.dump({"newest": 5, "broken": {"x": "y"}, "ok": [], "seen": {"SessionStart": {"abc": "n"}}}, f)
    assert w.run(BATON, None, "doctor").returncode in (0, 1)


def test_badge_shows_the_plugin_version():
    with open(os.path.join(ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
        version = json.load(f)["version"]
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        assert f"badge/version-{version}-" in f.read()


def test_tested_version_matches_the_readme():
    with open(HEALTH, encoding="utf-8") as f:
        tested = next(line.split('"')[1] for line in f if line.startswith("TESTED = "))
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        assert f"Claude Code {tested}" in f.read()
