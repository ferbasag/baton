<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/logo-dark.svg">
    <img alt="baton" src="assets/brand/logo-light.svg">
  </picture>
</p>

<p align="center">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-8a3006?style=for-the-badge">
  <img alt="Version 0.2.5" src="https://img.shields.io/badge/version-0.2.5-e2520c?style=for-the-badge">
  <img alt="Built for Claude Code" src="https://img.shields.io/badge/built_for-Claude_Code-D97757?style=for-the-badge&logo=claude&logoColor=white">
  <img alt="Runs on macOS, Linux and Windows" src="https://img.shields.io/badge/runs_on-macOS_%7C_Linux_%7C_Windows-8a3006?style=for-the-badge">
  <img alt="Dependencies: none" src="https://img.shields.io/badge/dependencies-none-e2520c?style=for-the-badge">
</p>

**Hand a long chat over to a fresh one and keep what matters.**

When a Claude Code chat fills up, Claude Code compacts it on its own: it replaces the chat with a summary and goes on from there. Summaries lose things, such as a decision, a rejected approach or the reason behind either. baton is a Claude Code plugin that has Claude write a short, checked handover before that happens, so a fresh chat picks up where you left off.

| Claude Code without baton | Claude Code with baton |
|---|---|
| The chat fills up and Claude Code compacts it on its own, often in the middle of a task. You notice when Claude asks again about something you settled an hour ago. | A hook reminds Claude before compaction. Claude finishes the current step and writes a handover first. |
| The summary is written inside the full chat, and nothing checks what it kept. The port you agreed on or the approach you dropped may be gone. | The handover follows a fixed template: goal, what is valid, decided, discarded, still running, how to start and test, open questions and the next step. A script checks its length, its paths and for secrets before Claude reports it. |
| A fresh chat starts blank, and you explain the task again. | You type `/clear` and send any message. The new chat reads the handover and goes on with the next step. |
| What one chat knew stays in that chat. Another chat or account starts without it. | The handover is a file. Any other chat picks it up with `/baton resume`, or, where baton is not installed, with the start sentence `Read ~/.baton/handovers/….md and continue there.` |
| Shortly before compaction every request carries the whole long chat. | The fresh chat starts with one page of notes. |

## How a handover goes

1. **The chat fills up.** Shortly before automatic compaction a hook reminds Claude. Claude finishes the current step, writes the handover and checks it.
2. **Claude reports and asks whether to move on.** The question comes as Claude Code's choice dialog:
   ```
   🤝 Handover "coupon checkout" is saved and checked.
   Continue in a fresh chat in this window?
     1. Yes: /clear, then send "go on" (Recommended)
     2. No, go on here
   ```
3. **You say yes and type `/clear`.** baton greets the fresh chat:
   ```
   🤝 baton: handover ready. To pick it up here, send any message, even just a dot. (~/.baton/handovers/2026-12-21-1430-coupon-checkout.md)
   ```
4. **You send any message.** The new chat takes the handover, checks what is still true and goes on with the next step.

If you say no, work goes on in the same chat and Claude updates the handover after the next finished step.

A handover is one short Markdown file. Shortened example:

```markdown
# Handover: coupon checkout
Status: open
As of: 2026-12-21, 14:30, work
Folder: `~/code/shop`
Status file: `~/code/shop/STATUS.md` (wins on conflict)

## Goal
Coupons at checkout, one per order. Do not touch the payment module.
## Decided
- Codes are case-insensitive (14:05, support asked for it).
## Discarded
- Validating coupons in the browser: the rules must stay on the server.
## How to
    npm test -- checkout
## Next step
1. Show the error message for an expired code. The validation itself is done and tested.
```

## Why not just …

- **`/compact`?** It summarizes at a moment you choose, and you can tell it what to focus on. The summary is still written inside the full chat, nothing checks it and it stays in that chat. A handover is a checked file that any chat or account can pick up.
- **`/resume`?** It reopens the old chat with its whole history. The chat is as full as before, and the next compaction is close.
- **`CLAUDE.md` or memory?** They hold what is true in every chat: conventions, commands, preferences. The state of one task, what is half done and what you decided this morning, does not belong there. It would load into every chat in the folder.
- **Your own notes?** They work if you write them before compaction. baton reminds Claude in time, and Claude writes them.

