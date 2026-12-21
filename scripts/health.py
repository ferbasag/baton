"""Self-check: does Claude Code still give baton what baton relies on?

baton depends on things a Claude Code update may change: fields of the hook input, the
transcript format and CLAUDE_PID. When one breaks, baton does not fail loudly, it falls silent
(no reminder, no pick-up after /clear). So the hooks check the fields they use anyway while they
run, which costs nothing because the data is at hand. A broken check is remembered here and the
user hears of it once per check and version, in one line. `baton.py doctor` shows the record and
actively checks the rest; after an update of Claude Code, SessionStart runs those active checks
as soon as the transcripts hold enough answers of the new version.

Rules that keep it quiet when nothing is wrong:
- a check that cannot tell (a fresh chat has no answers yet) gives no verdict and changes nothing;
- a broken check heals only by a good verdict from the same or a newer version, so an old window
  still open next to a new one does not heal what the new version broke;
- the line for a broken check is told once per check and version, decided by creating a marker
  file exclusively, so several windows starting at once do not all tell it;
- the active checks wait for answers of the running version and only count those.

State in <baton home>/health.json: newest (highest Claude Code version seen), due (active checks
wanted), broken ({check: {since}}), ok ({check: version of the last good verdict}), seen
({event: {version: count}}, the last versions), quiet (PostToolBatch calls in a row without any
answer in the transcript). Markers in <baton home>/health-told/. Never raises.
"""
import glob
import json
import os
import re
import time

from common import HOME, baton_home, config_dirs, make_dir, message, read_json, write_json

TESTED = "2.1.353"  # the Claude Code version the last release was tested with (README says the same)
CHECKS = {
    "hook.session_start": "SessionStart sends source (startup, resume, clear, compact)",
    "hook.prompt": "UserPromptSubmit and PostToolBatch send session_id and transcript_path",
    "hook.tool_calls": "PostToolBatch sends tool_calls with tool_name and tool_input",
    "env.claude_pid": "CLAUDE_PID is set in the terminal (pick-up after /clear)",
    "transcript.answers": "the transcript holds Claude's answers as type assistant (reminders, search)",
    "transcript.usage": "answers in the transcript carry message.usage with the input counters (reminders)",
    "transcript.compact": "after a compaction the transcript holds compact_boundary with preTokens (learning)",
    "accounts": "transcripts lie in <account folder>/projects (session, search)",
}
VERSION_RE = re.compile(r"claude-code_(\d+(?:-\d+)+)")
NUMBER_RE = re.compile(r"\d+(\.\d+)+")
COUNTERS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
KEEP_VERSIONS = 3
COUNT_CAP = 50  # past this, counting one more event is not worth a write
TAIL = 2 * 1024 * 1024
NEWEST = 3  # the newest answers that decide transcript.usage
QUIET_RUNS = 5  # PostToolBatch calls in a row without any answer in the transcript: transcript.answers broken
ENOUGH = 3  # answers of the running version the active checks need before they judge
NO_ANSWER_LINES = 50  # lines of the running version without a single answer: transcript.answers broken


def health_file():
    return os.path.join(baton_home(), "health.json")


def cc_version(entry=None):
    """The running Claude Code version: from AI_AGENT (claude-code_2-1-353_agent), else from a
    transcript line, else ""."""
    m = VERSION_RE.search(os.environ.get("AI_AGENT", ""))
    return m.group(1).replace("-", ".") if m else entry_version(entry)


def entry_version(entry):
    v = entry.get("version") if isinstance(entry, dict) else None
    return v if isinstance(v, str) and NUMBER_RE.fullmatch(v) else ""


def transcript_version(path, read=64 * 1024):
    """The version field of the newest transcript line that has one, or ""."""
    if not isinstance(path, str) or not path:
        return ""
    try:
        with open(os.path.expanduser(path), "rb") as f:
            end = f.seek(0, 2)
            f.seek(max(0, end - read))
            lines = f.read().split(b"\n")
    except OSError:
        return ""
    for line in reversed(lines):
        if b'"version"' in line:
            try:
                v = entry_version(json.loads(line))
            except ValueError:
                continue
            if v:
                return v
    return ""


def version_key(v):
    """A sortable form of a version; () for anything that is not one (a hand-edited state file)."""
    return tuple(int(x) for x in v.split(".")) if isinstance(v, str) and NUMBER_RE.fullmatch(v) else ()


def load():
    data = read_json(health_file(), {})
    for key in ("broken", "seen", "ok"):
        if not isinstance(data.get(key), dict):
            data[key] = {}
    return data


def save(data):
    try:
        write_json(health_file(), data)
        return True
    except OSError:
        return False


def record(event, results, version=""):
    """Remember what one hook saw. results: {check: True | False | None}; None means no verdict.
    Returns the state as written."""
    version = version or cc_version()
    data = load()
    before = json.dumps(data, sort_keys=True)
    if version and version_key(version) > version_key(data.get("newest")):
        data["newest"], data["due"] = version, True  # first run or an update: run the active checks
    if event and version:
        counts = data["seen"].get(event)
        counts = data["seen"][event] = counts if isinstance(counts, dict) else {}
        n = counts.get(version) if isinstance(counts.get(version), int) else 0
        counts[version] = min(n + 1, COUNT_CAP)
        for old in sorted(counts, key=version_key)[:-KEEP_VERSIONS]:
            counts.pop(old, None)
    results = dict(results)
    if results.get("transcript.answers") == "quiet":  # PostToolBatch with no answer in the transcript
        runs = data["quiet"] + 1 if isinstance(data.get("quiet"), int) and data.get("quiet_in") == version else 1
        data["quiet"], data["quiet_in"] = min(runs, COUNT_CAP), version
        results["transcript.answers"] = False if runs >= QUIET_RUNS else None
    elif results.get("transcript.answers") is True:
        data.pop("quiet", None)
        data.pop("quiet_in", None)
    for check, verdict in results.items():
        b = data["broken"].get(check)
        if verdict is False and not isinstance(b, dict):
            data["broken"][check] = {"since": version or "?"}
        elif verdict is True:
            if version:
                data["ok"][check] = version
            since = b.get("since") if isinstance(b, dict) else None
            if b is not None and (not isinstance(b, dict) or version_key(version) >= version_key(since)):
                data["broken"].pop(check, None)  # healed only by the same or a newer version
    if json.dumps(data, sort_keys=True) != before:
        save(data)
    return data


