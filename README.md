# Task Board for Herdr

A kanban board mod for the [Herdr](https://herdr.dev) desktop app that renders
what your coding agents are working on — across every project and every
machine — from plain `.tasks.md` files the agents maintain themselves.

![Task Board in Herdr](preview.png)

The board is only half of the product. The other half is a file convention:
each project keeps a `.tasks.md` at its root, and the agents working there keep
it current as they start, re-estimate, block and finish tasks. The file is
shared state between you and your agents — they write it as they work, and the
board is your write path into the same medium. Because the files are plain
markdown, the system works with any agent that can edit text — Claude Code,
pi, Devin, Codex, or a shell script — with zero plugins or services. The
reasoning behind all of this is in [DESIGN.md](DESIGN.md).

## What you get

- **One board for everything.** Every project with a `.tasks.md`, on every
  machine connected to your Herdr, merged into shared columns
  (Backlog · Next · Doing · Blocked · Done). Cascading machine → workspace →
  project filters, plus free-text search across titles, notes and subtasks.
- **Task priorities.** A task can carry `- priority:` metadata with one of
  four universal values: `critical`, `high`, `med` (the default) or `low`.
  Set it with the segmented control in the task detail or new-task dialog;
  the board's **Priority** filter lists those four values and nothing else.
  Critical and high-priority cards stand out; low-priority cards recede —
  ordering and ownership stay unchanged.
- **Start work from the board.** Tasks in Next/Backlog show **▶ start**:
  a dialog with a pre-filled prompt you can review and edit, then spawn —
  an agent launches in the right space on the right machine and picks the
  task up. Nothing is spent until you confirm; the click is the approval.
- **Dead agents surface as "needs you".** A task whose agent terminal has
  ended is orphaned work, not "doing" — the board says so in red and offers
  **⟳ restart**, spawns a fresh agent that reads the task's notes and
  continues. Agents waiting for input show **input needed →** (click jumps
  straight there); agents idling between turns show a quiet *paused*.
- **Overdue nudges.** A task past its eta whose agent is still alive shows a
  **nudge** action: one click sends the agent a message asking it to
  re-estimate — the file stays the agent's to write.
- **Manual moves, with audit.** The detail dialog moves tasks between
  columns — for when the state is wrong, or you finish something yourself.
  Every move writes an audit line into the task's own notes
  (`- ts — moved X → Y by user`), so agents read the history as context.
- **Recent moves, with undo.** The **↺ history** dialog aggregates those
  audit lines across every project — newest first, each with an **undo**
  that writes the reverse move. Moved something by accident? Fixed in two
  clicks, and the trail stays honest.
- **Notes for whoever comes next.** **✎ note** appends a timestamped note to
  the task — the way to leave context when there is no agent to ask:
  "waiting for X", "review first", "paused because Y".
- **Click follows the live truth.** A card whose task has a living agent
  opens a nearly full-window quick-look of that agent's terminal — the work
  itself, without leaving the board — while the card's small **detail**
  button opens the traditional dialog. Cards without a live agent (and the
  final columns) open the dialog directly: centered view with copy buttons
  per part — title, notes, subtasks, or the whole task as paste-ready
  markdown. The card's own small copy button copies just the title.
- **Built-in onboarding.** The **⚙ Setup** panel lists projects that aren't
  tracked yet, each with a one-click **install** button that sets up global
  agent coverage on that machine first — plus copy-paste prompts and
  instructions. Everything can be done from inside the board, and tracked
  projects can be uninstalled there too.
- **Live agent links.** A task with `agent: macmini/t7` shows the agent's
  live status dot and current title. Click it to jump straight to that
  agent's terminal — even on another machine.
- **Live agents in the columns.** Turn on the **Agents** filter toggle and
  your running agents overlay the board itself: working agents top the
  Doing column, agents waiting for you top Blocked, freshly finished ones
  sit in Done, and everything resting collects as slim one-line rows in a
  virtual **Idle** column. The cards are read-only — click one and a nearly
  full-window quick-look opens over the board (with **go to** and close in
  its bar), while the small **→** button jumps you to the agent itself,
  even on another machine. No status moves, no task
  edits, no dialogs: the lens is a live overlay, never a write path, and a
  live agent never vanishes from the board — it only changes columns or
  disappears when its terminal closes.
- **Timing at a glance.** `started 2h ago`, `eta 17:00 · in 3h` (red when
  overdue), and `took 3h 20m` for finished work — computed from the file's
  timestamps.
- **Local task files stay on their machines.** The board reads files through
  the existing herdr-core connection. It does not upload or sync them to a
  tracker. The optional Monday Preview makes a read request only when clicked.

## Install the mod

Copy `mods/task-board/` into your Herdr home's `mods/` folder
(usually `~/.config/herdr-app/mods/`). Or tell your Herdr agent:

```
add the mod from github.com/HDWEBSOFT/herdr-mod-task-board
```

Open it as a tab:

```
herdr-app do tab.new '{"name":"Tasks","mod":"task-board"}'
```

or as a panel beside your terminals with `pane.split` (`direction`,
`mod: "task-board"`). To rebind a key to it, add e.g.
`"cmd-shift-t": "tab.new:{\"name\":\"Tasks\",\"mod\":\"task-board\"}"` under
your layout's section in `keys.json`.

## Getting projects onto the board

Open the **⚙ Setup** panel in the board's header — it walks you through all
three ways, with copy buttons:

1. **Fastest: paste a prompt.** Copy the ready-made prompt into any agent
   working in a project. It carries the whole format in compressed form —
   the agent starts tracking immediately, zero setup.
2. **One-click per project.** Untracked projects (git repos your terminals
   are sitting in) are listed in the same panel. Click **＋ install** and
   the board, in order: writes the spec onto that machine (if missing), adds
   the tracking instruction to the machine's **global** agent configs —
   `~/.pi/agent/AGENTS.md` and `~/.claude/CLAUDE.md`, whichever homes exist —
   so one install covers every project on that machine at once (the repo's
   own `AGENTS.md` is only written when neither global home exists), creates
   a skeleton `.tasks.md`, and adds it to `.git/info/exclude` — never touching
   committed files. Nothing existing is overwritten. Undo it anytime with
   **× uninstall** in the setup panel.
3. **Global setup.** Append the snippet to `~/.pi/agent/AGENTS.md` (covers
   every pi session) or `~/.claude/CLAUDE.md` (covers Claude Code *and*
   Devin), on each machine your agents run on — plus the spec file itself at
   `~/.config/herdr-app/tasks-md.md`. pi and Claude Code also read these
   files from parent directories, so one copy at your workspace root covers
   every project underneath — including ones you haven't created yet.

Whichever way, gitignore the file — it's working state, not history
(install does this for you via `.git/info/exclude`; globally:
`echo ".tasks.md" >> ~/.gitignore_global` +
`git config --global core.excludesFile ~/.gitignore_global`). Or commit it —
sharing the history with teammates is a legitimate choice; the board doesn't
care either way.

## Suggestion source settings

In **Setup → Tracked projects**, select **Set up** under **Sources** on a
project with no sources, or select its configured source count to manage them.
The editor shows the machine and exact `.tasks.md` path before you save.
Add, edit, or remove each source by its ID. Enter a clean HTTPS project URL,
optional status/label filters, and a scan interval (default: one hour).
**Task selection prompt** (formerly **Scope**) is the only multiline field:
a few lines saying which tasks to suggest for this repo and which to skip
are enough. **Environment file**, just below the URL, accepts an optional
absolute path on the project machine. Use a private file outside the repo;
enter the path, not the token.

The settings live above the first column in the selected project's `.tasks.md`:

```markdown
# Tasks

- suggest-source-orders-api: <HTTPS tracker project URL>
- suggest-scope-orders-api: "Include API and database changes.\nSkip UI-only tasks."
- suggest-prompt-encoding-orders-api: json
- suggest-statuses-orders-api: Backlog, Todo
- suggest-interval-orders-api: 2h

## Backlog
```

Multiline prompts are stored as a JSON string on a single metadata line.
Existing plain-text `suggest-scope-<source-id>` values still work.

When an environment file is configured, `.tasks.md` holds only a
`suggest-connection-<source-id>` reference. Its connection record is stored in
`taskboard/connections/` under the local Herdr home, or under
`~/.config/herdr-app/` on the remote project machine. Clear **Environment file**
and save to unlink it. Neither changing nor removing a source edits the
`.env` file. An old connection record can remain unreferenced.

There is no `.tasks-setup.md`. Do not put tokens in the task file or URL.
Saving settings does not open the `.env` file, fetch items or schedule a job.

### Preview a Monday source

Use the HTTPS account board link (`<account>.monday.com/boards/<id>`) for a
classic Monday board. A view link selects the board, not its saved view
filters. On the project machine, keep a private file outside the repo (owned
by your account, mode `600`) with one literal `MONDAY_API_TOKEN` entry.
Prefer a token with the `boards:read` scope and access to that board.
Set **Environment file** to its absolute path, save, then click **Preview**
on that source. The project machine needs Python 3 on macOS or Linux.

Preview takes one sample of up to 50 active items and shows at most 10 matches.
It compares exact names against status columns and tags/dropdowns: any of the
saved statuses and any of the saved labels match when both filters are set.
It marks an item **Already linked** if that Monday item link is in `ref:` or
notes in the local task file. A sample with no matches may not cover the whole
board. The task selection prompt is shown for manual review, not sent to AI.

The board ID is the only project value sent to Monday. The connector sends
the token directly to Monday in the authorization header, not through Herdr.
Results only appear in the dialog: no tracker edits, Backlog changes, or cron jobs.

## How it finds projects

Every terminal in every space on every connected machine is a candidate: the
board resolves each terminal's working directory to its git root and looks for
`.tasks.md` there. Projects sharing a machine merge in the "All" view; remote
files are read through the machine connection. Scanning is continuous (every
5s) and cheap (fileless roots re-probe at most every 30s).

## What it doesn't do

- **No auto-writes.** The board never moves, corrects or edits anything on
  its own — every mutation is a deliberate click, and every click writes
  spec-conformant markdown with an audit trail. Work actions (start,
  restart, nudge) are orchestration — agents do the work and record it;
  state corrections (move, note) are the owner's writes. See
  [DESIGN.md](DESIGN.md) for why.
- **No full task editor.** The file is plain text; real editors exist. The
  board corrects state, it doesn't replace your editor.
- **No services, accounts, or sync.** If you need multi-user task management,
  this isn't it.
- **Tasks are whatever agents write.** The board renders faithfully,
  including empty columns and overdue ETAs. Garbage in, garbage rendered —
  but at least the garbage is obvious, which is the point.

## Files

- `mods/task-board/` — the mod: `main.js` (one file, no dependencies) plus
  `tasks-md.md`, the spec it installs onto machines
- `tasks-md.md` — the format and workflow spec your agents follow (same file,
  at the repo root for reading)
- `agents-instruction.md` — the ready-to-paste instruction for agent configs
- `DESIGN.md` — the philosophy and design decisions, and the reasoning behind them
- `RECIPE.md` — the build brief, for rebuilding the mod from scratch

## License

MIT — see LICENSE.
