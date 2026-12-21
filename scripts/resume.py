#!/usr/bin/env python3
"""SessionStart hook: after /clear, picks up the handover this window marked.

How it fits together: when the user agrees to move to a fresh chat, the skill runs
`baton.py mark FILE`, which writes <baton home>/waiting/<CLAUDE_PID>.txt. CLAUDE_PID is the
Claude Code process of the window and stays the same across /clear. After /clear this hook
finds the marker of the same window, deletes it, hands the start sentence to the new chat as
context and tells the user that the chat waits for their first message. Claude Code does not
start a chat on its own after /clear, so the hook does not pretend to.

Takes a marker only when the session source is "clear", the marker is at most 6 hours old and
the handover still says Status: open; an older one is dropped with a note, and so is one whose
handover is gone or no longer open. A start or resume
drops the window's own marker: a fresh process never agreed to it (process ids get reused, in
containers above all), and resuming means the user chose another way. Markers of other windows
are swept only after 7 days, so a window that is still open learns that its mark expired.
After an automatic compaction (source "compact") it also learns the token count at which it fired,
so the reminders need no window setting. Claude Code writes the boundary line only after this hook,
so usually it leaves a note for reminder.py, which learns at the next prompt or tool call. Never raises, never blocks.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (MARKER_HOURS, SWEEP_DAYS, chosen_german, learn, marker_dir, message,  # noqa: E402
                    pending_learn_file, read_text, short, status_of, utf8_stdio, write_json)
import health  # noqa: E402

FRESH = 60  # seconds: a boundary this new was written for this compaction, before the hook

# For Claude, not the user: English, and German as written before. The user's messages are in messages.py.
CONTEXT = {
    "en": "This window wrote a handover and the user typed /clear to continue in a fresh chat. "
          "Unless the user's first message says otherwise: {sentence} (skill baton, section Resume).",
    "de": "Dieses Fenster hat eine Übergabe geschrieben, der Nutzer hat /clear getippt, um im frischen "
          "Chat weiterzumachen. Wenn seine erste Nachricht nichts anderes sagt: {sentence} "
          "(Skill baton, Abschnitt Resume).",
}


def sweep(folder, keep=None):
    """Delete markers of other windows older than SWEEP_DAYS, except `keep`."""
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return
    for e in entries:
        try:
            if e.name.endswith(".txt") and e.path != keep and time.time() - e.stat().st_mtime > SWEEP_DAYS * 86400:
                os.remove(e.path)
        except OSError:
            pass


def check_health(data, compact_ok):
    """What this SessionStart tells about Claude Code (health.py), and once after an update the
    active checks. Returns a line for the user, or None."""
    try:
        if data.get("hook_event_name") != "SessionStart":
            return None  # not a call baton registered for: no verdict
        source = data.get("source")
        results = {"hook.session_start": isinstance(source, str) and bool(source)}
        if health.pid_checked_here():
            results["env.claude_pid"] = os.environ.get("CLAUDE_PID", "").isdigit()
        if source == "compact":
            results["transcript.compact"] = compact_ok
        health.record("SessionStart", results, health.cc_version() or health.transcript_version(
            data.get("transcript_path")))
        if health.is_due():
            health.run_due()
        if (os.environ.get("CLAUDE_CODE_ENTRYPOINT") or "").startswith("sdk"):
            return None  # claude -p and SDK runs: nobody reads the line
        return health.notice()
    except Exception:
        return None


def say(out, note):
    """Print the hook output, with the health note appended to its systemMessage."""
    if note:
        out = dict(out or {})
        out["systemMessage"] = f"{out['systemMessage']}\n{note}" if out.get("systemMessage") else note
    if out:
        print(json.dumps(out, ensure_ascii=False))


def main():
    utf8_stdio()
    try:
        data = json.loads(sys.stdin.read() or "null")
    except ValueError:
        return
    if not isinstance(data, dict) or data.get("agent_id"):
        return
    compact_ok = None
    if data.get("source") == "compact":
        path = data.get("transcript_path")
        compact_ok = learn(path, fresh=FRESH, final=False)
        session = data.get("session_id")
        if compact_ok is None and isinstance(session, str) and session and isinstance(path, str) and path:
            try:  # the boundary is not written yet: reminder.py learns from what follows this size
                write_json(pending_learn_file(session), {"transcript": path, "time": int(time.time()),
                                                         "offset": os.path.getsize(os.path.expanduser(path))})
            except OSError:
                pass
    note = check_health(data, compact_ok)  # first: if it ever took long, the mark would still be there
    say(pick_up(data), note)


def pick_up(data):
    """The output for a marked window after /clear, or None."""
    folder = marker_dir()
    pid = os.environ.get("CLAUDE_PID", "")
    mine = os.path.join(folder, f"{pid}.txt") if pid.isdigit() else None
    sweep(folder, keep=mine)
    if not mine or not os.path.isfile(mine):
        return None
    if data.get("source") in ("startup", "resume"):
        os.remove(mine)  # a fresh process or another chat: the yes was not given here
        return None
    if data.get("source") != "clear":
        return None
    age = time.time() - os.path.getmtime(mine)
    path = os.path.abspath(os.path.expanduser(read_text(mine).strip()))
    os.remove(mine)  # a marker counts exactly once
    if not os.path.isfile(path) or status_of(path)[0] != "open":
        # gone, already taken, superseded or done: say so, or the user waits in an empty chat
        return {"systemMessage": message("unavailable", path=short(path))}
    sentence = message("sentence", path=short(path))
    if age > MARKER_HOURS * 3600:
        return {"systemMessage": message("expired", hours=MARKER_HOURS, sentence=sentence)}
    return {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": CONTEXT["de" if chosen_german() else "en"].format(sentence=sentence),
        },
        "systemMessage": message("taking", path=short(path)),
    }


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