def first_to_tell(check, version):
    """True for exactly one caller per check and version: the one that creates the marker."""
    folder = os.path.join(baton_home(), "health-told")
    try:
        make_dir(folder)
        fd = os.open(os.path.join(folder, re.sub(r"[^\w.-]", "_", f"{check}@{version}")),
                     os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
        return True
    except OSError:
        return False


def notice():
    """One line for the user about broken checks not yet told for their version, or None."""
    data = load()
    new = sorted(c for c, b in data["broken"].items()
                 if isinstance(b, dict) and first_to_tell(c, str(b.get("since") or "?")))
    if not new:
        return None
    since = max((str(data["broken"][c].get("since") or "?") for c in new), key=version_key)
    return message("broken", version=since, checks=", ".join(new[:3]) + (" …" if len(new) > 3 else ""))


def is_due():
    return bool(load().get("due"))


def own_account():
    return os.path.abspath(os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(HOME, ".claude")))


def newest_transcripts(limit=5, days=14):
    """The newest transcripts of this account only: other accounts are none of the check's business."""
    cutoff, found = time.time() - days * 86400, []
    for d in [own_account()]:
        for p in glob.glob(os.path.join(d, "projects", "*", "*.jsonl")):
            try:
                mtime = os.path.getmtime(p)
            except OSError:
                continue
            if mtime >= cutoff:
                found.append((mtime, p))
    return [p for _, p in sorted(found, reverse=True)[:limit]]


def tail_entries(path):
    try:
        with open(path, "rb") as f:
            end = f.seek(0, 2)
            f.seek(max(0, end - TAIL))
            lines = f.read().split(b"\n")
    except OSError:
        return
    for line in lines[1:] if end > TAIL else lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict):
            yield e


def has_usage(entry):
    usage = (entry.get("message") or {}).get("usage") if isinstance(entry.get("message"), dict) else None
    return isinstance(usage, dict) and any(isinstance(usage.get(k), int) for k in COUNTERS)


def usage_verdict(newest):
    """newest: whether each of the newest answers had usage, newest first."""
    if newest and newest[0]:
        return True
    return False if len(newest) >= NEWEST and not any(newest[:NEWEST]) else None


def active(version=""):
    """The checks no hook sees by itself, read from the end of the newest transcripts of this account
    (only counted, nothing is kept or shown). Only lines of the running version count, when it is
    known. Returns ({check: verdict}, answers of that version)."""
    version = version or cc_version()
    dirs = config_dirs()
    out = {"accounts": True if dirs else None}
    lines = answers = boundaries = good = 0
    newest = []
    for path in newest_transcripts():
        entries = list(tail_entries(path))
        for e in reversed(entries):
            if version and entry_version(e) != version:
                continue
            lines += 1
            if e.get("type") == "assistant" and not e.get("isSidechain"):
                answers += 1
                if len(newest) < NEWEST:
                    newest.append(has_usage(e))
            if e.get("subtype") == "compact_boundary":
                boundaries += 1
                meta = e.get("compactMetadata")
                good += isinstance(meta, dict) and isinstance(meta.get("preTokens"), int)
    out["transcript.answers"] = True if answers else (False if lines >= NO_ANSWER_LINES else None)
    out["transcript.usage"] = usage_verdict(newest)
    out["transcript.compact"] = True if good else (False if boundaries else None)
    return out, answers


def run_due():
    """After an update (or the first run): the active checks, until enough answers of the new version
    were there to judge."""
    results, answers = active()
    data = record("", results)
    if answers >= ENOUGH or results.get("transcript.answers") is False:
        data["due"] = False
        save(data)
    return results


def pid_checked_here():
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "cli"  # other entrypoints may run without it


def doctor():
    """Lines for `baton.py doctor` and whether everything is fine."""
    version = cc_version()
    results, _ = active(version)
    if pid_checked_here():
        results["env.claude_pid"] = os.environ.get("CLAUDE_PID", "").isdigit()
    data = record("", results, version)
    version = version or str(data.get("newest") or "")
    lines = [f"Claude Code {version or '(version unknown)'}, baton tested with {TESTED}"
             + (" (newer than tested)" if version_key(version) > version_key(TESTED) else "")]
    for check, what in CHECKS.items():
        b = data["broken"].get(check)
        if isinstance(b, dict):
            state = f"BROKEN since {b.get('since', '?')}"
        elif check == "env.claude_pid" and not pid_checked_here():
            state = "not checked here"
        elif version and data["ok"].get(check) == version:
            state = "ok"
        else:
            state = "not seen yet" if not data["ok"].get(check) else f"ok in {data['ok'][check]}"
        lines.append(f"{state:<20} {check:<20} {what}")
    seen = []
    for ev, counts in sorted(data["seen"].items()):
        if isinstance(counts, dict):
            n = counts.get(version) if isinstance(counts.get(version), int) else 0
            seen.append(f"{ev} {n}{'+' if n >= COUNT_CAP else ''}")
    lines.append(f"hooks seen in this version: {', '.join(seen) or 'none yet'}")
    return lines, not data["broken"]
