#!/usr/bin/env python3
"""baton's command line, called by the skill. Standard library only, Python 3.8+.

Usage:
  baton.py context                 settings, the user's rules and open handovers (for the skill)
  baton.py new TOPIC               the file name for a new handover, with date and time
  baton.py check FILE              length, paths, secrets; on success marks this chat as handed over
                                   (only an open handover in the folder); LOOK lines ask for a look
  baton.py mark FILE               after /clear this window resumes FILE (needs the user's yes)
  baton.py unmark                  this window resumes nothing after /clear
  baton.py take FILE [--force]     set Status to taken, with time and account
  baton.py close FILE superseded|done
  baton.py list                    handovers with their status, newest first
  baton.py session                 the transcript of this chat, in any account
  baton.py search TEXT             recent chats of every account that mention TEXT
  baton.py tidy                    move closed handovers older than 30 days to old/ (setting archive)
  baton.py doctor                  does Claude Code still give baton what it relies on? (health.py)
"""
import glob
import json
import os
import re
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (MARKER_HOURS, account_label, account_name, baton_home, compact_limit, config_dirs,  # noqa: E402
                    handover_dir, limit_is_default, make_dir, message, marker_dir, read_json, read_text, setting, short,
                    state_dir, status_of, status_word, now_label, utf8_stdio, write_json, STATUS_RE)

