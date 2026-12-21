"""Tests for scripts/resume.py (SessionStart hook) and scripts/baton.py (command line).

Run: python3 -m pytest tests. Everything happens in throwaway folders.
"""
import json
import os
import re
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESUME = os.path.join(ROOT, "scripts", "resume.py")
BATON = os.path.join(ROOT, "scripts", "baton.py")

TEXT = """# Handover: topic
Status: {status}
As of: 2026-12-20 23:15, claude

## Next step
1. Do it.
"""


class World:
    def __init__(self, tmp, lang="en"):
        self.tmp = tmp
        self.home = os.path.join(tmp, "baton")
        self.folder = os.path.join(self.home, "handovers")
        os.makedirs(self.folder)
        os.makedirs(os.path.join(tmp, ".claude", "projects", "p1"))
        with open(os.path.join(self.home, "config.json"), "w") as f:
            json.dump({"lang": lang}, f)
        self.env = {"HOME": tmp, "USERPROFILE": tmp, "PATH": os.environ.get("PATH", ""), "BATON_HOME": self.home,
                    "CLAUDE_PID": "4242", "CLAUDE_CODE_SESSION_ID": "sess-1",
                    "SYSTEMROOT": os.environ.get("SYSTEMROOT")}   # Windows needs it to start Python

    def handover(self, status="open", name="2026-12-20-2315-topic.md", text=None):
        p = os.path.join(self.folder, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text if text is not None else TEXT.format(status=status))
        return p

    def run(self, script, *args, stdin="", cwd=None, **env):
        e = {**self.env, **env}
        e = {k: v for k, v in e.items() if v is not None}
        return subprocess.run([sys.executable, "-I", script, *args], input=stdin, capture_output=True,
                              text=True, encoding="utf-8", env=e, timeout=30, cwd=cwd)

    def baton(self, *args, **env):
        return self.run(BATON, *args, **env)

    def resume(self, source="clear", **env):
        r = self.run(RESUME, stdin=json.dumps({"session_id": "new", "source": source,
                                               "hook_event_name": "SessionStart"}), **env)
        assert (r.returncode, r.stderr) == (0, "")
        return json.loads(r.stdout) if r.stdout else None

    def marker(self, pid="4242"):
        return os.path.join(self.home, "waiting", f"{pid}.txt")


@pytest.fixture
def w(tmp_path):
    return World(str(tmp_path))


# mark and resume

def test_mark_then_clear_resumes_once(w):
    p = w.handover()
    r = w.baton("mark", p)
    assert r.returncode == 0 and "marked" in r.stdout
    out = w.resume()
    hook = out["hookSpecificOutput"]
    assert "initialUserMessage" not in hook   # Claude Code waits after /clear: the user's message starts it
    assert "Read ~/baton/handovers/2026-12-20-2315-topic.md and continue there." in hook["additionalContext"]
    assert out["systemMessage"].startswith('🤝 baton: handover ready. Send any message, a dot is enough, and this chat picks it up.')
    assert out["systemMessage"].endswith("(~/baton/handovers/2026-12-20-2315-topic.md)")
    assert w.resume() is None   # used once


def test_german_sentence(tmp_path):
    w = World(str(tmp_path), lang="de")
    w.baton("mark", w.handover())
    out = w.resume()
    assert "Lies ~/baton/handovers/" in out["hookSpecificOutput"]["additionalContext"]
    assert out["systemMessage"].startswith("🤝 baton: Übergabe bereit. Schick irgendeine Nachricht, ein Punkt reicht")
    assert "Abschnitt Resume" in out["hookSpecificOutput"]["additionalContext"]


def test_no_mark_without_pid(w):
    p = w.handover()
    for pid in (None, "", "abc"):
        r = w.baton("mark", p, CLAUDE_PID=pid)
        assert r.returncode == 1 and "NOT MARKED" in r.stdout
    assert not os.path.isdir(os.path.join(w.home, "waiting")) or os.listdir(os.path.join(w.home, "waiting")) == []


def test_no_mark_unless_open(w):
    for status in ("taken, 20.12.2026", "done", "aufgenommen"):
        r = w.baton("mark", w.handover(status=status))
        assert r.returncode == 1


def test_unmark(w):
    w.baton("mark", w.handover())
    assert "unmarked" in w.baton("unmark").stdout
    assert w.resume() is None
    assert "nothing" in w.baton("unmark").stdout


def test_only_this_window_and_only_after_clear(w):
    w.baton("mark", w.handover())
    assert w.resume(CLAUDE_PID="999") is None
    assert w.resume(source="compact") is None
    assert os.path.isfile(w.marker())   # still waiting for /clear in its own window
    assert w.resume() is not None


@pytest.mark.parametrize("source", ["startup", "resume"])
def test_start_or_resume_drops_own_mark(w, source):
    """Same process id in a fresh process (containers reuse them) or another chat chosen: no yes was given."""
    w.baton("mark", w.handover())
    assert w.resume(source=source) is None
    assert not os.path.exists(w.marker())
    assert w.resume() is None