## Install

Run in Claude Code:

```
/plugin marketplace add ferbasag/baton
/plugin install baton@baton
```

Then run `/reload-plugins` or restart Claude Code. baton needs Python 3.8 or newer (`python3 --version`, on Windows `python --version`) and nothing else. To see that it works, run `/baton doctor`: no check should say BROKEN. "not seen yet" is normal until Claude Code has done that part once, for example the first automatic compaction.

## Use

| Type or say | You get |
|---|---|
| nothing | The hooks work in the background. Claude offers a handover when the chat fills up or a big topic is done. |
| `/baton` | A checked handover of this chat and the offer to continue in a fresh chat in this window. For any other window or account, paste the start sentence Claude gives you. |
| `/baton resume [FILE]` or "where were we" in a new chat | Claude takes the open handover that fits, or FILE, and goes on. If several fit, it asks which one; if none fits, it searches your recent chats. |
| `/baton list` | Every handover with its status, newest first; those from another project folder are marked. |
| `/baton search TEXT` | Chats from the last 30 days in all your accounts where you or Claude said TEXT, not counting tool output or loaded instructions. You get the 10 newest with their first message and the id for `claude --resume`, and the total if there are more. |
| `/baton doctor` | Whether Claude Code still gives baton what it relies on, check by check (see [When Claude Code updates](#when-claude-code-updates)). |

All accounts means `~/.claude`, every `~/.claude-*` folder with a `projects/` folder and the folder in `CLAUDE_CONFIG_DIR`.

## What it does

Everything baton says starts with 🤝.

- **Writes a short handover.** At most 60 lines in complete sentences, in the shape of the example above; empty sections are left out. It holds only what is written nowhere else, and it names the old chat's transcript so the new chat can look up details.
- **Keeps one source of truth.** If your project has a status file (`STATUS.md`, `HANDOVER.md` or one named in [your own rules](#your-own-rules)), Claude updates it and the handover points to it. Claude asks before changing a README or any other shared file and never creates a status file.
- **Checks it before reporting.** A script refuses a handover that is longer than 60 lines, 16,000 characters or 2,000 characters in one line, lacks its `Status:` line, names a local path that does not exist or contains a known secret format such as a `ghp_` or `sk-` key. If it refuses, it names what it found.
- **Reminds Claude in time.** The compaction point is the token count at which Claude Code compacts. A hook reads how full the chat is and, until there is a handover, reminds Claude at 82% and again at 93% of that point: finish the current step, then hand over. After a handover it stays quiet until the chat has grown by 11% of the compaction point, then tells Claude that the handover is outdated, and once more near compaction if the chat keeps growing. Helper agents and `claude -p` runs get no reminder.
- **Picks up after `/clear`.** baton marks the window only when you agree to move on. After `/clear` your first message starts the pick-up, unless it asks for something else; then the handover stays open for later. If the handover is gone or another chat has taken it in the meantime, the new chat says so.
- **One chat per handover.** Taking a handover sets its status to taken, with time, account and chat. If two chats take the same one at once, only one succeeds, and Claude asks you before it overrides another chat's claim. Handovers for all projects live in one folder and each names its project folder; Claude takes one from another folder only after asking.

## What it does on your machine

baton is a few Python scripts that use only the standard library. It installs no packages, starts no other programs, makes no network calls and sends no telemetry.

- **Reads with every message:** the end of the current chat's transcript, for the token count (see [How it works](#how-it-works)).
- **Writes:** baton's scripts write only in `~/.baton` (`BATON_HOME` overrides it), which on macOS and Linux is created readable only by you: the window marks, the reminder state, the compaction point it learned (`learned.json`) and the self-check record (`health.json`, `health-told/`). In the handover folder they change only the status line of a handover, leave a short-lived lock file beside it while they do and move closed handovers to the archive folder. Claude writes each handover with its usual file tools and updates your project's status file if there is one. You write `config.json` and `rules.md` yourself.
- **Deletes:** only its own marks and state files. Handovers are never deleted; tidying only moves them.
- **Reads for the self-check:** the end of the newest transcripts of the current account, at chat start after installing and after each update of Claude Code until they contain responses from the new version, and when you run `/baton doctor`. It only counts what it finds there; nothing is kept or shown.
- **Reads on request:** `/baton search` reads the chat logs of all your Claude Code accounts on this machine, and so does `/baton resume` when no handover fits. What it finds goes into the chat, and so to your model provider like anything else you say there.

You can check this yourself, in a clone of this repo or in the installed copy under `~/.claude/plugins/cache/baton/baton/<version>/`:

```
grep -rnE '\b(subprocess|socket|urllib|http\.client|requests|ftplib|smtplib)\b|os\.(system|popen|exec|spawn)' scripts/
```

It prints nothing. To report a security problem, see [SECURITY.md](SECURITY.md).

## Settings

`~/.baton/config.json`, every key optional:

| Key | Default | Meaning |
|---|---|---|
| `folder` | `~/.baton/handovers` | Where handovers live; an absolute path or one starting with `~/`. It may be a synced folder: the window marks stay in `~/.baton`. |
| `lang` | your locale (not on Windows), else `en` | Language of baton's messages (see [Works in your language](#works-in-your-language)). With `de`, the status words and dates it writes into handovers are German too. |
| `window` | `200000` | Context window of the model you use most. |
| `compact_at` | 83% of `window` | Tokens at which automatic compaction fires for you, the compaction point. |
| `archive` | `old` | Subfolder that closed handovers move to once they are 30 days old, when you ask Claude to tidy up. |

`window` and `compact_at` below 10,000 are ignored. If you set neither, baton learns the compaction point from your automatic compactions: Claude Code notes the token count in the transcript, baton keeps the newest in `~/.baton/learned.json`. Until the first one the limit is a guess for a 200,000-token window. The reminders say so and you get a one-time note. Once a chat passes that point without compaction, baton stays quiet, because your window is evidently bigger. If you switch between models with different windows, set `window` or `compact_at`.

## Your own rules

Put rules that are yours alone in `~/.baton/rules.md`, in your own language: which status files your projects use, what must never go into a shared folder, what your accounts are called, what to log at the end of a session. baton shows Claude the first 8,000 characters whenever the skill runs and tells it to read the rest. Your rules take precedence over the skill.

## Works in your language

Claude writes handovers and talks to you in whatever language you use. The few fixed messages that baton prints itself, such as the one after `/clear`, come in 17 languages:

🌐 English · Čeština · Deutsch · Español · Français · Magyar · Italiano · 日本語 · 한국어 · Nederlands · Polski · Português (Brasil) · Русский · Türkçe · Українська · 简体中文 · 繁體中文

Set them with `lang`: `en`, `cs`, `de`, `es`, `fr`, `hu`, `it`, `ja`, `ko`, `nl`, `pl`, `pt-BR`, `ru`, `tr`, `uk`, `zh-Hans`, `zh-Hant` (`de_DE`, `zh_TW` and the like work too). Without it baton reads your locale (`LANGUAGE`, `LC_ALL`, `LC_MESSAGES` or `LANG`). Windows usually sets none of these, so set `lang` there. English and German are written by hand, the other 15 are machine translations: corrections from native speakers are welcome in `scripts/messages.py`.

## Limits

- **The check is a safety net.** It knows common secret formats; a secret in an unusual form gets through. Lines where a value follows a word like password or token are flagged for Claude to review, since only a reader can tell a value from a hint. Only paths in inline code that start with `~/` or `/folder/` are checked, and only if their first folder exists on this machine, so URL routes, relative paths, Windows paths and code blocks are left alone.
- **Pick-up after `/clear` needs the same window.** The mark is used once, expires after 6 hours and is dropped by a restart of Claude Code or by `/resume`. It relies on `CLAUDE_PID`, the process id Claude Code gives its hooks; where that is missing, there is no mark and you paste the start sentence into the new chat instead.
- **Reminders are advice to Claude.** They do not stop the chat. Claude writes the handover at the next stopping point; this works only as well as your model follows instructions.

## When Claude Code updates

baton relies on things a Claude Code update may change: the fields its hooks receive, the transcript format (token counts, compaction marks) and the variable `CLAUDE_PID`. It also reads `CLAUDE_CODE_SESSION_ID` to know which chat it runs in and `CLAUDE_CODE_ENTRYPOINT` (undocumented) to stay quiet in `claude -p` runs. If one of them changes, baton does not crash; it falls silent: no reminder, no pick-up after `/clear`. So it checks them while it works. Each hook looks at the fields it uses anyway, and after an update the next chat start runs the remaining checks as soon as the transcripts contain responses from the new version. If something breaks, you get one line saying what, once per version, and `/baton doctor` lists every check. CI runs the tests on macOS, Linux and Windows, and I use baton every day on macOS, so I notice early when an update breaks something.

Last tested with Claude Code 2.1.353. If baton stopped working after an update, please [open an issue](https://github.com/ferbasag/baton/issues/new?template=stopped-after-update.md) with the output of `/baton doctor`.

## How it works

- **The skill** (`skills/baton/SKILL.md`) tells Claude when to hand over and gives it the template, the checks and the steps for moving and resuming.
- **A `UserPromptSubmit` and `PostToolBatch` hook** (`scripts/reminder.py`) reads the token count of the last answer from the end of the transcript, fast even on files hundreds of MB in size, and gives Claude the reminders. After an automatic compaction its first call learns the token count the compaction fired at.
- **A `SessionStart` hook** (`scripts/resume.py`) hands the marked handover to the new chat after `/clear`, drops the window's mark on a restart or `/resume` and removes marks of other windows after 7 days. After an automatic compaction it notes the transcript's size, so `reminder.py` reads only the compaction mark that follows.
- **The commands the skill calls** are in `scripts/baton.py`: `new`, `check`, `mark`, `unmark`, `take`, `close`, `list`, `session`, `search`, `tidy`, `context` and `doctor`. `scripts/health.py` holds the self-check, `scripts/common.py` what the scripts share and `scripts/messages.py` baton's messages in all 17 languages.

**Speed and context cost.** Measured in December 2026 with `tests/timing.py` on a Mac with an Apple M3 Max and Python 3.14: each hook started as its own process the way Claude Code starts it, so Python's start counts, median of 50 runs, on made-up transcripts of 6 MB and 324 MB (the last line 24 MB, the longest seen in real use). Tokens were counted with Anthropic's token counting API for Claude Opus 5.5.

| Case | Time | Characters | Tokens |
|---|---|---|---|
| Python start alone, for comparison | about 15 ms | | |
| Each hook run, with either transcript | 20 to 40 ms | | |
| Skill description in the skill list | | 490 | about 150 |
| A normal message | | 0 | 0 |
| A chat start | | 0 | 0 |
| Reminder at 82% and at 93% of the compaction point, only until there is a handover | | 305 to 505 | about 100 to 165 |
| Note that the handover is outdated, at most two after a handover | | 282 each | about 95 each |
| Sentence for the new chat after `/clear` | | about 230 | about 85 |

## Tests

```
python3 -m pytest tests
```

The tests need pytest (`python3 -m pip install pytest`; on Windows `python` instead of `python3`), or run them without installing anything with `uv run --with pytest python -m pytest tests`. They start the hooks and scripts as Claude Code would, with made-up transcripts in a temporary folder.

To measure the hooks' speed and context cost on your own machine (about a minute, needs about 350 MB of free disk space for a while):

```
python3 tests/timing.py
```

`--show` also prints every text baton adds to the context, `--runs 20` is faster.

## Uninstall

```
/plugin uninstall baton@baton
/plugin marketplace remove baton
```

Your handovers and settings stay in `~/.baton`; delete the folder if you want them gone.

## See also

**[signpost](https://github.com/ferbasag/signpost)** offers the right one of your skills at the moments that matter and shows every open Claude Code window at a glance. If both are installed and baton is enabled, signpost leaves its own "chat is getting big" note to baton, so you get one reminder, not two.

## License

MIT (see `LICENSE`), except `assets/brand/pixel_glyphs.py`: glyph bitmaps derived from the font Press Start 2P by CodeMan38, under the SIL Open Font License 1.1 (see `assets/brand/OFL.txt`). The logo, icon SVGs and `.claude-plugin/icon.png` drawn with them are not bound by the OFL.