MAX_LINES = 60
MAX_CHARS = 16_000  # 60 full lines; a handover that holds more is not short any more
MAX_LINE = 2_000
RULES_LIMIT = 8000
# Forms that are a secret whatever the words around them: check refuses the file and names the form.
SECRET_FORMS = [(name, re.compile(rx, re.IGNORECASE)) for name, rx in [
    ("an sk- API key", r"(?<![a-z0-9/_.-])sk-[a-z0-9_-]{32,}"),
    ("a Stripe key", r"(?<![a-z0-9])(sk|rk)_(live|test)_[a-z0-9]{8,}"),
    ("a GitHub token", r"(?<![a-z0-9])(gh[pousr]_[a-z0-9]{20,}|github_pat_)"),
    ("a GitLab token", r"(?<![a-z0-9])glpat-[a-z0-9_-]{16,}"),
    ("an npm token", r"(?<![a-z0-9])npm_[a-z0-9]{20,}"),
    ("a Hugging Face token", r"(?<![a-z0-9])hf_[a-z0-9]{20,}"),
    ("a Google key", r"(?<![a-z0-9])(AIza[0-9a-z_-]{30,}|GOCSPX-)"),
    ("a Figma token", r"(?<![a-z0-9])figd_"),
    ("a Slack token", r"(?<![a-z0-9])(xox[a-z]-|xapp-)"),
    ("a SendGrid key", r"(?<![a-z0-9])SG\.[a-z0-9_-]{16,}\.[a-z0-9_-]{16,}"),
    ("a Notion token", r"(?<![a-z0-9])(secret_[a-z0-9]{43}|ntn_[a-z0-9]{40,})(?![a-z0-9])"),
    ("a Discord bot token", r"(?-i:(?<![A-Za-z0-9])[MNO][A-Za-z0-9_-]{23,27}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,})"),
    ("an AWS key", r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("a Telegram bot token", r"(?<![0-9])[0-9]{8,10}:AA[a-z0-9_-]{20,}"),
    ("a JSON web token", r"\beyJ[a-z0-9_-]{8,}\."),
    ("a private key", r"(?-i:-----BEGIN [A-Z ]*PRIVATE KEY-----)"),
    ("an Authorization header", r"authorization: *(basic|bearer) +[a-z0-9._=+/-]{8,}"),
    ("a bearer token", r"\bbearer +(?=[a-z0-9._=+/-]*[0-9=])[a-z0-9._=+/-]{16,}"),
    ("a password in a URL", r"://(?![$<{%])[^/ :@]+:(?![$<{%])[^/ @]+@"),
    ("a password after curl -u", r"\bcurl\b(?:[^|;&]|&(?!&))* (-u ?|--user[ =])[\"']?[^\s:\"']+:(?![$<{%\"'])[^\s\"']"),
    ("a password after mysql -p", r"\bmysql(dump)?\b[^|;&\n]* -p(?![$<{%\"'\s])[^\s]{3,}"),
]]
# A name such as password, with up to three words or a bracket, then : = | is ist lautet, then a value.
# Such a line is shown for a look, not refused: only a reader can tell a value from a hint.
NAMED = re.compile(r"(?<!max_)(passwor[dt]|kennwort|passphrase|passwd|secret|api[_ -]?(key|schlüssel)"
                   r"|(?<![a-z])(pin|pwd?)(?![a-z])|token(?!s|iz|verbrauch|stand))[a-z_]*(?:[\s\"'`*]+(?:\([^)]*\)|[\w-]+)){0,3}?[\s\"'`*]*"
                   r"(?:[:=|]|\b(?:is|ist|lautet)\b *[:=]?)[\s\"'`*]*(?P<value>[^\s\"'`|]+)", re.IGNORECASE)
HARMLESS = {"see", "siehe", "in", "im", "from", "aus", "stored", "kept", "liegt", "steht", "keychain", "schlüsselbund",
            "1password", "bitwarden", "vault", "env", "environment", "umgebung", "required", "nötig", "none", "keine",
            "kein", "empty", "leer", "set", "gesetzt", "unset", "missing", "fehlt", "unknown", "unbekannt", "ask",
            "nachfragen", "the", "der", "die", "das", "a", "an", "ein", "eine", "not", "nicht", "only", "nur", "yes",
            "no", "ja", "nein", "true", "false", "null", "expired", "abgelaufen", "valid", "gültig", "ok", "ändern",
            "change", "rotate", "rotieren", "erneuern", "renew", "neu", "new", "later", "später", "todo", "offen"}
STORES = ("keychain", "schlüsselbund", "1password", "bitwarden", "vault", "env", ".env", "op://")
NOT_A_VALUE = re.compile(r"\b(count|limit|usage|budget|expires?|endpoint|url|created|läuft|type|format|length|"
                         r"länge|name|file|datei|field|feld|refresh|rotation|scope)\b", re.IGNORECASE)


DATE_OR_COUNT = re.compile(r"[0-9]{1,3}([,.][0-9]{3})+|[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{2,4}"
                           r"|[0-9]{1,2}:[0-9]{2}(:[0-9]{2})?")
PATH_LIKE = re.compile(r"(\./|\.\./|~/|/)[^\s]*|[\w.-]+([/\\][\w.-]+)*\.[a-z0-9]{1,5}|[a-z]:\\.*", re.IGNORECASE)


def looks_like_value(match):
    """Is the word after `password:` possibly the value itself, rather than a hint, reference, number or path?"""
    value = match.group("value")
    v = value.rstrip(".,;:)!?")
    head = match.group(0)[:match.start("value") - match.start(0)].lower()
    after = match.string[match.start("value"):match.start("value") + 40].lower()
    if not v or v.lower() in HARMLESS or NOT_A_VALUE.search(head) or "://" in v or any(x in after for x in STORES) \
            or re.search(r"=[$<{%]", v):
        return False
    if v[0] in "$<%{[(" or re.fullmatch(r"[A-Z][A-Z0-9]*(_[A-Z0-9]+)+", v) \
            or v.startswith(("os.environ", "os.getenv", "getenv", "process.env", "ENV[")):
        return False  # a reference such as $X, ${X}, <placeholder>, A_VARIABLE_NAME
    if DATE_OR_COUNT.fullmatch(v) or PATH_LIKE.fullmatch(v):
        return False  # 341,000, 2026-12-31, 31.12.2026, 12:30, ~/x, config/secrets.yml, C:\\x
    if v.isdigit():  # a PIN of 4 digits or more gets a look, a token count up to 7 digits does not
        return len(v) >= (8 if "token" in head else 4)
    return len(v) >= 4


# A word like PIN or Passwort with the value right after it, no colon: "Die PIN 4711", "Passwort Tr0ub4dor".
# Only values with a digit count, so "Passwort ändern" or "password reset" stay quiet.
BARE = re.compile(r"(?<![a-z])(pin|passwor[dt]|kennwort|passwd)\s+(?P<value>(?=[^\s]*[0-9])[^\s\"'`|]{4,})", re.IGNORECASE)


def secret_form(line):
    """The name of the first certain secret form in a line, or ""."""
    return next((name for name, rx in SECRET_FORMS if rx.search(line)), "")


def secret_lines(lines):
    """(refused, look): (line number, form) for each certain secret, and lines a reader should look at."""
    refused = [(n, f) for n, f in ((n, secret_form(line)) for n, line in enumerate(lines, 1)) if f]
    seen = {n for n, _ in refused}
    look = [n for n, line in enumerate(lines, 1) if n not in seen and (
        any(looks_like_value(m) for m in NAMED.finditer(line))
        or any(looks_like_value(m) and not DATE_OR_COUNT.fullmatch(m.group("value").rstrip(".,;:)!?"))
               for m in BARE.finditer(line)))]
    return refused, look


PATH_IN_TICKS = re.compile(r"`((?:~/|/[^/`\s]+/)[^`]*)`")
LINE_REF = re.compile(r"((::?[\w.\[\]-]+)+|#L\d+(-L?\d+)?)$")  # file.py:12:5, :L12, ::TestX::test_y, :main, #L3-L9


def fail(text):
    print(text)
    sys.exit(1)


def resolve(path):
    path = os.path.expanduser(path)
    if not os.path.isabs(path) and not os.path.exists(path):
        path = os.path.join(handover_dir(), path)
    return os.path.abspath(path)


def handovers():
    """Handover files, newest name first (names start with the date), subfolders left out."""
    return sorted(glob.glob(os.path.join(handover_dir(), "*.md")), reverse=True)


def cmd_context(_):
    home = baton_home()
    rules = os.path.join(home, "rules.md")
    pid = os.environ.get("CLAUDE_PID", "")
    marker = os.path.join(marker_dir(), f"{pid}.txt")
    print(f"- Now: {now_label()} (use this for As of)")
    print(f"- Handover folder: `{short(handover_dir())}`")
    print(f"- Account: {account_label()} · language of baton's messages: {setting('lang')} · "
          f"automatic compaction at about {compact_limit():,} tokens"
          + (" (a guess for a 200,000-token window)" if limit_is_default() else ""))
    print(f"- Start sentence in that language: `{message('sentence', path='FILE')}`")
    print(f"- This window: {'CLAUDE_PID ' + pid if pid.isdigit() else 'no CLAUDE_PID, so no resume after /clear'}"
          + (f" · marked: `{short(os.path.expanduser(read_text(marker).strip()))}`"
             + (" (expired: /clear will not pick it up)" if time.time() - os.path.getmtime(marker) > MARKER_HOURS * 3600 else "")
             if pid.isdigit() and os.path.isfile(marker) else ""))
    open_ones = [(p, status_of(p)) for p in handovers()[:40]]
    open_ones = [(p, s) for p, s in open_ones if s[0] in ("open", "taken")][:8]
    if open_ones:
        print("- Open or taken handovers (newest first):")
        for p, (_, line) in open_ones:
            age = (time.time() - os.path.getmtime(p)) / 86400
            print(f"  - `{short(p)}` · {line} · {age:.0f} days old{other_folder(p)}")
    else:
        print("- No open handovers.")
    text = read_text(rules).strip()
    if text:
        cut = len(text) > RULES_LIMIT
        print(f"\n### The user's rules (`{short(rules)}`, they take precedence)\n")
        print(text[:RULES_LIMIT] + ("\n\n(cut here: read the whole file)" if cut else ""))
    else:
        print(f"\n(No personal rules yet. The user can write them to `{short(rules)}`.)")


def slug(text, limit=60, max_bytes=150):
    """A file name part from a topic: lower case, composed (NFC), marks that compose with nothing (the dot
    of a lowered Turkish İ) dropped, cut to `limit` characters and `max_bytes` bytes, no dash at either end."""
    text = unicodedata.normalize("NFC", text.strip().lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^\w-]+", "-", text, flags=re.UNICODE).strip("-")[:limit]
    while len(text.encode("utf-8")) > max_bytes:
        text = text[:-1]
    return text.strip("-") or "handover"


def free_name(path):
    """`path`, or with -2, -3 … before the extension when a file of that name exists."""
    stem, ext = os.path.splitext(path)
    n = 1
    while os.path.exists(path):
        n += 1
        path = f"{stem}-{n}{ext}"
    return path


def cmd_new(args):
    make_dir(handover_dir())
    print(free_name(os.path.join(handover_dir(), time.strftime("%Y-%m-%d-%H%M-") + slug(" ".join(args)) + ".md")))


def path_exists(text):
    """Does a backtick path exist? Line numbers (`f.py:12`) and command arguments (`/usr/bin/env x`) are cut
    off, globs need one match. An absolute path whose first folder is unknown here (`/api/users`) is a
    route or a path on another machine, not checked."""
    text = text.strip()
    words = text.split()
    for i, cand in enumerate([text] + ([words[0]] if len(words) > 1 else [])):
        cand = os.path.expanduser(LINE_REF.sub("", cand))
        if i and not (os.path.isfile(cand) and os.access(cand, os.X_OK)):
            continue  # `/usr/bin/env x` is a command with arguments; `~/Projekt Kopie/x` is one path
        if os.path.exists(cand) or (any(c in cand for c in "*?[") and glob.glob(cand)) \
                or ("{" in cand and glob.glob(re.sub(r"\{[^{}]*\}", "*", cand))):
            return True
    if not text.startswith("~"):
        # Compare the first folder by its exact name: on macOS /users is /Users, /home is an autofs folder.
        top = text.lstrip("/").split("/")[0].split()[0]
        try:
            return top not in os.listdir(os.sep)
        except OSError:
            return not os.path.isdir(os.sep + top)
    return False


def remember_handover(path):
    """Tell the reminder hook that this chat has a handover now (it fills in the token count). Only for an
    open handover in the folder: checking someone else's file is no handover of this chat."""
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    in_folder = os.path.normcase(os.path.realpath(os.path.dirname(path))) == \
        os.path.normcase(os.path.realpath(handover_dir()))
    if re.fullmatch(r"[\w-]+", session) and in_folder and status_of(path)[0] == "open":
        state = os.path.join(state_dir(), session + ".json")
        old = read_json(state, {})
        write_json(state, {"stage": old.get("stage", 0), "handover": int(time.time())})


def cmd_check(args):
    if len(args) != 1:
        fail("usage: baton.py check FILE")
    path = resolve(args[0])
    text = read_text(path)
    if not text:
        fail(f"MISSING: {short(path)}")
    problems = []
    lines = text.splitlines()
    if len(lines) > MAX_LINES:
        problems.append(f"TOO LONG: {len(lines)} lines, at most {MAX_LINES}")
    if len(text) > MAX_CHARS:
        problems.append(f"TOO LONG: {len(text):,} characters, at most {MAX_CHARS:,}")
    for n, line in enumerate(lines, 1):
        if len(line) > MAX_LINE:
            problems.append(f"TOO LONG: line {n} has {len(line):,} characters, at most {MAX_LINE:,}")
    if not status_of(path)[0]:
        problems.append("NO STATUS: the first lines need 'Status: open' (or offen)")
    for p in sorted(set(PATH_IN_TICKS.findall(text))):
        if not path_exists(p):
            problems.append(f"MISSING PATH: {p}")
    refused, look = secret_lines(lines)
    for n, form in refused:
        problems.append(f"SECRET line {n}: looks like {form}. Name only where it is kept, never the value")
    if problems:
        fail("\n".join(problems))
    remember_handover(path)
    print(f"ok: {short(path)}, {len(lines)} lines")
    for n in look:
        print(f"LOOK line {n}: a value may follow a word like password or token. If it is the secret itself, "
              "replace it with where it is kept and check again; a hint or a name is fine.")


def cmd_mark(args):
    if len(args) != 1:
        fail("usage: baton.py mark FILE")
    pid = os.environ.get("CLAUDE_PID", "")
    if not pid.isdigit():
        fail("NOT MARKED: no CLAUDE_PID in this shell. Give the user the start sentence to paste instead.")
    path = resolve(args[0])
    if status_of(path)[0] != "open":
        fail(f"NOT MARKED: {short(path)} is missing or not open")
    make_dir(marker_dir())
    marker = os.path.join(marker_dir(), f"{pid}.txt")
    with open(marker, "w", encoding="utf-8") as f:
        f.write(short(path) + "\n")
    remember_handover(path)
    print(f"marked: after /clear this window resumes {short(path)} (valid {MARKER_HOURS} hours)")


def cmd_unmark(_):
    pid = os.environ.get("CLAUDE_PID", "")
    marker = os.path.join(marker_dir(), f"{pid}.txt")
    if pid.isdigit() and os.path.isfile(marker):
        os.remove(marker)
        print("unmarked: /clear in this window starts a plain new chat")
    else:
        print("nothing to unmark")


STATUS_BYTES = re.compile(rb"^Status:[^\r\n]*", re.MULTILINE)
CHAT_RE = re.compile(r"\b(?:chat|Chat) ([0-9a-f]{8})\b")
LOCK_SECONDS = 30


def this_chat():
    """The first 8 characters of this chat's session id, or "" outside Claude Code."""
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    return session[:8].lower() if re.fullmatch(r"[0-9a-fA-F]{8}[\w-]*", session) else ""


def taken_by_other(line):
    """True when a taken line names a chat that is not this one. Lines without a chat id (written by
    baton 0.2.2 and older) name nobody, so they count as nobody else's."""
    m = CHAT_RE.search(line)
    return bool(m) and m.group(1) != this_chat()


class Locked(Exception):
    pass


def locked(path):
    """A lock beside the handover for one status change: two chats that take the same handover in the same
    instant get one ok and one refusal. A lock older than LOCK_SECONDS is left over from a crash."""
    lock = path + ".lock"
    for _ in range(2):
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return lock
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(lock) < LOCK_SECONDS:
                    raise Locked()
                os.remove(lock)
            except FileNotFoundError:
                pass
    raise Locked()


def set_status(path, key, allowed):
    """Rewrite the Status line, and only its bytes: BOM, line endings and every other byte stay as they were.
    `allowed(current_key, current_line)` returns an error text or "", checked again under the lock."""
    try:
        lock = locked(path)
    except Locked:
        fail(f"NOT CHANGED: another chat is changing {short(path)} right now. Run `baton.py list` and ask the user.")
    except OSError as e:
        fail(f"NOT CHANGED: {short(path)}: {e.strerror or e}")
    try:
        error = allowed(*status_of(path))
        if error:
            fail(error)
        with open(path, "rb") as f:
            data = f.read()
        head_end = 0
        for _ in range(15):
            nl = data.find(b"\n", head_end)
            head_end = len(data) if nl < 0 else nl + 1
        bom = 3 if data.startswith(b"\xef\xbb\xbf") else 0
        m = STATUS_BYTES.search(data, bom, head_end)
        if not m:
            fail(f"NO STATUS LINE in {short(path)}")
        chat = this_chat()
        new = f"Status: {status_word(key)}" + (
            f", {now_label()}, {account_label()}" + (f", chat {chat}" if chat else "") if key == "taken" else "")
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "wb") as f:
            f.write(data[:m.start()] + new.encode("utf-8") + data[m.end():])
        os.replace(tmp, path)
        return new
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass


