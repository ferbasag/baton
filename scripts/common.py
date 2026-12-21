"""Shared helpers for the baton scripts. Standard library only, Python 3.8+.

Readers are forgiving: a missing, broken or oddly encoded file counts as empty, so one bad
file never breaks a hook. Settings live in ~/.baton/config.json (BATON_HOME overrides the
folder, which the tests use).
"""
import calendar
import glob
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # messages.py lies beside this file
from messages import MESSAGES, normalise  # noqa: E402

HOME = os.path.expanduser("~")
DEFAULTS = {
    "folder": "",          # where handovers live; "" means <baton home>/handovers
    "lang": "",            # language of baton's messages (see messages.py); "" means the system locale, else en
    "compact_at": 0,       # tokens at which auto-compact fires; 0 means 83 % of "window"
    "window": 200_000,     # context window of the model you use most
    "archive": "old",      # subfolder that `baton.py tidy` moves closed handovers to
}
MARKER_HOURS = 6
SWEEP_DAYS = 7  # markers of other windows are swept only after this, so their owners still learn of expiry
# Status words, English and German. The first of each pair is what baton writes.
STATUS_WORDS = {
    "open": ("open", "offen"),
    "taken": ("taken", "aufgenommen", "übernommen"),
    "superseded": ("superseded", "abgelöst", "weitergegeben"),
    "done": ("done", "erledigt"),
}
STATUS_DE = {"open": "offen", "taken": "aufgenommen", "superseded": "abgelöst", "done": "erledigt"}


def utf8_stdio():
    """Read and write UTF-8 whatever the console code page (python -I ignores PYTHONUTF8)."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def baton_home():
    return os.path.abspath(os.path.expanduser(os.environ.get("BATON_HOME") or os.path.join(HOME, ".baton")))


def read_text(path, limit=None):
    """A text file as UTF-8, or as UTF-16 when it starts with a UTF-16 BOM (Windows editors save rules.md
    that way). Undecodable bytes become U+FFFD; at most `limit` characters."""
    try:
        with open(path, "rb") as f:
            data = f.read(limit * 4 + 4) if limit else f.read()
    except OSError:
        return ""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    else:
        text = data.decode("utf-8-sig", errors="replace")
    return text[:limit] if limit else text


def read_json(path, default):
    try:
        data = json.loads(read_text(path) or "null")
    except ValueError:
        return default
    return data if isinstance(data, type(default)) else default


def make_dir(path):
    """Create a folder. baton's own home is created readable only by the user (0700): handovers can hold
    paths and plans that other users of a shared machine should not read. Windows ignores the mode."""
    home = baton_home()
    path = os.path.abspath(path)
    if (path == home or path.startswith(home + os.sep)) and not os.path.isdir(home):
        os.makedirs(home, mode=0o700, exist_ok=True)
    os.makedirs(path, mode=0o700, exist_ok=True)


def write_json(path, data):
    make_dir(os.path.dirname(path))
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def setting(key):
    """A setting, normalised: wrong types fall back to the default."""
    value = read_json(os.path.join(baton_home(), "config.json"), {}).get(key, DEFAULTS[key])
    default = DEFAULTS[key]
    if isinstance(default, int):  # a window or limit below 10,000 tokens is a typo, 0 means "not set"
        ok = isinstance(value, int) and not isinstance(value, bool) and (value >= 10_000 or value == 0 == default)
        return value if ok else default
    if key == "archive":
        name = os.path.basename(value.strip().rstrip("/\\")) if isinstance(value, str) else ""
        return name if name not in ("", ".", "..") else default
    if key == "lang":
        return normalise(value) or locale_lang() or "en"
    return value if isinstance(value, str) else default


def locale_lang():
    """The language of the system locale, read as gettext reads it, or "": LC_ALL, LC_MESSAGES or
    LANG, and before them the first known entry of LANGUAGE unless the locale is C or unset.
    Windows sets none of them, so there only the lang setting helps."""
    locale = next((os.environ[n].strip() for n in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(n, "").strip()), "")
    if locale.split(".")[0] in ("", "C", "POSIX"):
        return ""
    for entry in os.environ.get("LANGUAGE", "").split(":"):
        if normalise(entry):
            return normalise(entry)
    return normalise(locale)


def chosen_german():
    """True only when ~/.baton/config.json says lang de. The locale changes baton's messages to the
    user, never the Status words, the date in handovers or the texts for Claude."""
    return normalise(read_json(os.path.join(baton_home(), "config.json"), {}).get("lang")) == "de"


def message(key, **values):
    """A message for the user in baton's language (messages.py)."""
    return MESSAGES[setting("lang")][key].format(**values)


def handover_dir():
    folder = setting("folder").strip()
    return os.path.abspath(os.path.expanduser(folder)) if folder else os.path.join(baton_home(), "handovers")


def marker_dir():
    """Marks stay on this machine, even when the handover folder is shared or synced."""
    return os.path.join(baton_home(), "waiting")


def state_dir():
    return os.path.join(baton_home(), "state")


def configured(key):
    """Is this setting written in config.json with a valid value?"""
    config = read_json(os.path.join(baton_home(), "config.json"), {})
    return bool(config.get(key)) and config[key] == setting(key)


def learned_file():
    return os.path.join(baton_home(), "learned.json")