def test_taken_meanwhile_says_so(w):
    p = w.handover()
    w.baton("mark", p)
    w.baton("take", p)
    out = w.resume()
    assert out == {"systemMessage": "🤝 baton: the handover marked in this window is gone or no longer open, "
                   "perhaps another chat took it. This chat starts empty. (~/baton/handovers/2026-12-20-2315-topic.md)"}
    assert not os.path.exists(w.marker())
    assert w.resume() is None   # said once


def test_deleted_meanwhile_says_so(w):
    p = w.handover()
    w.baton("mark", p)
    os.remove(p)
    out = w.resume()
    assert set(out) == {"systemMessage"} and "gone or no longer open" in out["systemMessage"]


def test_status_word_in_body_does_not_count(w):
    text = "# Handover\nStatus: aufgenommen, 20.12.2026, K1\n\nEarlier it said Status: offen here.\n"
    p = w.handover(text=text)
    os.makedirs(os.path.join(w.home, "waiting"))
    with open(w.marker(), "w") as f:
        f.write(p)
    assert "hookSpecificOutput" not in w.resume()


def test_expired_mark_says_so(w):
    w.baton("mark", w.handover())
    old = time.time() - 7 * 3600
    os.utime(w.marker(), (old, old))
    out = w.resume()
    assert "hookSpecificOutput" not in out
    assert "older than 6 hours" in out["systemMessage"] and "Read ~/baton/handovers/" in out["systemMessage"]


def test_marks_of_other_windows_are_swept_after_a_week(w):
    p = w.handover()
    os.makedirs(os.path.join(w.home, "waiting"))
    for pid, hours in (("111", 8 * 24), ("222", 7), ("333", 1)):
        with open(w.marker(pid), "w") as f:
            f.write(p)
        os.utime(w.marker(pid), (time.time() - hours * 3600,) * 2)
    w.resume(source="startup")
    assert sorted(os.listdir(os.path.join(w.home, "waiting"))) == ["222.txt", "333.txt"]
    out = w.resume(CLAUDE_PID="222")   # that window is still open: it learns that its mark expired
    assert "older than 6 hours" in out["systemMessage"]


def test_resume_odd_input(w):
    for data in ("", "x", "[]", "null", '{"source": 5}'):
        r = w.run(RESUME, stdin=data)
        assert (r.returncode, r.stdout, r.stderr) == (0, "", "")
    os.makedirs(os.path.join(w.home, "waiting"))
    with open(w.marker(), "w") as f:
        f.write("~/does/not/exist.md")
    assert set(w.resume()) == {"systemMessage"}


def test_helper_never_resumes(w):
    w.baton("mark", w.handover())
    r = w.run(RESUME, stdin=json.dumps({"source": "clear", "agent_id": "a1"}))
    assert r.stdout == ""
    assert os.path.isfile(w.marker())


# take and close

def test_take_sets_status_line_only(w):
    p = w.handover()
    r = w.baton("take", p)
    assert r.returncode == 0 and r.stdout.startswith("Status: taken, ")
    text = open(p, encoding="utf-8").read()
    assert text.splitlines()[1].startswith("Status: taken, ") and text.splitlines()[1].endswith(", claude")
    assert text.count("Status:") == 1 and "## Next step" in text
    r = w.baton("take", p)
    assert r.returncode == 1 and "another chat may still" in r.stdout
    assert w.baton("take", p, "--force").returncode == 0


def test_take_german(tmp_path):
    w = World(str(tmp_path), lang="de")
    p = w.handover(status="offen")
    assert w.baton("take", p).stdout.startswith("Status: aufgenommen, ")


def test_close(w):
    p = w.handover()
    assert w.baton("close", p, "superseded").stdout.strip() == "Status: superseded"
    assert w.baton("close", p, "nope").returncode == 1


A = "1535477e-1102-45a2-8040-88077d605c86"
B = "9f00aa11-0000-4000-8000-000000000000"


def test_take_names_the_chat_and_close_respects_another(w):
    p = w.handover()
    assert w.baton("take", p, CLAUDE_CODE_SESSION_ID=A).stdout.strip().endswith(", claude, chat 1535477e")
    r = w.baton("close", p, "done", CLAUDE_CODE_SESSION_ID=B)
    assert r.returncode == 1 and "NOT CLOSED" in r.stdout and "taken by another chat" in r.stdout
    assert "chat 1535477e" in open(p, encoding="utf-8").read()
    assert w.baton("close", p, "superseded", CLAUDE_CODE_SESSION_ID=A).stdout.strip() == "Status: superseded"
    q = w.handover(name="2026-12-20-2316-other.md")
    w.baton("take", q, CLAUDE_CODE_SESSION_ID=A)
    assert w.baton("close", q, "done", "--force", CLAUDE_CODE_SESSION_ID=B).returncode == 0
    old = w.handover(status="taken, 20.12.2026, 10:00, claude", name="2026-12-20-2317-old.md")
    assert w.baton("close", old, "done", CLAUDE_CODE_SESSION_ID=B).returncode == 0   # no chat id: nobody's


