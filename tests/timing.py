"""How long baton's hooks take and how much they add to Claude's context.

Run from the repository folder:

    python3 tests/timing.py             # 50 runs per hook, transcripts of about 6 MB and 324 MB
    python3 tests/timing.py --runs 20   # faster, a little less exact
    python3 tests/timing.py --show      # also print every text baton adds to the context

On Windows use `python` instead of `python3`. Needs about 350 MB of free disk space for a minute.

Each hook is started the way Claude Code starts it: its own process with `-I -B`, so Python's
start is part of the time. Everything happens in a throwaway folder with its own HOME and
BATON_HOME and made-up transcripts; your ~/.baton and your chats are never read or touched.
The script prints medians (after 3 warm-up runs that are not counted) and the longest run.

The context part runs the hooks at the points where they speak and counts the characters of
what they hand to Claude. Tokens are not counted here, since that needs the network: paste the
texts from --show into Anthropic's token counting API (messages/count_tokens) for that.
pytest does not collect this file; it is a measurement, not a test.
"""
import argparse
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
WARMUP = 3
COMPACT_AT = 365_000  # a known compaction point, so reminders need no guess
HANDOVER = "2026-12-21-1100-topic.md"
clock = [0]


def stamp():
    clock[0] += 1
    return f"2026-12-16T10:{clock[0] // 60 % 60:02d}:{clock[0] % 60:02d}.000Z"


def user(text):
    return {"type": "user", "isSidechain": False, "timestamp": stamp(), "entrypoint": "cli",
            "message": {"role": "user", "content": text}}


def answer(tokens):
    return {"type": "assistant", "isSidechain": False, "timestamp": stamp(), "entrypoint": "cli",
            "message": {"model": "m", "content": [],
                        "usage": {"input_tokens": 2, "cache_read_input_tokens": tokens - 1002,
                                  "cache_creation_input_tokens": 1000, "output_tokens": 77}}}


def line(entry):
    return (json.dumps(entry, separators=(",", ":")) + "\n").encode()


class World:
    """A throwaway home: baton home with config and handover folder, one transcript."""

    def __init__(self, config):
        self.tmp = tempfile.mkdtemp(prefix="baton-timing-")
        self.home = os.path.join(self.tmp, ".baton")  # where baton keeps its files by default
        self.folder = os.path.join(self.home, "handovers")
        os.makedirs(self.folder)
        with open(os.path.join(self.home, "config.json"), "w") as f:
            json.dump(config, f)
        projects = os.path.join(self.tmp, ".claude", "projects", "p")
        os.makedirs(projects)
        self.transcript = os.path.join(projects, "session.jsonl")
        open(self.transcript, "wb").close()
        self.env = {"HOME": self.tmp, "USERPROFILE": self.tmp, "PATH": os.environ.get("PATH", ""),
                    "BATON_HOME": self.home, "CLAUDE_PID": "424242", "CLAUDE_CODE_ENTRYPOINT": "cli",
                    **{k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}}  # Windows needs it

    def fill(self, size_mb, last_line_mb, tokens):
        """About size_mb of turns, then an answer with `tokens` and a last line of last_line_mb."""
        block = (line(user("a" * 3000)) + line(answer(150_000))) * 200
        with open(self.transcript, "wb") as f:
            while f.tell() < size_mb * 1e6:
                f.write(block)
            f.write(line(answer(tokens)))
            f.write(line(user("a" * int(last_line_mb * 1e6))))

    def add(self, *entries):
        with open(self.transcript, "ab") as f:
            for e in entries:
                f.write(line(e))

    def call(self, script, data):
        r = subprocess.run([sys.executable, "-I", "-B", os.path.join(SCRIPTS, script)],
                           input=json.dumps(data).encode(), capture_output=True, env=self.env, timeout=60)
        if r.returncode or r.stderr:
            sys.exit(f"{script} failed: {r.stderr.decode(errors='replace')[:500]}")
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def event(self, name, **more):
        d = {"session_id": "s1", "transcript_path": self.transcript, "cwd": self.tmp, "hook_event_name": name}
        if name == "UserPromptSubmit":
            d["prompt"] = "go on"
        d.update(more)
        return d

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def machine():
    if platform.system() == "Darwin":
        try:
            chip = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout
            return f"macOS {platform.mac_ver()[0]}, {chip.strip()}"
        except OSError:
            pass
    return f"{platform.system()} {platform.release()}, {platform.machine()}"


def measure(runs, start):
    times = []
    for i in range(runs + WARMUP):
        t = time.perf_counter()
        start()
        if i >= WARMUP:  # the first runs write state and fill the file cache
            times.append(time.perf_counter() - t)
    return f"median {statistics.median(times) * 1000:4.0f} ms, longest {max(times) * 1000:4.0f} ms"