LEARN_READ = 8 * 1024 * 1024  # the boundary is among the last lines of the transcript


def pending_learn_file(session):
    """Marks a chat whose automatic compaction baton still has to learn from (see learn)."""
    return os.path.join(state_dir(), os.path.basename(str(session)) + ".learn")


def stamp_seconds(value):
    """Seconds since the epoch of a transcript timestamp such as 2026-12-21T07:17:09.068Z, or None."""
    try:
        return calendar.timegm(time.strptime(value[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        return None


def learn(transcript, start=0, fresh=None, final=True):
    """After an automatic compaction: remember at how many tokens it fired (compact_boundary, preTokens).
    The reminders then use the real point instead of a guess for a 200,000-token window.

    Claude Code runs the SessionStart hook for "compact" before it writes the boundary line. So
    resume.py accepts only a boundary at most `fresh` seconds old (written before the hook, as other
    versions may do) and otherwise notes the transcript's size; the next reminder call then looks
    only at lines after that `start`, so a boundary of an earlier compaction never counts.
    Returns whether the boundary looked as expected: True, False, or None when it cannot tell yet
    (file unreadable, or no matching boundary and not final)."""
    if not isinstance(transcript, str) or not transcript:
        return None
    try:
        with open(os.path.expanduser(transcript), "rb") as f:
            end = f.seek(0, 2)
            start = start if isinstance(start, int) and 0 <= start <= end else 0  # rewritten file: all of it
            f.seek(max(start, end - LEARN_READ))
            tail = f.read()
    except OSError:
        return None
    for line in reversed(tail.split(b"\n")):
        if b'"compact_boundary"' not in line:
            continue
        try:
            entry = json.loads(line)
            if entry.get("subtype") != "compact_boundary":
                continue  # the word inside some other line, such as a tool result
            meta = entry.get("compactMetadata") or {}
        except (ValueError, AttributeError):
            continue
        if fresh is not None:
            when = stamp_seconds(entry.get("timestamp"))
            if when is None or when < time.time() - fresh:
                break  # the newest boundary belongs to an earlier compaction
        pre = meta.get("preTokens") if isinstance(meta, dict) else None
        if not isinstance(pre, int) or isinstance(pre, bool):
            return False
        if meta.get("trigger") == "auto" and pre >= 10_000:
            write_json(learned_file(), {**read_json(learned_file(), {}), "compact_at": pre, "time": int(time.time())})
        return True  # only the newest boundary counts; a manual /compact teaches nothing
    return False if final else None  # a compaction without any boundary line in the transcript


def learned_limit():
    """Tokens at the last automatic compaction baton learned from, or 0."""
    value = read_json(learned_file(), {}).get("compact_at")
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 10_000 else 0


def compact_limit():
    """compact_at from the settings, else 83 % of a set window, else what baton learned, else a guess."""
    if configured("compact_at"):
        return setting("compact_at")
    if configured("window"):
        return int(setting("window") * 0.83)
    return learned_limit() or int(DEFAULTS["window"] * 0.83)


def limit_is_default():
    """True when neither compact_at nor window is set and nothing was learned, so the limit is only a guess."""
    return not (configured("compact_at") or configured("window") or learned_limit())


def short(path):
    """A path with the home folder written as ~, and / as separator on every system (for display)."""
    path = os.path.abspath(path)
    if path == HOME or path.startswith(HOME + os.sep):
        return ("~" + path[len(HOME):]).replace(os.sep, "/")
    return path


def config_dirs():
    """Every Claude Code account folder on this machine: CLAUDE_CONFIG_DIR, ~/.claude, ~/.claude-*.

    Only folders that hold a projects/ folder count, so tool caches named .claude-something
    stay out. Accounts that share one projects/ folder (a symlink) count once.
    """
    seen, out = set(), []
    for d in [os.environ.get("CLAUDE_CONFIG_DIR") or ""] + [os.path.join(HOME, ".claude")] \
            + sorted(glob.glob(os.path.join(HOME, ".claude-*"))):
        d = os.path.abspath(os.path.expanduser(d)) if d else ""
        real = os.path.realpath(os.path.join(d, "projects")) if d else ""
        if d and real not in seen and os.path.isdir(real):
            seen.add(real)
            out.append(d)
    return out


def account_name(config_dir):
    """A short label for an account folder: its name without the leading dot."""
    return os.path.basename(config_dir.rstrip(os.sep)).lstrip(".") or config_dir


STATUS_RE = re.compile(r"^Status:\s*(\S+)", re.MULTILINE)


def status_of(path):
    """('open'|'taken'|'superseded'|'done'|'', raw line) from the Status line in the first 15 lines."""
    head = "\n".join(read_text(path, 4000).splitlines()[:15])
    m = STATUS_RE.search(head)
    if not m:
        return "", ""
    word = m.group(1).strip(",.;:").lower()
    line = head[m.start():].splitlines()[0]
    for key, words in STATUS_WORDS.items():
        if word in words:
            return key, line
    return "", line


def status_word(key):
    return STATUS_DE[key] if chosen_german() else key


def now_label():
    return time.strftime("%d.%m.%Y, %H:%M") if chosen_german() else time.strftime("%Y-%m-%d %H:%M")


def account_label():
    d = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(HOME, ".claude")
    return account_name(os.path.abspath(os.path.expanduser(d)))