def test_take_and_close_name_missing_and_closed_files(w):
    gone = os.path.join(w.folder, "2026-12-20-0000-gone.md")
    for args in (("take", gone), ("close", gone, "done")):
        r = w.baton(*args)
        assert r.returncode == 1 and r.stdout.startswith("MISSING: ") and "--force" not in r.stdout
    done = w.handover(status="superseded")
    r = w.baton("take", done)
    assert r.returncode == 1 and "closed" in r.stdout and "baton.py list" in r.stdout and "--force" not in r.stdout


def test_take_keeps_every_other_byte(w):
    p = os.path.join(w.folder, "2026-12-20-2318-bytes.md")
    raw = "\ufeff# Handover: x\r\nStatus: open\r\nAs of: y\r\n".encode("utf-8") + b"caf\xe9 latin-1\r\n"
    with open(p, "wb") as f:
        f.write(raw)
    assert w.baton("take", p).returncode == 0
    data = open(p, "rb").read()
    head, _, tail = data.partition(b"Status: ")
    assert head == "\ufeff# Handover: x\r\n".encode("utf-8")
    assert tail.split(b"\r\n", 1)[1] == "As of: y\r\n".encode("utf-8") + b"caf\xe9 latin-1\r\n"
    assert not [n for n in os.listdir(w.folder) if n.endswith((".tmp", ".lock"))]


def test_two_takes_at_once_give_one_ok(w):
    import concurrent.futures
    for i in range(5):
        p = w.handover(name=f"2026-12-20-23{i:02d}-race.md")
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            runs = list(pool.map(lambda s: w.baton("take", p, CLAUDE_CODE_SESSION_ID=s), (A, B, A, B)))
        assert sum(r.returncode == 0 for r in runs) == 1, [r.stdout for r in runs]
        assert all("Traceback" not in r.stdout + r.stderr for r in runs)
        assert open(p, encoding="utf-8").read().count("Status:") == 1


def test_a_lock_left_by_a_crash_expires(w):
    p = w.handover()
    lock = p + ".lock"
    open(lock, "w").close()
    r = w.baton("take", p)
    assert r.returncode == 1 and "right now" in r.stdout
    os.utime(lock, (time.time() - 60,) * 2)
    assert w.baton("take", p).returncode == 0 and not os.path.exists(lock)


@pytest.mark.parametrize("topic,want", [
    ("Kİm geldi", "kim-geldi"),                      # lowered Turkish İ keeps the word whole
    ("U\u0308bergabe Größe", "übergabe-größe"),       # decomposed input comes out composed
    ("a" * 59 + " b", "a" * 59),                     # no dash left at the end after the cut
    ("ü" * 100, "ü" * 60),
    ("語" * 60, "語" * 50),                           # at most 150 bytes
    ("!!!", "handover"),
])
def test_new_file_names(w, topic, want):
    out = w.baton("new", topic).stdout.strip()
    name = os.path.basename(out)
    assert name[16:-3] == want and len(name.encode("utf-8")) < 255


def test_new_gives_a_free_name_and_creates_the_folder(w):
    import shutil
    shutil.rmtree(w.folder)
    first = w.baton("new", "x").stdout.strip()
    assert os.path.isdir(w.folder)
    open(first, "w").close()
    second = w.baton("new", "x").stdout.strip()
    assert second != first and (second.endswith("-x-2.md") or second[:-5] != first[:-5])


def test_tidy_never_overwrites(w):
    os.makedirs(os.path.join(w.folder, "old"))
    with open(os.path.join(w.folder, "old", "2026-10-01-1000-old.md"), "w") as f:
        f.write("earlier copy")
    old = w.handover(status="done", name="2026-10-01-1000-old.md")
    os.utime(old, (time.time() - 40 * 86400,) * 2)
    assert "moved 1" in w.baton("tidy").stdout
    assert open(os.path.join(w.folder, "old", "2026-10-01-1000-old.md")).read() == "earlier copy"
    assert os.path.isfile(os.path.join(w.folder, "old", "2026-10-01-1000-old-2.md"))


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such mode bits")
def test_baton_home_is_private(tmp_path):
    home = os.path.join(str(tmp_path), "fresh-baton")
    e = {"HOME": str(tmp_path), "BATON_HOME": home, "PATH": os.environ.get("PATH", ""), "CLAUDE_PID": "4242"}
    subprocess.run([sys.executable, "-I", BATON, "new", "x"], env=e, capture_output=True, timeout=30)
    assert oct(os.stat(home).st_mode & 0o777) == "0o700"
    assert oct(os.stat(os.path.join(home, "handovers")).st_mode & 0o777) == "0o700"