def closed_note(key, line):
    return (f"it is closed ('{line}'). Its successor is the newest handover on the same topic: "
            "run `baton.py list`.") if key in ("superseded", "done") else f"it says '{line or 'no status'}'."


def cmd_take(args):
    force = "--force" in args
    args = [a for a in args if a != "--force"]
    if len(args) != 1:
        fail("usage: baton.py take FILE [--force]")
    path = resolve(args[0])
    if not os.path.isfile(path):
        fail(f"MISSING: {short(path)}")

    def allowed(key, line):
        if key == "open" or force:
            return ""
        if key == "taken":
            return (f"NOT TAKEN: {short(path)} says '{line}': another chat may still work on it. "
                    "Ask the user before taking it with --force.")
        return f"NOT TAKEN: {short(path)}: {closed_note(key, line)}"
    print(set_status(path, "taken", allowed))


def cmd_close(args):
    force = "--force" in args
    args = [a for a in args if a != "--force"]
    if len(args) != 2 or args[1] not in ("superseded", "done"):
        fail("usage: baton.py close FILE superseded|done [--force]")
    path = resolve(args[0])
    if not os.path.isfile(path):
        fail(f"MISSING: {short(path)}")

    def allowed(key, line):
        if key == "taken" and taken_by_other(line) and not force:
            return (f"NOT CLOSED: {short(path)} says '{line}', taken by another chat that may still work on it. "
                    "Ask the user before closing it with --force.")
        return ""
    print(set_status(path, args[1], allowed))


