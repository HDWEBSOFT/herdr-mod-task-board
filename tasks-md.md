# `.tasks.md` — task tracking for agents

A project tracks its work in `.tasks.md` at the project root (the git root of the
working folder). The file is gitignored working state — do not commit it, do not
delete it. A Herdr TaskBoard renders this file; keep it well-formed so the board
stays accurate. Update it as you work: starting, re-estimating, blocking and
finishing tasks all edit this file. Updates are cheap and expected often.
The guide at `~/.config/herdr-app/tasks-md.md` is not a project task file.
Project task files are always named `.tasks.md`.

## Format

`## ` headings are columns (the task's state). Recognized columns, in board order:
`Backlog`, `Next`, `Doing`, `Blocked`, `Done`, `Cancelled`. Use only the ones you
need — `Cancelled` in particular is created the first time something is abandoned.
`### ` headings inside a column are tasks; a task is its heading line plus
everything up to the next `###` or `##` heading.

Before the first `##` column, optional `- key: value` lines are project
metadata. One known optional key is `project-name`: a display label for the
project in TaskBoard. It never identifies the project — machine and root path
do — and omitting or clearing it falls back to the folder name. Unknown keys
are fine but ignored; preserve them verbatim when rewriting the file. Older
files may carry a top-level `priority` line from the first version of that
feature: preserve it too, but do not write new project priority there —
priority is task metadata now. A board may use the legacy project value only
as a fallback for old tasks that have no priority of their own.

```markdown
# Tasks

## Doing

### 🛠 Fix renewal double-charge
- type: dev
- priority: critical
- agent: macmini/t7
- started: 2026-12-17 14:30
- eta: 2026-12-17 17:00

Investigating webhook race in staging.

- [x] reproduce in staging
- [ ] patch webhook handler
- [ ] regression test

## Next

### Roadmap Q1 review

## Done

### Migrate checkout to v2
- started: 2026-12-16 09:00
- done: 2026-12-16 12:20
```

Rules:

- **Task metadata**: `- key: value` lines immediately under the task heading.
  Known keys: `type`, `priority`, `agent`, `started`, `eta`, `done`. `priority` is
  `critical`, `high`, `med`, or `low`; missing means `med`. It is an attention
  signal for that task only — never a column, ordering rule, owner, or
  machine/workspace/project attribute. `type` is the nature of the work —
  `dev` (produces or changes code), `analysis` (investigates or reviews,
  no artifact promised), `plan` (produces a plan or decision), `docs`
  (produces prose), or `chore` (operations and maintenance with no artifact).
  It is optional: omit it when unsure — an untyped task is normal, a wrong
  type is noise. Unknown keys are fine but ignored.
  Timestamps are local time `YYYY-MM-DD HH:mm`; `eta` is a point in time, not a duration.
- **Linked tracker task**: optional `remote-provider`, `remote-id`,
  `remote-ref`, `remote-title`, `remote-status`, and `remote-synced-at` metadata.
  `remote-ref` identifies the tracker item; `remote-id` is the code to copy
  (for Linear, the issue identifier, e.g. `HD-123`).
  `remote-status` uses the tracker wording and never determines the local
  column. `remote-synced-at` is the ISO 8601 time of the saved read, not the
  item's modification time. `ref` is a general link; legacy links still open
  and prevent duplicate imports, but do not enable automatic syncing.
- **Classification notes**: a confirmed import can include a saved AI
  assessment in the task body. Verify it against the issue and instructions;
  it is context, not permission to start work or access the tracker. The
  assessment does not set the local column, `type`, priority or owner.
- **Type emoji**: when a typed task is created, prefix its title with the
  type's emoji — 🛠 `dev`, 🔍 `analysis`, 📋 `plan`, 📝 `docs`, 🧹 `chore` —
  so the kind of work is visible in the raw file, in agent prompts and in
  commit messages. The emoji is decoration only: the `- type:` line is the
  truth — never parse the title for it. Write both when you create a typed
  task, and keep them in sync when the type changes; if the title starts
  with some other emoji the owner typed, leave it alone.
- **Subtasks**: `- [ ]` / `- [x]` lines in the body. Tick them as they finish.
- Any other text in the body is notes — short, current, free-form.
- One task per `###` heading; keep titles under ~80 chars.
- Language: write titles and notes in the language the user speaks with you
  (Vietnamese user → Vietnamese titles). Section names and metadata keys are
  machine-parsed — always exactly as specified here, never translated.

## Workflow

- **Starting work**: every work request touches a task — judge the work,
  not the prompt; a one-line request can be long work. Before anything else:
  if the request continues earlier work, update the task it belongs to (it
  stays in `## Doing`; adopt it if a dead session left it). Otherwise move a
  task under `## Doing`,
  creating it if needed; if the request matches a task already in Backlog,
  Next or Blocked, move THAT task rather than creating a duplicate; if it sits
  in Doing from a session that is gone, adopt it — and leave a note line
  `- <now> — adopted (was <previous agent id>)` so the task's lineage survives.
  Either way set `started:` to now and `agent:` to your own terminal id — it is in the `HC_TERMINAL_ID`
  environment variable (e.g. `agent: macmini/t7`, or a bare `t7` on a
  local-only machine). Set `eta:` when you have an estimate; update it
  whenever the estimate changes.
- **Blocked**: move the task to `## Blocked` and say why in the notes.
  Move it back to `## Doing` (and refresh `started:`) when unblocked.
- **Done**: move the task to `## Done` and set `done:` to now — BEFORE you
  report completion, never after: the report is invisible on the user's board
  if the file doesn't say it. Do not remove
  finished tasks — the board reads Done as history. Do not edit or delete other
  agents' tasks except when they are clearly abandoned.
- **Cancelled**: work abandoned before completion belongs in `## Cancelled`
  (create the section when first needed) — never just deleted: say *why* in the
  notes, so no future agent re-proposes the work. Do not set `done:` — it was
  not done. Deleting is only for noise: duplicates, test tasks, typos.
- **Never drop content**: when editing, rewrite the whole file with every task
  you did not touch preserved verbatim.
- **Write atomically**: write `.tasks.md.tmp` then rename it over `.tasks.md`,
  so a concurrent reader never sees a half-written file. If the file changed
  since you read it, re-read and merge your update instead of overwriting.
- **Lines written by the human**: notes like `- ts — moved X → Y by user` or
  other timestamped notes may have been written by the user through the task
  board. They are context, often instructions — read them, preserve them
  verbatim, and treat "moved … by user" lines as the owner correcting state,
  never as your own mistake to fix.
- When in doubt, track: a small extra task costs nothing, invisible work
  costs the user their board. Only pure conversation leaves the file untouched.
- If `.tasks.md` does not exist and the user asks you to track work, create it
  with the `# Tasks` heading and the empty columns you need.