def test_context_says_when_the_mark_expired(w):
    p = w.handover()
    assert w.baton("mark", p).returncode == 0
    assert "expired" not in w.baton("context").stdout
    os.utime(w.marker(), (time.time() - 7 * 3600,) * 2)
    assert "marked: " in w.baton("context").stdout and "(expired" in w.baton("context").stdout


def test_list_and_tidy(w):
    old = w.handover(status="done", name="2026-10-01-1000-old.md")
    os.utime(old, (time.time() - 40 * 86400,) * 2)
    w.handover(name="2026-12-20-2315-new.md")
    out = w.baton("list").stdout.splitlines()
    assert out[0].startswith("open") and out[1].startswith("done")
    assert "moved 1" in w.baton("tidy").stdout
    assert os.path.isfile(os.path.join(w.folder, "old", "2026-10-01-1000-old.md"))


def test_tidy_into_archive_from_settings(w):
    with open(os.path.join(w.home, "config.json"), "w") as f:
        json.dump({"archive": "archive"}, f)
    os.makedirs(os.path.join(w.folder, "alt"))   # another folder does not matter
    old = w.handover(status="erledigt", name="2026-10-01-1000-old.md")
    os.utime(old, (time.time() - 40 * 86400,) * 2)
    w.baton("tidy")
    assert os.path.isfile(os.path.join(w.folder, "archive", "2026-10-01-1000-old.md"))


# check

def test_check_of_a_foreign_or_taken_file_marks_nothing(w):
    state = os.path.join(w.home, "state", "sess-1.json")
    taken = w.handover(status="taken, 20.12.2026")
    assert w.baton("check", taken).returncode == 0 and not os.path.exists(state)
    elsewhere = os.path.join(w.tmp, "notes.md")
    with open(elsewhere, "w", encoding="utf-8") as f:
        f.write(TEXT.format(status="open"))
    assert w.baton("check", elsewhere).returncode == 0 and not os.path.exists(state)


def test_odd_settings_fall_back(w):
    with open(os.path.join(w.home, "config.json"), "w") as f:
        json.dump({"archive": "..", "window": 0}, f)
    old = w.handover(status="done", name="2026-10-01-1000-old.md")
    os.utime(old, (time.time() - 40 * 86400,) * 2)
    assert "baton/handovers/old" in w.baton("tidy").stdout.replace(os.sep, "/")
    assert "about 166,000 tokens" in w.baton("context").stdout


def test_baton_home_spelled_oddly(w):
    p = w.handover()
    odd = w.home + os.sep + os.sep + "." + os.sep
    assert w.baton("mark", p, BATON_HOME=odd).returncode == 0
    assert os.path.isfile(w.marker())


def test_check_and_mark_tell_the_reminder(w):
    p = w.handover()
    state = os.path.join(w.home, "state", "sess-1.json")
    os.makedirs(os.path.dirname(state))
    with open(state, "w") as f:
        json.dump({"stage": 2, "handover": 1, "at": 300_000, "stale_told": True}, f)
    r = w.baton("check", p)
    assert r.returncode == 0 and r.stdout.startswith("ok:")
    got = json.load(open(state))
    assert got["stage"] == 2 and got["handover"] > 1 and "at" not in got and "stale_told" not in got
    os.remove(state)
    assert w.baton("mark", p).returncode == 0
    assert isinstance(json.load(open(state))["handover"], int)


@pytest.mark.parametrize("extra,word", [
    ("\n" * 60, "TOO LONG"),
    ("See `~/nowhere/file.md`.\n", "MISSING PATH"),
    ("See `~/nowhere/file.md:12`.\n", "MISSING PATH"),
    ("Use ghp_" + "a" * 30 + "\n", "SECRET"),
    ("glpat-abcdefghijklmnopqrst\n", "SECRET"),
    ("curl -u admin:hunter2222 https://example.org\n", "SECRET"),
    ("Authorization: Basic YWRtaW46aHVudGVy==\n", "SECRET"),
    ("sk_test_abcdefgh12\n", "SECRET"),
    ("AKIAABCDEFGHIJKLMNOP\n", "SECRET"),
    ("https://user:pass1234@example.org/x\n", "SECRET"),
    ("curl -u 'admin:hunter2222' https://example.org\n", "SECRET"),
    ('curl "https://x.org/a?b=1&c=2" -u admin:hunter2222\n', "SECRET"),
    ('DATABASE_URL=postgres://app:S3cr$t99@db:5432/app\n', "SECRET"),
    ('curl https://api.telegram.org/bot123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw/getMe\n', "SECRET"),
    ('Authorization: Basic cm9vdDpyb290\n', "SECRET"),
    ('Authorization: Bearer abc123def456\n', "SECRET"),
])
def test_check_finds_problems(w, extra, word):
    p = w.handover(text=TEXT.format(status="open") + extra)
    r = w.baton("check", p)
    assert r.returncode == 1 and word in r.stdout
    assert not os.path.exists(os.path.join(w.home, "state", "sess-1.json"))