FOLDER_RE = re.compile(r"^(?:Folder|Ordner|Projektordner) *: *`?([^`\n]+?)`?\s*$", re.M | re.I)


def folder_of(path):
    """The project folder a handover names in its first 15 lines, or ""."""
    head = "\n".join(read_text(path, 4000).splitlines()[:15])
    m = FOLDER_RE.search(head)
    return m.group(1).strip() if m else ""


def other_folder(path):
    """A note when the handover names a project folder that is neither this one nor above or below it."""
    named = folder_of(path)
    if not named:
        return ""
    there = os.path.normcase(os.path.realpath(os.path.expanduser(named)))
    here = os.path.normcase(os.path.realpath(os.getcwd()))
    related = here == there or here.startswith(there.rstrip(os.sep) + os.sep) or there.startswith(here + os.sep)
    return "" if related else f" · from another folder: {named}"


def cmd_list(_):
    for p in handovers():
        print(f"{status_of(p)[0] or '?':<11} {short(p)}{other_folder(p)}")


def transcripts(days=30):
    cutoff = time.time() - days * 86400
    for d in config_dirs():
        for p in glob.glob(os.path.join(d, "projects", "*", "*.jsonl")):
            try:
                if os.path.getmtime(p) >= cutoff:
                    yield d, p
            except OSError:
                pass


