"""Tests for scripts/reminder.py, run as Claude Code runs it, in throwaway folders.

Run: python3 -m pytest tests  (or: uvx pytest tests)
Nothing here reads or writes the real ~/.baton or ~/.claude.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "reminder.py")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["BATON_HOME"] = tempfile.mkdtemp()  # never the real ~/.baton, also for direct calls
for _name in ("LC_ALL", "LC_MESSAGES", "LANG"):  # direct calls must not follow the locale of this machine
    os.environ.pop(_name, None)
spec = importlib.util.spec_from_file_location("reminder", SCRIPT)
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)

clock = [0]


def stamp():
    clock[0] += 1
    return f"2026-12-16T10:{clock[0] // 60 % 60:02d}:{clock[0] % 60:02d}.{clock[0] // 3600:03d}Z"


def answer(tokens, **more):
    e = {"type": "assistant", "isSidechain": False, "timestamp": stamp(), "entrypoint": "cli",
         "message": {"model": "m", "content": [],
                     "usage": {"input_tokens": 2 if tokens else 0,
                               "cache_read_input_tokens": tokens - 1002 if tokens else 0,
                               "cache_creation_input_tokens": 1000 if tokens else 0, "output_tokens": 77}}}
    e.update(more)
    return e


def user(text="go on"):
    return {"type": "user", "isSidechain": False, "timestamp": stamp(), "entrypoint": "cli",
            "message": {"role": "user", "content": text}}


def boundary():
    return [{"type": "system", "subtype": "compact_boundary", "timestamp": stamp(), "entrypoint": "cli",
             "compactMetadata": {"trigger": "auto", "preTokens": 367000}},
            {**user("summary"), "isCompactSummary": True}]


class World:
    """A fake home with baton home, handover folder and one transcript.

    compact_at 365000 gives the thresholds 299300, 339450 and rearm 248200.
    """

    def __init__(self, tmp, lang="en"):
        self.tmp = tmp
        self.home = os.path.join(tmp, "baton")
        self.folder = os.path.join(self.home, "handovers")
        os.makedirs(os.path.join(tmp, ".claude", "projects", "p"))
        self.transcript = os.path.join(tmp, ".claude", "projects", "p", "session.jsonl")  # where Claude Code keeps it
        os.makedirs(self.home)
        with open(os.path.join(self.home, "config.json"), "w") as f:
            json.dump({"compact_at": 365_000, "lang": lang}, f)
        self.write()

    def write(self, *entries, mode="w"):
        with open(self.transcript, mode, encoding="utf-8") as f:
            for e in entries:
                f.write((e if isinstance(e, str) else json.dumps(e, separators=(",", ":"))) + "\n")

    def add(self, *entries):
        self.write(*entries, mode="a")

    def raw(self, data, **env):
        e = {"HOME": self.tmp, "USERPROFILE": self.tmp, "PATH": os.environ.get("PATH", ""), "BATON_HOME": self.home,
             **{k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}, **env}   # Windows needs it
        return subprocess.run([sys.executable, "-I", SCRIPT], input=data, capture_output=True, env=e, timeout=30)

    def hook(self, event="UserPromptSubmit", env=None, **more):
        d = {"session_id": "s1", "transcript_path": self.transcript, "cwd": "/", "hook_event_name": event, **more}
        if event == "UserPromptSubmit":
            d.setdefault("prompt", "go on")
        r = self.raw(json.dumps(d).encode(), **(env or {}))
        assert (r.returncode, r.stderr) == (0, b"")
        if not r.stdout:
            return None
        out = json.loads(r.stdout)["hookSpecificOutput"]
        assert out["hookEventName"] == event
        return out["additionalContext"]

    def states(self):
        d = os.path.join(self.home, "state")
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def handover(self, age=0, name="2026-12-16-1000-topic.md"):
        os.makedirs(self.folder, exist_ok=True)
        p = os.path.join(self.folder, name)
        with open(p, "w") as f:
            f.write("# Handover\nStatus: open\n")
        os.utime(p, (time.time() - age,) * 2)
        return p


@pytest.fixture
def w(tmp_path):
    return World(str(tmp_path))


def write_call(path):
    return [{"tool_name": "Write", "tool_input": {"file_path": path, "content": "x"}}]


def bash(cmd):
    return [{"tool_name": "Bash", "tool_input": {"command": cmd}}]


def sh(path):
    """A path as a shell command on any system writes it: with forward slashes."""
    return path.replace(os.sep, "/")


# thresholds

def test_below_first_threshold_silent_without_state(w):
    w.write(user(), answer(299_000))
    assert w.hook() is None
    assert w.states() == []


def test_once_from_first_threshold(w):
    w.write(user(), answer(300_000))
    t = w.hook()
    assert "300,000 of about 365,000" in t and "`baton`" in t
    assert w.hook() is None
    w.add(answer(320_000))
    assert w.hook("PostToolBatch", tool_calls=[]) is None


def test_texts_short_and_without_dashes():
    for stage in (1, 2, "stale"):
        t = R.message(stage, 341_234, 365_000, grown=41_000)
        assert "341,000" in t
        assert len([s for s in t.replace("341,000", "").replace("365,000", "").split(". ") if s.strip()]) <= 3
        assert "–" not in t and "—" not in t


def test_german_texts(tmp_path):
    w = World(str(tmp_path), lang="de")
    w.write(user(), answer(300_000))
    t = w.hook()
    assert "300.000 von rund 365.000 Token" in t and "Übergabe" in t
    assert "veraltet" in R.TEXT["de"]["stale"] and set(R.TEXT["de"]) == set(R.TEXT["en"])


def test_long_round_without_new_message(w):
    w.write(user(), answer(290_000))
    assert w.hook() is None
    w.add(answer(305_000))
    assert "305,000" in w.hook("PostToolBatch", tool_calls=[])


def test_second_only_without_handover(w):
    w.write(user(), answer(301_000))
    assert w.hook() is not None
    w.add(answer(341_000))
    assert "no handover yet" in w.hook()
    w.add(answer(360_000))
    assert w.hook() is None


def test_jump_straight_to_second(w):
    w.write(user(), answer(350_000))
    assert "is close" in w.hook()
    assert w.hook() is None


def test_over_the_limit_text():
    t = R.message(2, 420_000, 365_000)
    assert "420,000 tokens, past the usual point" in t and "of about" not in t


def test_guessed_limit_says_so_and_stays_quiet_past_it(tmp_path):
    w = World(str(tmp_path))
    with open(os.path.join(w.home, "config.json"), "w") as f:
        json.dump({"lang": "en", "window": "big"}, f)   # wrong type: still the guess
    w.write(answer(137_000))
    t = w.hook()
    assert "137,000 of about 166,000 tokens (baton's guess" in t and "config.json" in t
    w.add(answer(170_000))   # no compaction at 166,000: the real window is bigger
    assert w.hook() is None


def test_default_limit_from_window(tmp_path):
    w = World(str(tmp_path))
    with open(os.path.join(w.home, "config.json"), "w") as f:
        json.dump({"window": 200_000}, f)
    w.write(answer(137_000))   # 166000 * 0.82 = 136120
    assert "137,000 of about 166,000" in w.hook()


# what counts as a handover

def test_no_second_after_own_handover(w):
    w.write(user(), answer(301_000))
    w.hook()
    assert w.hook("PostToolBatch", tool_calls=write_call(w.handover())) is None
    w.add(answer(341_000))
    assert w.hook() is None


def test_handover_mark_expires_after_growth(w):
    w.write(user(), answer(301_000))
    w.hook()
    w.hook("PostToolBatch", tool_calls=write_call(w.handover()))
    w.add(answer(339_000))
    assert w.hook() is None
    w.add(answer(342_000))   # 301000 + 40150 passed: the chat went on long after its handover
    t = w.hook()
    assert "outdated" in t and "41,000 tokens since" in t and "no handover yet" not in t
    w.add(answer(350_000))
    assert w.hook() is None   # once per expiry
    w.hook("PostToolBatch", tool_calls=write_call(w.handover()))   # updated: a fresh mark
    w.add(answer(380_000))
    assert w.hook() is None
    w.add(answer(391_000))
    assert "outdated" in w.hook()


def test_outdated_note_once_more_at_second_threshold(w):
    with open(os.path.join(w.home, "config.json"), "w") as f:
        json.dump({"compact_at": 100_000}, f)
    w.write(user(), answer(70_000))
    w.hook("PostToolBatch", tool_calls=write_call(w.handover()))
    w.add(answer(81_500))
    assert "outdated" in w.hook()
    w.add(answer(85_000))
    assert w.hook() is None
    w.add(answer(93_500))
    assert "outdated" in w.hook()
    w.add(answer(99_000))
    assert w.hook() is None


def test_second_outdated_note_needs_a_gap(w):
    with open(os.path.join(w.home, "config.json"), "w") as f:
        json.dump({"compact_at": 100_000}, f)
    w.write(user(), answer(81_900))
    w.hook("PostToolBatch", tool_calls=write_call(w.handover()))
    w.add(answer(92_950))
    assert "outdated" in w.hook()
    w.add(answer(93_050))
    assert w.hook() is None   # not twice in a row
    w.add(answer(98_000))
    assert "outdated" in w.hook()


def test_old_state_with_stale_true_counts_as_told(w):
    w.write(answer(340_000))
    os.makedirs(os.path.join(w.home, "state"))
    with open(os.path.join(w.home, "state", "s1.json"), "w") as f:
        json.dump({"stage": 1, "handover": 1, "at": 290_000, "stale_told": True}, f)
    w.add(answer(335_000))
    assert w.hook() is None


def test_odd_state_counters(w):
    w.write(answer(310_000))
    os.makedirs(os.path.join(w.home, "state"))
    with open(os.path.join(w.home, "state", "s1.json"), "w") as f:
        json.dump({"stage": "1", "handover": 0}, f)
    assert w.hook() is not None


def test_expiry_after_second_reminder_still_speaks(w):
    w.write(user(), answer(345_000))
    assert "no handover yet" in w.hook()
    w.hook("PostToolBatch", tool_calls=write_call(w.handover()))
    w.add(answer(390_000))
    assert "outdated" in w.hook()


def test_update_renews_the_mark(w):
    w.write(user(), answer(301_000))
    w.hook("PostToolBatch", tool_calls=write_call(w.handover()))
    w.add(answer(335_000))
    w.hook("PostToolBatch", tool_calls=[{"tool_name": "Edit", "tool_input": {"file_path": w.handover()}}])
    w.add(answer(372_000))   # past 301000 + 40150, but not past 335000 + 40150
    assert w.hook() is None
    w.add(answer(376_000))
    assert "outdated" in w.hook()


def test_check_command_marks_session(w):
    w.write(user(), answer(301_000))
    w.hook()
    os.makedirs(os.path.join(w.home, "state"), exist_ok=True)
    with open(os.path.join(w.home, "state", "s1.json"), "w") as f:
        json.dump({"stage": 1, "handover": int(time.time())}, f)   # as baton.py check writes it
    w.add(answer(341_000))
    assert w.hook() is None
    w.add(answer(382_000))
    assert w.hook() is not None


def test_reading_someone_elses_fresh_handover_does_not_count(w):
    w.write(user(), answer(301_000))
    w.hook()
    p = w.handover()   # fresh, from another chat
    for calls in (bash(f"cat {sh(p)}"), bash(f"cat {sh(p)} 2>/dev/null"), bash(f"head -3 {sh(p)} 2>&1"),
                  [{"tool_name": "Read", "tool_input": {"file_path": p}}], bash(f"ls -la {sh(w.folder)}")):
        assert w.hook("PostToolBatch", tool_calls=calls) is None
    w.add(answer(341_000))
    assert w.hook() is not None


@pytest.mark.parametrize("cmd", ["sed -i '' 's/a/b/' {p}", "cat > {p} <<'EOF'\nx\nEOF",
                                 "cd /x && cat <<'EOF' >> \"{p}\"\nx > y\nEOF", "echo x | tee -a {p} >/dev/null",
                                 "cp /tmp/draft.md {f}/", "mv draft.md {f}", "printf x 2>&1 >{p}",
                                 "cat > 2026-12-16-1000-topic.md", "cat > $HOME/baton/handovers/new.md",
                                 "for f in /tmp/*.md; do cp $f {f}/; done", "if true; then cp a.md {f}/; fi",
                                 "{{ cp a.md {f}/; }}", "(echo x > {p})", "cd {f} && cat > g.md <<'EOF'\nx\nEOF",
                                 "x=$((1<<2))\ncp a.md {f}/", "perl -pi -e 's/a/b/' {p}", "echo x >& {p}",
                                 "sudo -u me tee {p}", "env -i tee {p}", "perl -0pi -e 's/a/b/' {p}",
                                 "sed -I '' s/a/b/ {p}", "pushd {f} && cat > g.md", "timeout 5 tee {p}",
                                 "sudo --user me tee {p}", "echo pw | sudo -S tee {p}", "sudo -k tee {p}",
                                 "timeout --signal KILL 30 tee {p}",
                                 "cd {f} && case $x in a) echo hi;; esac && cat > g.md"])
def test_shell_writes_count(w, cmd):
    w.write(user(), answer(301_000))
    w.hook()
    p = w.handover()
    w.hook("PostToolBatch", tool_calls=bash(cmd.format(p=sh(p), f=sh(w.folder))), cwd=w.folder)
    w.add(answer(341_000))
    assert w.hook() is None


@pytest.mark.parametrize("cmd", ["cp {p} /tmp/", "cat {p} > /tmp/y", "grep '>' {p}", "grep -c \\> {p}",
                                 "python3 -I /x/scripts/baton.py list > /tmp/l",
                                 "python3 -I /x/scripts/baton.py check {p}",   # counts only through its state
                                 "cat > /tmp/x <<'EOF'\ncat > {p}\nEOF", "echo \"> {p}\"",
                                 "echo '# cat > {p}'", "mv {p} {f}/old/", "cat > {f}/.waiting/1.md",
                                 "ls {f} | tee /tmp/l", "cp -r {f} /tmp/backup",
                                 "perl -Mstrict -ne 'print if /Status/' {p}", "cd /tmp && cat > x.md",
                                 "rsync -a vps:/srv/handovers/ {f}/", "(cd {f} && ls); cat > /tmp/x/notes.md",
                                 "V=$(cd {f} && ls | wc -l); echo $V > /tmp/x/count.md", "perl -Ilib -ne 'print' {p}",
                                 "pushd {f} && ls && popd && echo done > notes.md", "cd {f} && cd - && cat > x.md"])
def test_shell_reads_and_copies_out_do_not_count(w, cmd):
    w.write(user(), answer(301_000))
    w.hook()
    w.hook("PostToolBatch", tool_calls=bash(cmd.format(p=sh(w.handover()), f=sh(w.folder))))
    w.add(answer(341_000))
    assert w.hook() is not None


def test_shell_tokens():
    assert R.shell_targets("a > x; b 2>/dev/null >> 'y z' && c | tee -a q r") == [
        ("x", False), ("/dev/null", False), ("y z", False), ("q", False), ("r", False)]
    assert R.shell_targets("sudo cp -t /d a b; FOO=1 mv a b c") == [("/d", True), ("c", True)]
    assert R.shell_targets("cat <<EOF > out\n> inside\nEOF\necho '>' x") == [("out", False)]
    for odd in ("", "'", '"\\', "a \\", "<<", "cat <<EOF", "> ", "|||", "#"):
        R.shell_targets(odd)


@pytest.mark.parametrize("prompt", ["/baton", "/baton write", "  /baton:baton  "])
def test_slash_baton_is_quiet_but_no_handover_yet(w, prompt):
    w.write(user(), answer(310_000))
    assert w.hook(prompt=prompt) is None   # the handover is about to be written
    w.add(answer(312_000))
    assert w.hook("PostToolBatch", tool_calls=write_call(w.handover())) is None
    w.add(answer(345_000))
    assert w.hook("PostToolBatch", tool_calls=[]) is None


def test_slash_baton_quiets_the_whole_turn(w):
    w.write(user(), answer(295_000))
    w.add(answer(305_000))
    assert w.hook(prompt="/baton") is None
    w.add(answer(306_000))
    assert w.hook("PostToolBatch", tool_calls=bash("python3 -I /x/scripts/baton.py new topic")) is None


def test_slash_baton_at_second_stage_then_nothing_written(w):
    w.write(user(), answer(342_000))
    assert w.hook(prompt="/baton") is None
    w.add(answer(345_000))
    assert w.hook("PostToolBatch", tool_calls=[]) is None   # same turn
    w.add(answer(356_000))
    assert "no handover yet" in w.hook()   # nothing was written: the reminder still comes


def test_slash_baton_with_an_outdated_handover_quiets_the_turn(w):
    w.write(user(), answer(301_000))
    w.hook("PostToolBatch", tool_calls=write_call(w.handover()))
    w.add(answer(345_000))
    assert w.hook(prompt="/baton") is None
    w.add(answer(347_000))
    assert w.hook("PostToolBatch", tool_calls=[]) is None


def test_slash_baton_then_nothing_written_reminds_later(w):
    w.write(user(), answer(310_000))
    assert w.hook(prompt="/baton") is None
    w.add(answer(345_000))
    assert "no handover yet" in w.hook("PostToolBatch", tool_calls=[])


@pytest.mark.parametrize("prompt", ["/baton list", "/baton search x", "/baton resume", "/baton-notes", "/batons"])
def test_other_baton_commands_do_not_count(w, prompt):
    w.write(user(), answer(310_000))
    assert w.hook(prompt=prompt) is not None


def test_write_outside_folder_or_marker_does_not_count(w):
    w.write(user(), answer(301_000))
    w.hook()
    w.hook("PostToolBatch", tool_calls=write_call(os.path.join(w.tmp, "notes.md")))
    w.hook("PostToolBatch", tool_calls=write_call(os.path.join(w.folder, ".waiting", "1.txt")))
    w.add(answer(341_000))
    assert w.hook() is not None


def test_umlaut_in_name(w):
    w.write(user(), answer(301_000))
    w.hook()
    w.hook("PostToolBatch", tool_calls=write_call(w.handover(name="2026-12-16-1000-prüfung.md")))
    w.add(answer(341_000))
    assert w.hook() is None


# filling phases

def test_after_compaction_silent_then_armed_again(w):
    w.write(user(), answer(345_000))
    assert w.hook() is not None
    w.add(*boundary())
    assert w.hook() is None
    assert w.states() == []
    w.add(answer(60_000))
    assert w.hook() is None
    w.add(answer(302_000))
    assert "302,000" in w.hook()


def test_handover_mark_ends_with_the_phase(w):
    w.write(user(), answer(301_000))
    w.hook()
    w.hook("PostToolBatch", tool_calls=write_call(w.handover()))
    w.add(*boundary(), answer(80_000))
    w.hook("PostToolBatch", tool_calls=[])
    w.add(answer(300_500))
    assert w.hook() is not None


def test_fork_copies_old_answers_behind_boundary(w):
    old = answer(330_000, forkedFrom={"sessionId": "x"})   # copied answer, older than the boundary
    w.write(*boundary(), old)
    assert w.hook() is None
    assert w.states() == []
    w.add(answer(310_000))
    assert w.hook() is not None


def test_resumed_session_with_new_id(w):
    w.write(user(), answer(310_000))
    assert w.hook() is not None
    w.add({"type": "mode", "mode": "normal"})
    assert w.hook() is None
    assert w.hook(session_id="fork") is not None


# odd input

def test_fresh_and_missing(w):
    for content in ([], [user("hi")]):
        w.write(*content)
        assert w.hook() is None
    os.remove(w.transcript)
    assert w.hook() is None


def test_synthetic_message_skipped(w):
    w.write(answer(310_000), answer(0, isApiErrorMessage=True))
    assert "310,000" in w.hook()


def test_helpers(w):
    w.write(answer(310_000), answer(40_000, isSidechain=True))
    assert w.hook("PostToolBatch", tool_calls=[], agent_id="a1") is None
    assert "310,000" in w.hook()
    assert w.states() == ["s1.json"]
    w.write(answer(40_000))
    assert w.hook("PostToolBatch", tool_calls=[], agent_id="a1") is None
    assert w.states() == ["s1.json"]   # a helper never clears the main chat's state


def test_broken_lines(w):
    w.write(answer(310_000), '{"type":"assistant","message":{"usage":', '"assistant"',
            '{"type":"assistant","message":null}', '{"type":"assistant","message":{"usage":{"input_tokens":"x"}}}',
            "\x00\x00", "")
    with open(w.transcript, "ab") as f:
        f.write(b'{"type":"assistant","mess\xff')
    assert "310,000" in w.hook()


def test_sdk_runs_silent(w):
    w.write(answer(345_000, entrypoint="sdk-cli"))
    assert w.hook() is None
    w.write(answer(345_000))
    assert w.hook(env={"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}) is None
    assert w.hook(env={"CLAUDE_CODE_ENTRYPOINT": "cli"}) is not None


def test_unusable_input(w):
    w.write(answer(345_000))
    for data in (b"", b"broken", b"[]", b"null", b"{}", b'{"session_id":1}', b"\xff\xfe",
                 json.dumps({"hook_event_name": "Stop", "session_id": "s1", "transcript_path": w.transcript}).encode()):
        r = w.raw(data)
        assert (r.returncode, r.stdout, r.stderr) == (0, b"", b""), data


def test_changed_hook_input_is_told_once(w):
    """Input a Claude Code update could send: no reminder, but one line for the user, once."""
    w.write(answer(345_000))
    for data, check in ((json.dumps({"hook_event_name": "PostToolBatch", "session_id": "s1", "tool_calls": 7,
                                     "transcript_path": w.tmp}).encode(), "hook.tool_calls"),
                        (json.dumps({"hook_event_name": "PostToolBatch", "session_id": "s1",
                                     "tool_calls": [1, None, {}], "transcript_path": 5}).encode(), "hook.prompt")):
        r = w.raw(data)
        assert r.returncode == 0 and r.stderr == b""
        out = json.loads(r.stdout)
        assert list(out) == ["systemMessage"] and check in out["systemMessage"], out
        assert out["systemMessage"].startswith("🤝 baton: Claude Code")
        assert w.raw(data).stdout == b""  # told once


def test_state_not_writable_stays_silent(w):
    w.write(answer(345_000))
    open(os.path.join(w.home, "state"), "w").close()   # a file where a folder should be
    assert w.hook() is None


@pytest.mark.parametrize("content", ["{", "[]", "5", "null"])
def test_broken_state(w, content):
    w.write(answer(310_000))
    os.makedirs(os.path.join(w.home, "state"))
    with open(os.path.join(w.home, "state", "s1.json"), "w") as f:
        f.write(content)
    assert w.hook() is not None
    assert w.hook() is None


def test_old_state_files_go(w):
    w.write(answer(310_000))
    d = os.path.join(w.home, "state")
    os.makedirs(os.path.join(d, "sub"))
    for name, days in (("old.json", 15), ("young.json", 13), ("note.md", 30)):
        open(os.path.join(d, name), "w").close()
        os.utime(os.path.join(d, name), (time.time() - days * 86400,) * 2)
    w.hook()
    assert w.states() == ["note.md", "s1.json", "sub", "young.json"]


def test_lines_backwards_like_forwards(w):
    for content in (b"", b"a", b"a\n", b"a\nbb\n\nccc", b"x" * (R.BLOCK * 3) + b"\nshort\n" + b"y" * R.BLOCK,
                    b"z" * (R.BLOCK - 1) + b"\n" + b"w" * R.BLOCK + b"\n"):
        with open(w.transcript, "wb") as f:
            f.write(content)
        with open(w.transcript, "rb") as f:
            back = list(R.lines_backwards(f))
        want = content.split(b"\n")[::-1] if content else []
        assert [x for x in back if x is not None and (content or x)] == want


def test_fast_on_big_transcript(w):
    """100 MB with a 24 MB line at the end (longest real line seen)."""
    block = (json.dumps(user("a" * 3000)) + "\n").encode() * 350
    with open(w.transcript, "wb") as f:
        while f.tell() < 100e6:
            f.write(block)
    w.add(answer(310_000), user("a" * 24_000_000))
    times = []
    for i in range(5):
        t = time.perf_counter()
        assert "310,000" in w.hook(session_id=f"s{i}")
        times.append(time.perf_counter() - t)
    assert sorted(times)[2] < 0.5


# early handovers, learning the real compaction point (Sammelliste BT1, BK1)

def test_early_handover_is_remembered(w):
    """A handover written below the rearm line counts later: an outdated note, never 'no handover yet'."""
    w.write(user(), answer(100_000))
    assert w.hook("PostToolBatch", tool_calls=write_call(w.handover())) is None
    w.add(answer(120_000))
    assert w.hook() is None and w.states() == ["s1.json"]
    w.add(answer(301_000))
    t = w.hook()
    assert "outdated" in t and "no handover yet" not in t


def test_compaction_still_drops_an_early_handover(w):
    w.write(user(), answer(100_000))
    w.hook("PostToolBatch", tool_calls=write_call(w.handover()))
    w.add(*boundary(), answer(40_000))   # compacted: the count fell below the handover's
    assert w.hook() is None and w.states() == []


def boundary_line(trigger="auto", pre=367_000, now=False):
    when = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()) if now else stamp()
    return {"type": "system", "subtype": "compact_boundary", "timestamp": when, "entrypoint": "cli",
            "compactMetadata": {"trigger": trigger, "preTokens": pre}}


def resume_compact(w, trigger="auto", pre=367_000, boundary_first=False, event="UserPromptSubmit"):
    """An automatic compaction as Claude Code 2.1.353 runs it: the SessionStart hook first, the
    boundary line 50 ms later (seen in a real transcript, 21.12.2026), then the next prompt."""
    line = boundary_line(trigger, pre, now=boundary_first)
    if boundary_first:
        w.add(line)
    script = os.path.join(ROOT, "scripts", "resume.py")
    data = json.dumps({"session_id": "s1", "source": "compact", "transcript_path": w.transcript,
                       "hook_event_name": "SessionStart"}).encode()
    e = {"HOME": w.tmp, "USERPROFILE": w.tmp, "PATH": os.environ.get("PATH", ""), "BATON_HOME": w.home,
         **{k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}}
    r = subprocess.run([sys.executable, "-I", script], input=data, capture_output=True, env=e, timeout=30)
    assert (r.returncode, r.stderr) == (0, b"")
    if not boundary_first:
        w.add(line)
    w.add(answer(40_000))
    d = {"session_id": "s1", "transcript_path": w.transcript, "cwd": "/", "hook_event_name": event,
         **({"prompt": "go on"} if event == "UserPromptSubmit" else {"tool_calls": []})}
    assert w.raw(json.dumps(d).encode()).returncode == 0   # the first call after the compaction learns


def guessing(w):
    with open(os.path.join(w.home, "config.json"), "w") as f:
        json.dump({"lang": "en"}, f)


def test_learns_the_point_of_automatic_compaction(w):
    guessing(w)
    w.write(user(), answer(150_000))
    resume_compact(w, pre=380_000)
    with open(os.path.join(w.home, "learned.json")) as f:
        assert json.load(f)["compact_at"] == 380_000
    w.write(user(), answer(312_000))   # 380000 * 0.82 = 311600
    t = w.hook()
    assert "312,000 of about 380,000 tokens." in t and "guess" not in t


@pytest.mark.parametrize("trigger, pre", [("manual", 380_000), ("auto", 500), ("auto", "380000")])
def test_learns_nothing_from_manual_or_odd_boundaries(w, trigger, pre):
    resume_compact(w, trigger=trigger, pre=pre)
    assert not os.path.exists(os.path.join(w.home, "learned.json"))


def test_learns_when_the_boundary_is_written_before_the_hook(w):
    resume_compact(w, pre=380_000, boundary_first=True)
    with open(os.path.join(w.home, "learned.json")) as f:
        assert json.load(f)["compact_at"] == 380_000
    assert w.states() == []   # nothing left for a later call


def test_the_note_to_learn_later_is_used_once(w):
    resume_compact(w, pre=380_000)
    assert not any(n.endswith(".learn") for n in w.states())
    w.add({"type": "system", "subtype": "compact_boundary", "timestamp": stamp(), "entrypoint": "cli",
           "compactMetadata": {"trigger": "auto", "preTokens": 250_000}}, answer(40_000))
    w.hook()   # a boundary without a SessionStart before it teaches nothing
    with open(os.path.join(w.home, "learned.json")) as f:
        assert json.load(f)["compact_at"] == 380_000


def learned(w):
    with open(os.path.join(w.home, "learned.json")) as f:
        return json.load(f)["compact_at"]


def test_learns_at_the_first_tool_batch_too(w):
    resume_compact(w, pre=380_000, event="PostToolBatch")
    assert learned(w) == 380_000


def test_a_second_compaction_is_learned_not_the_first_again(w):
    """The boundary of an earlier compaction is in the transcript when the hook runs: it must not count."""
    resume_compact(w, pre=167_000)
    resume_compact(w, pre=830_000)
    assert learned(w) == 830_000


def test_manual_compact_then_automatic(w):
    resume_compact(w, trigger="manual", pre=200_000)
    resume_compact(w, pre=370_000)
    assert learned(w) == 370_000


def test_an_old_boundary_before_the_hook_is_not_fresh(w):
    w.add(boundary_line(pre=167_000))   # an earlier compaction, long ago
    resume_compact(w, pre=370_000)
    assert learned(w) == 370_000


def test_set_window_beats_the_learned_point(w):
    resume_compact(w, pre=380_000)
    w.write(user(), answer(300_000))   # config says compact_at 365000: 299300 is the first line
    assert "300,000 of about 365,000 tokens." in w.hook()


def test_guess_is_worded_as_one_and_told_to_the_user_once(w):
    guessing(w)
    w.write(user(), answer(137_000))
    d = {"session_id": "s1", "transcript_path": w.transcript, "cwd": "/", "hook_event_name": "UserPromptSubmit",
         "prompt": "go on"}
    out = json.loads(w.raw(json.dumps(d).encode()).stdout)
    assert out["systemMessage"].startswith("🤝 baton: the size of your context window is not known yet")
    w.add(answer(155_000))   # 166000 * 0.93 = 154380
    out = json.loads(w.raw(json.dumps(d).encode()).stdout)
    assert "systemMessage" not in out   # once per machine
    t = out["hookSpecificOutput"]["additionalContext"]
    assert "If the window has 200,000 tokens, automatic compaction is close" in t


def test_every_python_call_writes_no_bytecode():
    """README, On your machine: baton writes only in ~/.baton. Python started without -B would
    write scripts/__pycache__ into the plugin folder, so every call in the hooks and the skill
    passes -I -B."""
    import re
    files = [os.path.join(ROOT, "hooks", "hooks.json")]
    for folder, _, names in os.walk(os.path.join(ROOT, "skills")):
        files += [os.path.join(folder, n) for n in names if n.endswith(".md")]
    calls = []
    for path in files:
        with open(path, encoding="utf-8") as fh:
            calls += [(path, m.group(0)) for m in re.finditer(r"\bpython3? [^\"<$`]*", fh.read())]
    assert calls
    assert [c for c in calls if not c[1].startswith(("python3 -I -B", "python -I -B"))] == []