@pytest.mark.parametrize("line", [
    'Das Passwort ist Sommer2026!x',
    'the password is hunter2hunter2',
    '| API key | Xq3v9LmZ2pT8aaaa |',
    'PASSWORD=1234567890',
    'password: hunter2',
    'Das Passwort des Testnutzers ist Sommer2026!x.',
    'Passwort lautet Xq3v9LmZ2pT',
    'Token: 12345678901234567890',
    'The api_key: Xq3v9LmZ2pT',
    "Kennwort: 'Sommer2026!'",
    'auth_token = "abcdef123456"',
    'password=Xy7!kq2',
    'PIN/password: 12345678',
    'TOTP secret: JBSWY3DPEHPK3PXP',
    'API key: AB12CD34EF56GH78',
    'password: correct-horse-battery-staple',
    'password: sonnenschein',
    'Passwort: SchöneGrüßeAusKöln',
    'Das Passwort lautet: Sommer2026!',
    'The password is: hunter2hunter2',
    'Password (staging): Sommer2026!',
    'API key (prod): abc123def456',
    'PIN: 12345678',
    'pw: hunter22',
    'Adminpasswort: Sommer2026!',
    'PGPASSWORD=hunter2hunter2',
    'accessToken: abc123def456',
    '"clientSecret": "abc123def456"',
    'aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY',
    'PIN: 1234',
    'password: 1234-5678-9012',
])
def test_check_asks_for_a_look_at_named_values(w, line):
    p = w.handover(text=TEXT.format(status="open") + line + "\n")
    r = w.baton("check", p)
    assert r.returncode == 0 and "LOOK line 7" in r.stdout
    assert line.split()[-1].strip("'\"") not in r.stdout   # never echoes the value


def test_check_needs_status(w):
    r = w.baton("check", w.handover(text="# Handover\n\nNo status here.\n"))
    assert r.returncode == 1 and "NO STATUS" in r.stdout


@pytest.mark.parametrize("line", [
    'The API key is in the keychain.',
    'Der Token ist im Keychain.',
    'tokens: 166,000 of 365,000',
    'max_tokens: 64000',
    '| Password | in 1Password |',
    'password: see the keychain',
    'secret = <from the vault>',
    'Token count: 341000',
    'api_key: ${API_KEY}',
    'Secrets: `OPENAI_API_KEY` in `.env`',
    'API key: `ANTHROPIC_API_KEY` from the environment',
    'Token = GH_TOKEN (gh auth)',
    'password: keychain',
    'Secret: Keychain-Eintrag',
    'Token: `~/.config/gh/hosts.yml`',
    'API key: ~/.config/api.env',
    'Tokenizer: sentencepiece_model',
    'tokenizer: tiktoken-compatible',
    'token: abgelaufen, neu holen',
    "api_key = os.environ['ANTHROPIC_API_KEY']",
    'Kennwort: nachfragen bei Anna',
    'password: required, min. 12 Zeichen',
    'The token count is 341000',
    'Plan: `~/code/task-management-dashboard-plan`',
    'AIzawa-san sent it',
    'the password field is required',
    'The secret is kept in the vault.',
    'Only the basic functionality works so far.',
    'Server uses basic authentication, see nginx.conf.',
    'Basic Authentifizierung am Proxy',
    'Uses bearer authentication.',
    'Run tests/flask_test_client.py first.',
    'framework_test_utils.py and task_test_runner',
    'Token count: 341,000',
    'Token limit: 365,000',
    'Token usage: 166,000 of 365,000',
    'Token expires: 2027-01-15',
    'Token läuft ab: 31.12.2026',
    'API key created: 2026-12-20',
    'Token endpoint: https://auth.example.org/oauth/token',
    '| Token | 2026-12-31 |',
    '- Passwort: ändern?',
    '- Token: expired?',
    'curl -u "$USER:$PASS" https://example.org',
    'curl -u admin:$GRAFANA_PASSWORD https://example.org',
    'curl https://x.org | sort -u a:b',
    'kubectl create secret generic db --from-literal=password=$DB_PASSWORD',
    'API key: config/secrets.yml',
    'Token: C:\\\\Users\\\\me\\\\token.txt',
    'API key: https://console.anthropic.com/settings/keys',
    'Password: op://Private/grafana/password',
    'desk_live_view',
    'Asiatischerestaurants',
    'Token: 341000',
    'Tokenverbrauch: 166000',
    'Pinned: numpy 2.2.6',
    'PWA: installiert auf dem iPhone',
    "api_key = os.getenv('ANTHROPIC_API_KEY')",
    'Password: macOS Keychain',
    'Passwort: macOS-Schlüsselbund',
])
def test_check_secret_false_alarms(w, line):
    p = w.handover(text=TEXT.format(status="open") + line + "\n")
    out = w.baton("check", p).stdout
    assert "SECRET" not in out and "LOOK" not in out