def needles(text):
    """The search text as bytes, the way it can appear in a transcript: raw UTF-8 and JSON-escaped, each
    in lower, upper, capitalised and title case (bytes.lower then evens out every ASCII letter)."""
    out = set()
    for variant in {text, text.lower(), text.upper(), text.capitalize(), text.title(), text.casefold()}:
        for ascii_only in (False, True):
            out.add(json.dumps(variant, ensure_ascii=ascii_only)[1:-1].encode("utf-8").lower())
            out.add(variant.encode("utf-8").lower())
    return sorted(out, key=len, reverse=True)


def ascii_core(text):
    """The longest piece of the search text that every form in needles() contains: ASCII, no quote or
    backslash, checked against each form (`KİM` lowers to `ki̇m`, its upper form has no `ki`)."""
    runs = re.findall(r'[\x20-\x7e]+', text.lower().replace('"', "\x00").replace("\\", "\x00"))
    forms = needles(text)
    for run in sorted(runs, key=len, reverse=True):
        if all(run.encode() in f for f in forms):
            return run.encode()
    return b""


def contains(path, wanted, core=b"", block=8 * 1024 * 1024):
    """Search big files block by block with overlap, fast: ASCII lowering in C, no decoding. A block
    without the shared core is skipped at once. Only a first sieve: said() decides."""
    keep = max(len(n) for n in wanted)
    tail = b""
    try:
        with open(path, "rb") as f:
            while True:
                chunk = f.read(block)
                if not chunk:
                    return False
                data = tail + chunk.lower()
                if (not core or core in data) and any(n in data for n in wanted):
                    return True
                tail = data[-keep:]
    except OSError:
        return False


REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)


def spoken(entry):
    """What the user or Claude said in one transcript line: prompts and answers, not tool results,
    attachments, meta lines or system reminders (they carry CLAUDE.md and would match every chat)."""
    if not isinstance(entry, dict) or entry.get("type") not in ("user", "assistant") or entry.get("isMeta") \
            or entry.get("isSidechain") or entry.get("isCompactSummary"):
        return ""
    content = (entry.get("message") or {}).get("content") if isinstance(entry.get("message"), dict) else None
    if isinstance(content, str):
        parts = [content]
    elif isinstance(content, list):
        parts = [b.get("text") for b in content if isinstance(b, dict) and b.get("type") == "text"]
    else:
        return ""
    return REMINDER.sub("", "\n".join(p for p in parts if isinstance(p, str)))


def fold(text):
    return unicodedata.normalize("NFC", text).casefold()


def said(path, text, wanted):
    """Does a prompt or an answer in this transcript contain the text?"""
    goal = fold(text)
    try:
        with open(path, "rb") as f:
            for line in f:
                low = line.lower()
                if any(n in low for n in wanted):
                    try:
                        if goal in fold(spoken(json.loads(line))):
                            return True
                    except ValueError:
                        continue
    except OSError:
        pass
    return False


def first_prompt(path, limit=2 * 1024 * 1024):
    """The first thing the user typed in a chat, on one short line."""
    try:
        with open(path, "rb") as f:
            for line in f:
                limit -= len(line)
                if limit < 0:
                    break
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict) and e.get("type") == "user":
                    words = " ".join(spoken(e).split())
                    if words and not words.startswith("<"):
                        return words[:60] + ("…" if len(words) > 60 else "")
    except OSError:
        pass
    return ""