def timing(runs, big_mb):
    empty = [sys.executable, "-I", "-B", "-c", "pass"]
    print(f"  empty Python start, for comparison: {measure(runs, lambda: subprocess.run(empty))}")
    for size, last in ((6, 0.01), (big_mb, 24)):  # 24 MB: the longest transcript line seen in real use
        w = World({"compact_at": COMPACT_AT, "lang": "en"})
        try:
            w.fill(size, last, 200_000)  # below the first reminder: the usual, quiet case
            print(f"  transcript of {os.path.getsize(w.transcript) / 1e6:.0f} MB, last line {last:g} MB:")
            for name, data in (("UserPromptSubmit", w.event("UserPromptSubmit")),
                               ("PostToolBatch", w.event("PostToolBatch", tool_calls=[
                                   {"tool_name": "Read", "tool_input": {"file_path": "x"}}]))):
                print(f"    reminder.py {name:17}{measure(runs, lambda: w.call('reminder.py', data))}")
            for source in ("startup", "clear", "compact"):
                data = w.event("SessionStart", source=source)
                print(f"    resume.py   {source:17}{measure(runs, lambda: w.call('resume.py', data))}")
        finally:
            w.close()


def context(show):
    texts = []

    def note(label, text):
        texts.append((label, text))
        print(f"  {len(text):5} characters  {label}")

    with open(os.path.join(ROOT, "skills", "baton", "SKILL.md"), encoding="utf-8") as f:
        note("skill description, in Claude Code's skill list every chat",
             re.search(r"^description: (.*)$", f.read(), re.M).group(1))
    for config, label in (({"lang": "en", "compact_at": COMPACT_AT}, "compaction point known"),
                          ({"lang": "en"}, "compaction point guessed")):
        w = World(config)
        try:
            limit = config.get("compact_at", 166_000)
            w.add(user("x"), answer(int(limit * 0.5)))
            quiet = w.call("reminder.py", w.event("UserPromptSubmit"))
            note(f"a normal message ({label})", quiet.get("hookSpecificOutput", {}).get("additionalContext", ""))
            for share in (0.82, 0.93):
                w.add(user("x"), answer(int(limit * share) + 10))
                out = w.call("reminder.py", w.event("UserPromptSubmit"))
                note(f"reminder at {share:.0%} ({label})", out["hookSpecificOutput"]["additionalContext"])
        finally:
            w.close()
    w = World({"lang": "en", "compact_at": COMPACT_AT})
    try:
        handover = os.path.join(w.folder, HANDOVER)
        with open(handover, "w") as f:
            f.write("# Handover: topic\nStatus: open\n")
        w.add(user("x"), answer(int(COMPACT_AT * 0.70)))
        w.call("reminder.py", w.event("PostToolBatch", tool_calls=[
            {"tool_name": "Write", "tool_input": {"file_path": handover, "content": "x"}}]))
        for share in (0.82, 0.93):
            w.add(user("x"), answer(int(COMPACT_AT * share) + 10))
            out = w.call("reminder.py", w.event("UserPromptSubmit"))
            note(f"note that the handover is outdated, at {share:.0%}", out["hookSpecificOutput"]["additionalContext"])
        note("chat start", w.call("resume.py", w.event("SessionStart", source="startup"))
             .get("hookSpecificOutput", {}).get("additionalContext", ""))
        r = subprocess.run([sys.executable, "-I", "-B", os.path.join(SCRIPTS, "baton.py"), "mark", handover],
                           capture_output=True, env=w.env, timeout=60)
        if r.returncode:
            sys.exit(f"baton.py mark failed: {r.stderr.decode(errors='replace')[:500]}")
        out = w.call("resume.py", w.event("SessionStart", source="clear"))
        note("sentence for the new chat after /clear", out["hookSpecificOutput"]["additionalContext"])
    finally:
        w.close()
    if show:
        for label, text in texts:
            print(f"\n--- {label}\n{text}")


def main():
    p = argparse.ArgumentParser(description="Time baton's hooks and count what they add to the context.")
    p.add_argument("--runs", type=int, default=50, help="counted runs per hook (default 50)")
    p.add_argument("--big", type=int, default=300, help="size of the big transcript in MB before its 24 MB "
                                                        "last line (default 300)")
    p.add_argument("--show", action="store_true", help="print every text baton adds to the context")
    a = p.parse_args()
    print(f"Python {platform.python_version()}, {machine()}")
    print(f"\nHook runs, {a.runs} each after {WARMUP} warm-up runs, Python start included:")
    timing(a.runs, a.big)
    print("\nWhat baton adds to Claude's context:")
    context(a.show)


if __name__ == "__main__":
    main()