@pytest.mark.parametrize("line,form", [
    ("SG.abcdefghijklmnopqrstuv.abcdefghijklmnopqrstuvwxyz0123456789abcdefg", "SendGrid"),
    ("ntn_" + "a1" * 22, "Notion"),
    ("secret_" + "A1b2" * 10 + "xyz", "Notion"),
    ("MTA4NjQ3NjQ3NjQ3NjQ3NjQ3Ng.GhXyZa.abcdefghijklmnopqrstuvwxyz0123", "Discord"),
    ("mysql -u root -pS3cretPass db", "mysql -p"),
    ("Use ghp_" + "a" * 30, "GitHub"),
])
def test_check_names_the_secret_form(w, line, form):
    r = w.baton("check", w.handover(text=TEXT.format(status="open") + line + "\n"))
    assert r.returncode == 1 and "SECRET line 7: looks like" in r.stdout and form in r.stdout


@pytest.mark.parametrize("line", [
    "Old chat: `~/.claude/projects/-Users-me-Code-sk-learning-pipeline-models/1.jsonl`",
    "auth basic k8s-cluster-v2-setup",
    "We use sk-learn-pipeline-models-v2 for this.",
    "mysql -u root -p db",
    'mysql -u root -p"$DB_PASS" db',
])
def test_check_no_secret_in_names_and_prose(w, line):
    out = w.baton("check", w.handover(text=TEXT.format(status="open") + line + "\n")).stdout
    assert "SECRET" not in out


@pytest.mark.parametrize("line,look", [
    ("Die PIN 4711 gilt bis Freitag.", True),
    ("Passwort Tr0ub4dor fürs Testkonto", True),
    ("passwd: hunter2hunter2", True),
    ("Passwort ändern beim nächsten Login", False),
    ("password reset is in the menu", False),
    ("Kennwort 12 Zeichen lang", False),
])
def test_check_looks_at_values_right_after_the_word(w, line, look):
    r = w.baton("check", w.handover(text=TEXT.format(status="open") + line + "\n"))
    assert r.returncode == 0 and ("LOOK line 7" in r.stdout) == look


def test_check_limits_characters(w):
    r = w.baton("check", w.handover(text=TEXT.format(status="open") + "x" * 2500 + "\n"))
    assert r.returncode == 1 and "line 7 has 2,500 characters" in r.stdout
    long = TEXT.format(status="open") + ("y" * 1500 + "\n") * 12
    r = w.baton("check", w.handover(text=long))
    assert r.returncode == 1 and "characters, at most 16,000" in r.stdout


def test_check_path_with_a_space_is_one_path(w):
    os.makedirs(os.path.join(w.tmp, "Projekt"))
    r = w.baton("check", w.handover(text=TEXT.format(status="open") + "See `~/Projekt Kopie/x.md`.\n"))
    assert r.returncode == 1 and "MISSING PATH: ~/Projekt Kopie/x.md" in r.stdout
    os.makedirs(os.path.join(w.tmp, "Projekt Kopie"))
    open(os.path.join(w.tmp, "Projekt Kopie", "x.md"), "w").close()
    assert w.baton("check", w.handover(text=TEXT.format(status="open") + "See `~/Projekt Kopie/x.md`.\n")).returncode == 0


def test_rules_in_utf16_are_read(w):
    with open(os.path.join(w.home, "rules.md"), "w", encoding="utf-16") as f:
        f.write("Konten: K1 und K2. Übergaben auf Deutsch.")
    assert "Übergaben auf Deutsch." in w.baton("context").stdout


def test_check_paths_tolerant(w):
    os.makedirs(os.path.join(w.tmp, "code", "app"))
    with open(os.path.join(w.tmp, "code", "app", "main.py"), "w") as f:
        f.write("x\n")
    lines = ["File: `~/baton/config.json`, server: vps:/srv/x",
             "Line: `~/code/app/main.py:12` and `~/code/app/main.py#L3-L9`",
             "Glob: `~/code/app/*.py`, folder `~/code/app/`, braces `~/code/app/{main,x}.py`",
             "Test: `~/code/app/main.py::test_x`, `~/code/app/main.py:main`, `~/code/app/main.py:L12`",
             "Lint: `~/code/app/main.py:12:5`, `~/code/app/main.py::TestX::test_y`",
             "Command: `" + sys.executable + " -I ~/code/app/main.py`",
             "Route: `/api/users/42`, remote: `/baton-nowhere/www/index.html`"]
    p = w.handover(text=TEXT.format(status="open") + "\n".join(lines) + "\n")
    r = w.baton("check", p)
    assert r.returncode == 0, r.stdout
    for bad in ("`~/code/app/*.rs`", "`~/code/nope/main.py:12`", "`~/missing.md`"):
        r = w.baton("check", w.handover(text=TEXT.format(status="open") + bad + "\n"))
        assert r.returncode == 1 and "MISSING PATH" in r.stdout, bad