def cmd_session(_):
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not re.fullmatch(r"[\w-]+", session):
        fail("no CLAUDE_CODE_SESSION_ID in this shell")
    for d in config_dirs():
        hits = glob.glob(os.path.join(d, "projects", "*", session + ".jsonl"))
        if hits:
            print(short(hits[0]))
            return
    fail("transcript not found in " + ", ".join(short(d) for d in config_dirs()))


def cmd_search(args):
    text = " ".join(args).strip()
    if not text:
        fail("usage: baton.py search TEXT")
    wanted, core = needles(text), ascii_core(text)
    own = os.environ.get("CLAUDE_CODE_SESSION_ID", "") + ".jsonl"
    found = []
    for d, p in transcripts():
        if os.path.basename(p) != own and contains(p, wanted, core) and said(p, text, wanted):
            found.append((os.path.getmtime(p), d, p))
    for mtime, d, p in sorted(found, reverse=True)[:10]:
        sid = os.path.basename(p)[:-6]
        print(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(mtime))}  {account_name(d):<18} {sid}  {short(p)}")
        start = first_prompt(p)
        if start:
            print(f"    starts with: {start}")
    if len(found) > 10:
        print(f"{len(found)} chats mention it, these are the 10 newest: search for something more specific")
    if not found:
        print("no chat in the last 30 days mentions it")


def cmd_tidy(_):
    old = os.path.join(handover_dir(), setting("archive"))
    moved = 0
    for p in handovers():
        if status_of(p)[0] in ("superseded", "done") and time.time() - os.path.getmtime(p) > 30 * 86400:
            make_dir(old)
            os.replace(p, free_name(os.path.join(old, os.path.basename(p))))
            moved += 1
    print(f"moved {moved} to {short(old)}")


def cmd_doctor(_):
    import health
    lines, fine = health.doctor()
    print("\n".join(lines))
    sys.exit(0 if fine else 1)


COMMANDS = {"context": cmd_context, "new": cmd_new, "check": cmd_check, "mark": cmd_mark, "unmark": cmd_unmark,
            "take": cmd_take, "close": cmd_close, "list": cmd_list, "session": cmd_session, "search": cmd_search,
            "tidy": cmd_tidy, "doctor": cmd_doctor}


def main(argv):
    utf8_stdio()
    if not argv or argv[0] not in COMMANDS:
        print(__doc__)
        sys.exit(0 if not argv else 2)
    COMMANDS[argv[0]](argv[1:])


if __name__ == "__main__":
    main(sys.argv[1:])
