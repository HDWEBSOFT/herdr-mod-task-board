# Tasks tracking

Every work request touches a task in `.tasks.md` at the project root — spec:
`~/.config/herdr-app/tasks-md.md` (read it before writing the file). Judge the
work, not the prompt: a one-line request can be long work.

Before anything else: if the request continues earlier work — a deploy after a
merge, a follow-up fix — touch the task it belongs to: keep it in `## Doing`,
update its notes/subtasks, and if a dead session left it there, adopt it with
your own `agent:` id and a note `- <now> — adopted (was <their id>)` — the
lineage is context for whoever comes next. Otherwise create the task under `## Doing` with
`started:` now and `agent:` your terminal id ($HC_TERMINAL_ID); if it matches
a task in Backlog/Next/Blocked, move THAT one — no duplicates. Then keep it
current as you go: tick subtasks, re-estimate, move to Blocked/Done — the user
follows your work on a live board. Finishing means the file first: move the
task to Done BEFORE you report completion — your report is invisible on the
board if the file doesn't say it.

Only pure conversation — questions answered directly in chat — leaves the file
untouched. When in doubt, track: a small extra task costs nothing, invisible
work costs the user their board.