# context, new, session, search

def test_context_shows_rules_and_open(w):
    w.handover()
    with open(os.path.join(w.home, "rules.md"), "w", encoding="utf-8") as f:
        f.write("Always read STATUS.md first.\n")
    out = w.baton("context").stdout
    assert "`~/baton/handovers`" in out and "2026-12-20-2315-topic.md" in out
    assert "Always read STATUS.md first." in out and "take precedence" in out
    assert re.search(r"- Now: \d{4}-\d\d-\d\d \d\d:\d\d", out)


def test_context_shows_the_marked_path_under_home(w):
    p = w.handover()
    assert "marked" in w.baton("mark", p).stdout
    out = w.baton("context").stdout
    assert "marked: `~/baton/handovers/2026-12-20-2315-topic.md`" in out, out


def test_check_private_key_only_as_pem_header(w):
    prose = TEXT.format(status="open") + "Der private Key liegt in `~/baton`.\nThe private key is in the keychain.\n"
    r = w.baton("check", w.handover(text=prose))
    assert r.returncode == 0 and "SECRET" not in r.stdout, r.stdout
    pem = TEXT.format(status="open") + "-----BEGIN OPENSSH PRIVATE KEY-----\n"
    r = w.baton("check", w.handover(text=pem))
    assert r.returncode == 1 and "SECRET" in r.stdout


def test_check_route_whose_folder_differs_only_in_case(w):
    top = sorted(n for n in os.listdir(os.sep) if n[:1].isupper() and n.lower() not in os.listdir(os.sep))
    if not top:
        pytest.skip("no folder in / with a capital letter")
    text = TEXT.format(status="open") + f"Route: `/{top[0].lower()}/42/orders`\n"
    r = w.baton("check", w.handover(text=text))
    assert r.returncode == 0, r.stdout


def test_list_and_context_name_handovers_from_another_folder(w):
    shop, blog = os.path.join(w.tmp, "code", "shop"), os.path.join(w.tmp, "code", "blog")
    os.makedirs(os.path.join(shop, "src"))
    os.makedirs(blog)
    w.handover(name="2026-12-20-2300-shop.md", text=TEXT.format(status="open").replace(
        "As of:", "Folder: `~/code/shop`\nAs of:"))
    w.handover(name="2026-12-20-2310-blog.md", text=TEXT.format(status="open").replace(
        "As of:", "Ordner: `~/code/blog`\nAs of:"))
    w.handover(name="2026-12-20-2320-old.md")   # written before the Folder line: no note
    out = w.baton("list", cwd=os.path.join(shop, "src")).stdout
    lines = {line.split()[1].rsplit("/", 1)[1]: line for line in out.splitlines()}
    assert "another folder" not in lines["2026-12-20-2300-shop.md"]
    assert lines["2026-12-20-2310-blog.md"].endswith("· from another folder: ~/code/blog")
    assert "another folder" not in lines["2026-12-20-2320-old.md"]
    out = w.baton("context", cwd=shop).stdout
    assert "2026-12-20-2310-blog.md` · Status: open · 0 days old · from another folder: ~/code/blog" in out


def test_context_without_anything(w):
    out = w.baton("context", CLAUDE_PID=None).stdout
    assert "No open handovers" in out and "no CLAUDE_PID" in out and "No personal rules" in out


def test_custom_folder(w):
    with open(os.path.join(w.home, "config.json"), "w") as f:
        json.dump({"folder": "~/elsewhere"}, f)
    assert w.baton("new", "Big Topic!").stdout.strip().startswith(os.path.join(w.tmp, "elsewhere", ""))
    assert w.baton("new", "Big Topic!").stdout.strip().endswith("-big-topic.md")


def spoken_line(text, role="user", **more):
    content = text if role == "user" else [{"type": "text", "text": text}]
    return json.dumps({"type": role, "message": {"role": role, "content": content}, **more}) + "\n"


def test_search_only_what_was_said(w):
    """CLAUDE.md rides along in attachments and reminders of every chat: only prompts and answers count."""
    folder = os.path.join(w.tmp, ".claude", "projects", "p1")
    noise = [json.dumps({"type": "attachment", "attachment": {"content": "# CLAUDE.md masterplan"}}) + "\n",
             spoken_line("go on <system-reminder>masterplan rules</system-reminder>"),
             spoken_line("masterplan", isMeta=True),
             json.dumps({"type": "user", "message": {"role": "user", "content": [
                 {"type": "tool_result", "content": "masterplan.md"}]}}) + "\n"]
    with open(os.path.join(folder, "noise.jsonl"), "w", encoding="utf-8") as f:
        f.write(spoken_line("hello there") + "".join(noise))
    with open(os.path.join(folder, "said.jsonl"), "w", encoding="utf-8") as f:
        f.write(spoken_line("Fix the login page") + spoken_line("The Masterplan is ready.", role="assistant"))
    out = w.baton("search", "masterplan").stdout
    assert "said" in out and "noise" not in out
    assert "    starts with: Fix the login page" in out


