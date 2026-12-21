#!/usr/bin/env python3
"""Reminds Claude to write a handover before Claude Code compacts the chat on its own.

Hook for UserPromptSubmit and PostToolBatch. Reads how full the context is from the end of the
transcript: the last main-chain answer, sum of its three input counters (the same basis as
context_window.used_percentage in the status line). Silent below the first threshold. Without a
handover at most two reminders per filling phase; with one, at most two notes that it is outdated.
A handover written early, below the rearm line, still counts until the chat is compacted.

A handover counts as written when this session writes a .md into the handover folder (Write or
Edit, or a shell command whose redirect, tee, cp, mv, sed -i or perl -i target lies there), or
when `baton.py check` or `baton.py mark` succeeds on an open handover there (they record it in
the state themselves). Reading, copying out of the folder or listing does not count; /baton or
/baton write keeps the reminders quiet for about one turn (3 % growth), since the handover is
about to be written, but does not count as one. Every own
write renews the mark. The mark expires once the chat has grown by 11 % of the compaction point
after it; then a note says the handover is outdated, once more at the second threshold if the
chat has grown by another 5 % since. Never
raises, never blocks.
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (HOME, chosen_german, compact_limit, handover_dir, learn, learned_file, make_dir,  # noqa: E402
                    pending_learn_file, limit_is_default, message as user_message, read_json, state_dir,
                    utf8_stdio, write_json)
import health  # noqa: E402

FIRST, SECOND, REARM = 0.82, 0.93, 0.68  # shares of the compaction point
EXPIRE = 0.11  # share of the compaction point the chat may grow after its handover
STALE_GAP = 0.05  # growth between the two notes that a handover is outdated
QUIET_AFTER_SLASH = 0.03  # growth after /baton during which no reminder comes (one turn, roughly)
BLOCK = 256 * 1024
MAX_READ = 48 * 1024 * 1024  # longest real transcript line seen: 24 MB
HUGE = 4 * 1024 * 1024       # only tool results with images are this long, never answers
COUNTERS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
MARKS = (b'"assistant"', b'"compact_boundary"', b'"isCompactSummary"')
SLASH_WRITE = re.compile(r"/baton(:baton)?(\s+write)?\s*$")
OPERATORS = ("<<<", "<<-", "&>>", "&&", "||", ";;", "|&", ">>", ">|", ">&", "&>", "<<", ">", "<", "|", ";", "&", "\n",
             "(", ")")
SEPARATORS = {"&&", "||", ";;", "|&", "|", ";", "&", "\n", "(", ")"}
ARITHMETIC = re.compile(r"\$\(\([^()]*\)\)")
REDIRECTS = {">", ">>", ">|", "&>", "&>>"}
WRAPPERS = {"sudo", "command", "nohup", "time", "env", "exec", "timeout", "then", "do", "else", "if", "elif", "while",
            "until", "!", "{", "}"}
WRAPPER_ARGS = {  # options that take a value, per wrapper
    "sudo": {"-u", "-g", "-C", "-D", "-p", "-h", "-U", "-r", "-t", "--user", "--group"},
    "env": {"-u", "-C", "-S", "--unset", "--chdir"},
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
}
COPIERS = {"cp", "mv", "install"}
IN_PLACE = re.compile(r"-[a-zA-Z0-9]*i|--in-place")
NOT_IN_PLACE = re.compile(r"-[a-zA-Z]*[MI]")  # perl -Mstrict, -Ilib: the i belongs to a module or path

TEXT = {
    "en": {
        "state": "{n} of about {limit} tokens",
        "over": "{n} tokens, past the usual point of automatic compaction",
        "rule": "baton's rule: write the handover (skill `baton`) at the next stopping point, after the "
                "current step and not in the middle of it, and offer the user the move to a fresh chat in one line.",
        "guess": " (baton's guess for a 200,000-token window; set yours in ~/.baton/config.json)",
        "close": "Automatic compaction is close",
        "close_guess": "If the window has 200,000 tokens, automatic compaction is close",
        "1": "Context of this chat: {state}. After that Claude Code compacts on its own and details get lost. {rule}",
        "2": "Context of this chat: {state}. {close}, there is no handover yet, and the next "
             "stopping point is the end of the current step, even if the whole task is not done. {rule}",
        "stale": "Context of this chat: {state}. The handover of this chat is outdated: the chat has grown by about "
                 "{grown} tokens since. baton's rule: update the same handover file (skill `baton`) at the next "
                 "stopping point, after the current step and not in the middle of it.",
        "sep": ",",
    },
    "de": {
        "state": "{n} von rund {limit} Token",
        "over": "{n} Token, über der üblichen Grenze der automatischen Zusammenfassung",
        "rule": "Regel von baton: Die Übergabe (Skill `baton`) wird am nächsten Haltepunkt nach dem laufenden "
                "Teilschritt geschrieben, nicht mittendrin, und der Wechsel in einen neuen Chat wird dem Nutzer in "
                "einer Zeile angeboten.",
        "guess": " (Schätzung von baton für ein Fenster von 200.000 Token; das eigene in ~/.baton/config.json "
                 "eintragen)",
        "close": "Die automatische Zusammenfassung steht kurz bevor",
        "close_guess": "Hat das Fenster 200.000 Token, steht die automatische Zusammenfassung kurz bevor",
        "1": "Kontextstand dieses Chats: {state}. Danach fasst Claude Code automatisch zusammen, dabei gehen "
             "Einzelheiten verloren. {rule}",
        "2": "Kontextstand dieses Chats: {state}. {close}, eine Übergabe "
             "gibt es noch nicht, und der nächste Haltepunkt ist das Ende des gerade laufenden Teilschritts, auch "
             "wenn die ganze Aufgabe noch nicht fertig ist. {rule}",
        "stale": "Kontextstand dieses Chats: {state}. Die Übergabe dieses Chats ist veraltet: Der Chat ist seitdem "
                 "um rund {grown} Token gewachsen. Regel von baton: Dieselbe Übergabedatei (Skill `baton`) wird am "
                 "nächsten Haltepunkt nach dem laufenden Teilschritt aktualisiert, nicht mittendrin.",
        "sep": ".",
    },
}


def lines_backwards(f):
    """Lines from the end of the file, in blocks, at most MAX_READ. None last at the file start."""
    end = pos = f.seek(0, 2)
    rest = []  # pieces of a line that spans block borders, last piece first
    while pos > 0 and end - pos < MAX_READ:
        n = min(BLOCK, pos)
        pos -= n
        f.seek(pos)
        parts = f.read(n).split(b"\n")
        rest.append(parts[-1])
        if len(parts) > 1:
            yield b"".join(reversed(rest))
            yield from reversed(parts[1:-1])
            rest = [parts[0]]
    if pos == 0:
        yield b"".join(reversed(rest))
        yield None


def context_tokens(path, stats=None):
    """(tokens, entrypoint). 0 = fresh or just compacted, None = cannot tell.

    Forks (--fork-session) copy old answers with old, high counters behind the compact
    boundary. Such lines carry forkedFrom and count only when newer than the boundary.
    stats, a dict, learns how many answers were read and how many carried usage (health.py).
    """
    value = stamp = entry = None
    stats = {} if stats is None else stats
    stats.setdefault("answers", 0)
    stats.setdefault("newest", [])  # whether each answer read had usage, newest first
    stats.setdefault("version", "")
    with open(path, "rb") as f:
        for line in lines_backwards(f):
            if line is None:
                return value or 0, entry
            if len(line) > HUGE or not any(m in line for m in MARKS):
                continue
            try:
                e = json.loads(line)
                if e.get("isSidechain"):
                    continue
                if e.get("subtype") == "compact_boundary":
                    if value and stamp >= (e.get("timestamp") or ""):
                        return value, entry
                    return 0, entry or e.get("entrypoint")
                if value:
                    continue
                if e.get("isCompactSummary"):
                    return 0, e.get("entrypoint")
                if e.get("type") != "assistant":
                    continue
                stats["answers"] += 1
                stats["version"] = stats["version"] or health.entry_version(e)
                stats["newest"].append(health.has_usage(e))
                usage = e["message"].get("usage")
                usage = usage if isinstance(usage, dict) else {}
                value = sum(usage.get(k) or 0 for k in COUNTERS)
            except Exception:
                continue  # broken or half-written line
            if value:  # 0 on synthetic messages (errors, interrupts): keep looking
                stamp, entry = e.get("timestamp") or "", e.get("entrypoint")
                if not e.get("forkedFrom"):
                    return value, entry
    return value or None, entry


def shell_tokens(cmd):
    """(text, is_operator) pairs of a shell command: quotes resolved, comments and heredoc bodies left out.

    A rough reader, not a shell: enough to tell where output goes. A quoted '>' stays a word.
    """
    cmd = ARITHMETIC.sub("0", cmd)  # $((1<<2)) is no heredoc
    out, word, quoted, pending, want_delim, i, n = [], "", False, [], False, 0, len(cmd)

    def flush():
        nonlocal word, quoted, want_delim
        if word or quoted:
            if want_delim:
                pending.append(word)
                want_delim = False
            out.append((word, False))
        word, quoted = "", False

    while i < n:
        c = cmd[i]
        if c == "\\" and i + 1 < n:
            if cmd[i + 1] != "\n":
                word += cmd[i + 1]
            i += 2
        elif c == "'":
            j = cmd.find("'", i + 1)
            j = n if j < 0 else j
            word, quoted, i = word + cmd[i + 1:j], True, j + 1
        elif c == '"':
            j = i + 1
            while j < n and cmd[j] != '"':
                if cmd[j] == "\\" and j + 1 < n:
                    word += cmd[j + 1]
                    j += 2
                    continue
                word += cmd[j]
                j += 1
            quoted, i = True, j + 1
        elif c in " \t":
            flush()
            i += 1
        elif c == "#" and not word and not quoted:
            j = cmd.find("\n", i)
            i = n if j < 0 else j
        else:
            op = next((o for o in OPERATORS if cmd.startswith(o, i)), None)
            if not op:
                word += c
                i += 1
                continue
            if op in REDIRECTS | {">&"} and word.isdigit() and not quoted:
                word = ""  # a file descriptor such as the 2 in 2>
            flush()
            out.append((op, True))
            i += len(op)
            if op in ("<<", "<<-"):
                want_delim = True
            elif op == "\n" and pending:
                for delim in pending:  # skip the heredoc bodies that start on this line
                    while i < n:
                        j = cmd.find("\n", i)
                        line, i = cmd[i:n if j < 0 else j], n if j < 0 else j + 1
                        if line.strip() == delim:
                            break
                pending = []
    flush()
    return out


def shell_targets(cmd):
    """Paths a shell command writes to: redirect and tee targets, cp/mv destinations, sed -i and perl -i
    files. A `cd DIR` earlier in the command is followed for relative paths.

    Each item is (path, is_copy_destination)."""
    targets, segments, seg, here, saved, pushed = [], [], [], "", [], []
    for text, is_op in shell_tokens(cmd) + [("\n", True)]:
        if is_op and text in SEPARATORS:
            segments.append(seg)
            segments.append(text)  # ( and ) mark a subshell: a cd inside ends with it
            seg = []
        else:
            seg.append((text, is_op))

    def at(path):
        return os.path.join(here, path) if here and not os.path.isabs(os.path.expanduser(path)) \
            and not path.startswith("$") else path

    for seg in segments:
        if seg == "(":
            saved.append(here)
        elif seg == ")":
            here = saved.pop() if saved else here  # an unmatched ) closes a case branch, not a subshell
        if isinstance(seg, str):
            continue
        words, k = [], 0
        while k < len(seg):
            text, is_op = seg[k]
            if is_op:
                nxt = seg[k + 1][0] if k + 1 < len(seg) and not seg[k + 1][1] else None
                if nxt is not None and (text in REDIRECTS or (text == ">&" and not re.fullmatch(r"\d+|-", nxt))):
                    targets.append((at(nxt), False))
                k += 1 if nxt is None else 2
                continue
            words.append(text)
            k += 1
        while words and (re.match(r"[A-Za-z_]\w*=", words[0]) or os.path.basename(words[0]) in WRAPPERS):
            wrapper = os.path.basename(words.pop(0))
            while wrapper in WRAPPER_ARGS and words and words[0].startswith("-"):
                words = words[2:] if words[0] in WRAPPER_ARGS[wrapper] else words[1:]
            if wrapper == "timeout" and words:
                words = words[1:]  # the duration
        if not words:
            continue
        name, args = os.path.basename(words[0]), words[1:]
        plain = [a for a in args if not a.startswith("-")]
        if name == "pushd" and len(plain) == 1:
            pushed.append(here)
            here = at(plain[0])
        elif name == "popd":
            here = pushed.pop() if pushed else ""
        elif name == "cd" and args == ["-"]:
            here = ""  # back to where it was: unknown here, so the session's folder
        elif name == "cd" and len(plain) == 1:
            here = at(plain[0])
        elif name == "tee":
            targets += [(at(a), False) for a in plain]
        elif name in COPIERS:
            dest = next((args[j + 1] for j, a in enumerate(args[:-1]) if a in ("-t", "--target-directory")), None)
            dest = dest or next((a.split("=", 1)[1] for a in args if a.startswith("--target-directory=")), None)
            if dest or len(plain) >= 2:
                targets.append((at(dest or plain[-1]), True))
        elif name in ("sed", "gsed", "perl") and any(IN_PLACE.match(a) and not NOT_IN_PLACE.match(a)
                                                     or (name != "perl" and a.startswith("-I")) for a in args):
            targets += [(at(a), False) for a in plain]
    return targets


def same(path):
    """A folder path in the form two spellings of it share: symlinks resolved, case folded on Windows."""
    return os.path.normcase(os.path.realpath(path))


def writes_handover(d):
    """Does this session write a handover right now? Reading or copying one out does not count."""
    folder = same(handover_dir())
    cwd = d.get("cwd") if isinstance(d.get("cwd"), str) else ""

    def counts(p, is_dest=False):
        p = re.sub(r"^\$(HOME|\{HOME\})(?=/|$)", lambda _: HOME, str(p))
        p = os.path.expanduser(p)
        if cwd and not os.path.isabs(p):
            p = os.path.join(cwd, p)
        full = os.path.abspath(p)
        if full.endswith(".md"):  # handovers live directly in the folder, as `baton.py list` sees them
            return same(os.path.dirname(full)) == folder
        return is_dest and same(full) == folder

    calls = d.get("tool_calls")
    for c in calls if isinstance(calls, list) else []:
        if not isinstance(c, dict) or not isinstance(c.get("tool_input"), dict):
            continue
        tool, args = c.get("tool_name"), c["tool_input"]
        if tool in ("Write", "Edit", "MultiEdit"):
            p = args.get("file_path") or ""
            if str(p).endswith(".md") and counts(p):
                return True
        elif tool == "Bash":
            try:
                if any(counts(p, dest) for p, dest in shell_targets(str(args.get("command") or ""))):
                    return True
            except Exception:
                continue
    return False


def sweep(folder):
    for f in os.scandir(folder):  # files of sessions that have rested for 14 days
        try:
            if f.is_file(follow_symlinks=False) and f.name.endswith((".json", ".tmp", ".learn")) \
                    and time.time() - f.stat().st_mtime > 14 * 86400:
                os.remove(f.path)
        except OSError:
            pass


def number(x):
    """A counter from the state file; anything odd counts as 0."""
    return x if isinstance(x, int) and not isinstance(x, bool) else 0


def message(stage, value, limit, grown=0):
    t = TEXT["de" if chosen_german() else "en"]  # for Claude: English unless German was chosen

    def num(x):
        return f"{round(x, -3):,}".replace(",", t["sep"])
    if value >= limit:
        state = t["over"].format(n=num(value))
    else:
        state = t["state"].format(n=num(value), limit=num(limit)) + (t["guess"] if limit_is_default() else "")
    close = t["close_guess"] if limit_is_default() else t["close"]
    return t[str(stage)].format(state=state, rule=t["rule"], grown=num(grown), close=close)


def guess_note():
    """Once per machine, while the limit is a guess: tell the user, not only Claude."""
    learned = read_json(learned_file(), {})
    if not limit_is_default() or learned.get("told_guess"):
        return None
    write_json(learned_file(), {**learned, "told_guess": True})
    return user_message("guess")


def learn_pending(d):
    """The first call after an automatic compaction learns from its boundary line, which Claude Code
    writes only after the SessionStart hook (resume.py leaves the note). Returns the verdict or None."""
    session = d.get("session_id")
    if not isinstance(session, str) or not session:
        return None
    note = pending_learn_file(session)
    if not os.path.isfile(note):
        return None
    pending = read_json(note, {})
    path = pending.get("transcript") or d.get("transcript_path")
    verdict = learn(path, start=pending.get("offset") or 0, final=True)
    if verdict is not None or time.time() - os.path.getmtime(note) > 3600:
        os.remove(note)  # learned once; an unreadable transcript is tried again for an hour
    return verdict


def health_results(d, stats):
    """What this hook call tells about Claude Code (health.py): {check: True | False | None}."""
    event, session, path = d.get("hook_event_name"), d.get("session_id"), d.get("transcript_path")
    if event not in ("UserPromptSubmit", "PostToolBatch"):
        return {}  # not a call baton registered for: no verdict
    out = {"hook.prompt": isinstance(session, str) and bool(session) and isinstance(path, str) and bool(path)}
    if event == "PostToolBatch":
        calls = d.get("tool_calls")
        out["hook.tool_calls"] = isinstance(calls, list) and all(
            isinstance(c, dict) and isinstance(c.get("tool_name"), str) and isinstance(c.get("tool_input"), dict)
            for c in calls) if calls != [] else None
        # tools just ran, so Claude's answer that called them must be in the transcript
        out["transcript.answers"] = True if stats.get("answers") else "quiet"
    elif stats.get("answers"):
        out["transcript.answers"] = True
    out["transcript.usage"] = health.usage_verdict(stats.get("newest") or [])
    if stats.get("compact") is not None:
        out["transcript.compact"] = stats["compact"]
    if isinstance(path, str) and path and os.path.isfile(os.path.expanduser(path)):
        # <account folder>/projects/<project>/<session>.jsonl, the layout search and session rely on
        parts = os.path.realpath(os.path.expanduser(path)).replace("\\", "/").split("/")
        out["accounts"] = len(parts) >= 3 and parts[-3] == "projects"
    return out


def main():
    utf8_stdio()
    d = json.loads(sys.stdin.buffer.read())
    if not isinstance(d, dict) or d.get("agent_id"):  # a helper agent: never remind, never touch the main chat's state
        return
    stats = {}
    try:
        stats["compact"] = learn_pending(d)
    except Exception:
        pass
    try:
        out = remind(d, stats)
    except Exception:
        out = None
    if (os.environ.get("CLAUDE_CODE_ENTRYPOINT") or "").startswith("sdk"):
        note = None  # claude -p and SDK runs: nobody reads the line
    else:
        try:
            event = d.get("hook_event_name") if isinstance(d.get("hook_event_name"), str) else ""
            health.record(event, health_results(d, stats), health.cc_version() or stats.get("version", "")
                          or health.transcript_version(d.get("transcript_path")))
            note = health.notice()
        except Exception:
            note = None
    if note:
        out = dict(out or {})
        out["systemMessage"] = f"{out['systemMessage']}\n{note}" if out.get("systemMessage") else note
    if out:
        print(json.dumps(out, ensure_ascii=False))


def remind(d, stats):
    """The reminder for Claude as hook output, or None."""
    event, session, path = d.get("hook_event_name"), d.get("session_id"), d.get("transcript_path")
    if event not in ("UserPromptSubmit", "PostToolBatch") or not isinstance(session, str) or not session \
            or not isinstance(path, str) or not path:
        return None
    value, entry = context_tokens(os.path.expanduser(path), stats)
    # claude -p and SDK runs have nobody who needs a handover
    if value is None or any((x or "").startswith("sdk") for x in (entry, os.environ.get("CLAUDE_CODE_ENTRYPOINT"))):
        return None
    limit = compact_limit()
    file = os.path.join(state_dir(), os.path.basename(session) + ".json")
    state = read_json(file, {})
    writes = writes_handover(d)
    if value < limit * REARM:
        if writes:  # an early handover counts too
            write_json(file, {"stage": 0, "handover": int(time.time()), "at": value})
        elif state.get("handover") and value >= number(state.get("at")):
            if not number(state.get("at")):
                write_json(file, {**state, "at": value})  # marked by `baton.py check` or `mark`
        elif os.path.exists(file):  # a new filling phase starts: compacted, or no handover yet
            os.remove(file)
        return None
    make_dir(state_dir())
    stage = 2 if value >= limit * SECOND else 1 if value >= limit * FIRST else 0
    prompt = d.get("prompt")
    if isinstance(prompt, str) and SLASH_WRITE.match(prompt.strip()):  # the handover is on its way: quiet
        write_json(file, {**state, "quiet_until": int(value + limit * QUIET_AFTER_SLASH)})  # for this turn
        return None
    if writes:  # every own write renews the mark
        sweep(state_dir())
        write_json(file, {"stage": number(state.get("stage")), "handover": int(time.time()), "at": value})
        return None
    if state.get("handover") and not number(state.get("at")):
        state["at"] = value  # marked by `baton.py check` or `mark`, which cannot see the token count
        write_json(file, state)
    if limit_is_default() and value >= limit or value < number(state.get("quiet_until")):
        return  # past the guessed point (the real window is bigger), or /baton was just typed
    if state.get("handover"):
        told = 1 if state.get("stale_told") is True else number(state.get("stale_told"))
        level = 2 if value >= limit * SECOND and value >= number(state.get("stale_at")) + limit * STALE_GAP else 1
        if value < state["at"] + limit * EXPIRE or level <= told:
            return None
        write_json(file, {**state, "stale_told": level, "stale_at": value})  # remember first, then speak
        text = message("stale", value, limit, grown=value - state["at"])
    else:
        if stage <= number(state.get("stage")):
            return None
        sweep(state_dir())
        write_json(file, {"stage": stage, "tokens": value, "time": int(time.time())})  # remember first, then speak
        text = message(stage, value, limit)
    out = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}
    note = guess_note() if not state.get("handover") else None
    if note:
        out["systemMessage"] = note
    return out


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
