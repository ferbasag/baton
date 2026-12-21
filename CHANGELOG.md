# Changelog

## 0.2.5 (2026-12-21)

- The note after `/clear` reads "To pick it up here, send any message, even just a dot." It used to read "Send any message, a dot is enough, and this chat picks it up", where "it" could refer to the message instead of the handover.

## 0.2.4 (2026-12-21)

- Learning the compaction point works in real use. Claude Code writes the compaction mark only after the SessionStart hook, so baton now notes the transcript's size there and learns from what follows at the next prompt or tool call; a mark of an earlier compaction in the same chat no longer counts. Before, it never learned and `/baton doctor` could report `transcript.compact` as broken.
- Every Python call passes `-B`, so nothing is written into the plugin folder.
- The manifest names the homepage and the repository.
- README rewritten without the demo GIF: a table of what changes, the steps of a handover with a sample file, settings and limits checked against the code.

## 0.2.3 (2026-12-21)

- `take` writes only the bytes of the Status line and names the chat; two chats taking the same handover at once get one yes and one no.
- `close` refuses a handover another chat has taken, unless you pass `--force`.
- `take` and `close` on a missing or closed file say so and point to `list`, not to `--force`.
- `new` gives a free name, creates the folder and keeps Turkish and decomposed letters whole; `tidy` never overwrites a file in `old/`.
- `~/.baton` is created readable only by you (0700). `context` says when a mark has expired.
- `check` names the secret form it refuses, knows SendGrid, Notion, Discord and `mysql -p` passwords, asks for a look at a PIN or password with the value right after it, and no longer refuses `sk-` in folder names or "basic" in prose.
- `check` limits a handover to 16,000 characters and a line to 2,000; a path with a space counts as one path.
- Rules saved as UTF-16 are read correctly. The plugin has an icon.
- README: `list`, the status file Claude updates, the search on resume, the limits of the mark and the variables baton relies on now match the code. The demo GIF shows four steps.

## 0.2.2 (2026-12-21)

- Self-check against Claude Code updates: `/baton doctor` checks every field and format baton relies on, and the hooks say once per Claude Code version when one has changed.
- README: what baton does on your machine, why to use it, a demo GIF; `SECURITY.md` and issue templates.

## 0.2.1 (2026-12-21)

Fixes from a test round with twelve blind testers:

- After `/clear` the new chat says so when the marked handover is gone or another chat has taken it.
- `check` handles marker paths, PEM headers, URL routes and paths that do not exist yet.
- The reminder keeps early handovers in mind and learns the real compaction point.
- `search` finds only what was said in the chat.
- Project files are changed only after asking; handovers from other folders are marked.

## 0.2.0 (2026-12-21)

- baton speaks 17 languages. The locale changes only the messages.

## 0.1.0 (2026-12-20)

- First version: handovers with a start sentence, a reminder before automatic compaction, pick-up after `/clear`, search over old chats of all accounts.