def test_search_names_the_total_past_ten(w):
    folder = os.path.join(w.tmp, ".claude", "projects", "p1")
    for i in range(12):
        with open(os.path.join(folder, f"c{i:02d}.jsonl"), "w", encoding="utf-8") as f:
            f.write(spoken_line("needle"))
    out = w.baton("search", "needle").stdout
    assert out.count("starts with: needle") == 10 and "12 chats mention it, these are the 10 newest" in out


def test_session_and_search_in_every_account(w):
    k2 = os.path.join(w.tmp, ".claude-work", "projects", "p")
    os.makedirs(k2)
    with open(os.path.join(k2, "sess-2.jsonl"), "w") as f:
        f.write(spoken_line("about the Signpost plugin"))
    with open(os.path.join(k2, "sess-1.jsonl"), "w") as f:
        f.write(spoken_line("this chat itself mentions signpost"))
    assert w.baton("session").stdout.strip() == "~/.claude-work/projects/p/sess-1.jsonl"
    out = w.baton("search", "signpost").stdout
    assert "claude-work" in out and "sess-2" in out and "sess-1" not in out   # never the chat that searches
    assert "no chat" in w.baton("search", "nothing-like-this").stdout


@pytest.mark.parametrize("stored,query", [
    ('{"text": "Übergabe für den Kunden"}', "übergabe"),
    ('{"text": "ÜBERGABE"}', "Übergabe"),
    ('{"text": "\\u00dcbergabe"}', "Übergabe"),
    ('{"text": "he said \\"ship it\\" twice"}', 'said "ship it"'),
    ('{"text": "die PRÜFUNG läuft"}', "prüfung"),
    ('{"text": "KİM"}', "KİM"),
])
def test_search_any_language_and_json_escapes(w, stored, query):
    p = os.path.join(w.tmp, ".claude", "projects", "p1", "s3.jsonl")
    with open(p, "w", encoding="utf-8") as f:
        f.write('{"type": "user", "message": {"role": "user", "content": "' + stored[10:-2] + '"}}\n')
    assert "s3" in w.baton("search", query).stdout


def test_search_across_block_border(w):
    import importlib.util
    spec = importlib.util.spec_from_file_location("baton_cli", BATON)
    B = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(B)
    p = os.path.join(w.tmp, "big.jsonl")
    with open(p, "wb") as f:
        f.write(b"x" * 9 + "Übergabe".encode())   # the two bytes of Ü are split across the first block border
    for core in (b"", B.ascii_core("übergabe")):
        assert B.contains(p, B.needles("übergabe"), core, block=10)
        assert not B.contains(p, B.needles("überga be"), core, block=10)
    assert B.ascii_core('Der "Plan" für Übergabe') == b"bergabe" and B.ascii_core("Ü") == b""


def test_usage(w):
    assert "Usage" in w.baton().stdout
    assert w.baton("bogus").returncode == 2


def test_accounts_sharing_projects_count_once(w):
    os.makedirs(os.path.join(w.tmp, ".claude-two"))
    if not hasattr(os, "symlink") or (sys.platform == "win32" and not _can_symlink(w.tmp)):
        pytest.skip("symlinks need extra rights on Windows")
    os.symlink(os.path.join(w.tmp, ".claude", "projects"), os.path.join(w.tmp, ".claude-two", "projects"))
    with open(os.path.join(w.tmp, ".claude", "projects", "p1", "s9.jsonl"), "w") as f:
        f.write(spoken_line("needle"))
    assert len([x for x in w.baton("search", "NEEDLE").stdout.splitlines() if not x.startswith(" ")]) == 1


def _can_symlink(folder):
    try:
        os.symlink(folder, os.path.join(folder, "probe-link"))
        os.remove(os.path.join(folder, "probe-link"))
        return True
    except OSError:
        return False


def test_scripts_use_only_the_standard_library_and_no_network():
    """README, What it does on your machine: no packages, no other programs, no network."""
    import ast
    scripts = os.path.join(ROOT, "scripts")
    own = {f[:-3] for f in os.listdir(scripts) if f.endswith(".py")}
    pattern = re.compile(r"^\s*(import|from) (subprocess|socket|urllib|http|requests|ftplib|smtplib)\b|os\.system|os\.popen")
    for f in sorted(os.listdir(scripts)):
        if not f.endswith(".py"):
            continue
        with open(os.path.join(scripts, f), encoding="utf-8") as fh:
            text = fh.read()
        assert not [line for line in text.splitlines() if pattern.search(line)], f
        names = set()
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names.add(node.module.split(".")[0])
        if hasattr(sys, "stdlib_module_names"):  # Python 3.10 and newer
            assert names - own <= set(sys.stdlib_module_names), (f, names - own - set(sys.stdlib_module_names))
