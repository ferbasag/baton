---
name: baton
description: Hands a long chat over to a fresh one without loss, in any account, and picks it up there. Use when a hook says the context is filling up, when a big topic in a long chat is done or the topic changes, when the user wants a new chat or another account, at the start of a chat on "go on", "where were we", "I lost the chat" or a handover path, and when baton says that Claude Code changed something it relies on. Not for short chats, single questions or "go on" in the middle of running work.
argument-hint: "[write | resume [FILE] | list | search TEXT | doctor]"
allowed-tools: Bash(python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/*), Bash(python -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/*)
---

# baton: carry on in a fresh chat without loss

Request: `$ARGUMENTS`

A fresh chat starts small; a compacted one carries everything that was ever discarded and loses
details at random. Only the user can open the new chat, you prepare it. Answer in the user's
language, the handover too. Every message of yours that comes from this skill starts with 🤝.

Scripts: `python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/baton.py" <command>` (where only `python`
exists, use `python -I -B`). Below, `baton.py` means exactly that call.

## Now

!`python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/baton.py" context || python -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/baton.py" context || echo "(baton context unavailable)"`

The user's rules above take precedence over this file wherever they say something else.

Request empty or `write`: Write, Check, Moving. `resume [FILE]`: Resume. `list` or `search TEXT`:
run that command and report the result in a few lines. `doctor`: run `baton.py doctor` and say in a
few lines which checks are broken and what the user loses by it (the third column); if all are ok,
say so in one line. For broken ones, suggest an issue with the doctor output on the repository
(https://github.com/ferbasag/baton/issues), and never change Claude Code's files to work around it.

## When
- Finish the running step first, then hand over. A hook reminder interrupts nothing.
- Wait for your own helper agents and background runs: they may end with the chat.
- Never as a helper agent and never in `claude -p`: there is no chat the user would continue.
- Offer the move once, do not push. If work goes on here, update the same file after the next
  finished step so the start sentence stays valid, and run `baton.py check` on it again. Before
  updating, read its Status: if it says taken, another chat took over. Then do not overwrite it,
  tell the user.

## One truth
The handover holds only what is written nowhere else.

| Case | Where the state goes |
|---|---|
| The project has a status file: one named for it (`STATUS.md`, `HANDOVER.md`) or one the user's rules name | replace what is outdated there, do not append on top; the handover points to it |
| Only a README or another file the project shares | ask before changing it; without a yes, everything in the handover |
| No status file | everything in the handover; do not create a new status file |

Several topics in the chat: the handover is for what goes on. Resting topics get one line each,
with their status file, under Open. Private matters stay in the handover, never in shared folders.

## Write
1. `baton.py new TOPIC` gives the file name with date and time. Anything still needed from
   temporary folders goes beside the handover or, after asking, into the project.
2. Update the status file, then write the handover from this template, at most 60 lines. Whole
   sentences even if the chat runs in a terse style: the new chat knows no shorthand from here.
   Leave out empty sections. Headings in the user's language; only `Status:` stays as it is, followed
   by the status word. Never write a secret's value, not even for a moment: the folder may sync at
   once. Name where it is kept.

```
# Handover: TOPIC
Status: open
As of: DATE, TIME, ACCOUNT (from "Now" above)
Folder: `PATH` (the project folder this chat works in)
Status file: `PATH` (wins on conflict) or none
Old chat: `PATH.jsonl` (from `baton.py session`; search it only for specifics)

## Goal
One or two sentences, the user's own words where they matter. Limits: what nobody may touch.
## Valid
- `PATH` or address, version: accepted | checked (how) | only built
## Decided
- What, when, why. Changed numbers and names: "was X, now Y".
## Discarded
- What and why.
## Still running
- What, where (another chat: its id and folder), on which version, how to tell it ended.
## How to
- Commands to start, test, publish, with full paths, as a code block. Traps that cost time here.
## Open
- Questions for the user, unchecked assumptions.
## Next step
1. Can be done at once. Plus what is finished already and must not be rebuilt.
```

## Check before you report
- `baton.py check FILE` must print ok: at most 60 lines and 16,000 characters, a Status line, every
  absolute path in inline backticks (starting with `/` or `~/`) exists, no known token form (`ghp_`, `sk-`, `curl -u
  user:pass` and the like). Line numbers such as `file.py:12` and globs are fine; relative and
  Windows paths are not checked, nor absolute ones whose first folder does not exist here
  (routes, other machines), and neither are paths inside code blocks: check those by eye. Paths on other machines go without backticks, and
  so do paths that do not exist yet or no longer exist, marked in words: "done when ~/app/dist/
  exists (not there yet)", "~/old.txt (deleted)". Keep the fact, change only the backticks.
- A secret is named only by where it is kept. For each `LOOK line N` that check prints, read the
  line: a password, key or token itself is replaced by where it is kept, then check again; a
  hint, a variable name or a count stays.
- Every number looked up in its source now, not from memory; otherwise "(not checked)".
- "Accepted" only after a clear yes from the user. "all good???" is a question.
- Could someone without this chat do the next step?

## Moving to a fresh chat
Report in at most four lines, the first starting with 🤝. Then ask with AskUserQuestion whether
to continue in a fresh chat in this window, options `Yes: /clear, then send "go on"`
(recommended) and `No, go on here`.
- On yes: `baton.py mark FILE`. Only if it prints `marked`, say: type `/clear`; the new chat then
  waits until you send any message, such as "go on". Otherwise give only the start sentence to
  paste.
- On "go on here": no mark. If a mark exists, `baton.py unmark`.
- In another window or account, the user pastes the start sentence that "Now" gives, with the
  handover's path for FILE.
- The mark holds for 6 hours and is used once; a restart of Claude Code or `/resume` drops it.
  When the topic ends here, `baton.py unmark`.

## Resume
1. Without a path: `baton.py list`. Exactly one open handover fits what was said: take it and name
   it. One that `list` marks as from another folder only after asking: the folder is shared by
   all projects. Several: offer at most four. None: the project's status file, then `baton.py search TEXT`
   over the chats of every account, and name `claude --resume ID` with the account it is in.
2. At once `baton.py take FILE`. If it refuses because the handover is already taken, ask whether
   the other chat still works on it: two chats on the same files overwrite each other.
3. Read the status file.
4. Check whether Valid is still true and what became of Still running. Reality beats the
   handover: name every difference.
5. Say in at most four lines where things stand, then start the next step unless it waits for
   the user's go. Do not suggest discarded ideas again.

## Clean up
When writing, close the predecessor of the same topic: `baton.py close OLD superseded`; a finished
topic: `baton.py close FILE done`. If close refuses because another chat took the handover, ask the
user before `--force`. `baton.py tidy` moves closed handovers older than 30 days to
`old/` (or the folder in the setting `archive`); nothing is deleted. Do not silently take
handovers open for more than 14 days: ask.

## Pitfalls
- A mark set without the user's yes binds the next /clear of the window to this handover.
- `/clear` keeps the window's `CLAUDE_PID`; a new window or account has another one. There only
  the pasted start sentence works.
- A handover that says taken may belong to a chat that still runs. Never `--force` without asking.
- Old chats of other accounts live in their own folder; `baton.py search` looks in all of them.
- Times come from the machine (`baton.py new` and `take`), never from memory.
