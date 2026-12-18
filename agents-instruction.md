# Tasks tracking

Track substantive multi-step work in `.tasks.md` at the project root — spec:
`~/.config/herdr-app/tasks-md.md` (read it before writing the file).

When the user asks for substantive work — code, research, debugging, ops,
investigation, writing, anything that takes real steps — your FIRST action on
the request is the file: move the matching task to `## Doing` — create it if
needed — with `started:` now and `agent:` your terminal id ($HC_TERMINAL_ID).
If the request matches a task in Backlog/Next/Blocked, move THAT one — no
duplicates. If it sits in Doing from a dead session, adopt it: set `agent:` to
yours. Then keep it current: tick subtasks, re-estimate, move to Blocked/Done —
the user follows your work on a live board.

Never create `.tasks.md` for quick questions or trivial edits, nor outside a
project directory.
