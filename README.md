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

Use `.tasks.md` for the project board. `tasks-md.md` is the [format guide](tasks-md.md),
not a second board. TaskBoard does not look for `.tasks-md.md`.

## What you get

- **One board for everything.** Every project with a `.tasks.md`, on every
  machine connected to your Herdr, merged into shared columns
  (Backlog · Next · Doing · Blocked · Done). Cascading machine → workspace →
  project filters, plus free-text search across titles, notes and subtasks.
- **Project display names.** A project is still identified by its machine
  and root path, but its label does not have to be the folder basename: the
  pencil beside a tracked project in **⚙ Setup** writes an optional
  `- project-name:` line into that project's `.tasks.md`. Clearing it falls
  back to the folder name. When labels collide, project pickers add the
  shortest unique path suffix; task-card tooltips carry the full root.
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
- **Task details.** Click any task card to open its detail dialog. Copy the
  title, notes, subtasks, or the whole task as paste-ready markdown. The
  card's own small copy button copies just the title.
- **Compact cards.** Turn on **Compact** to fit more tasks and live agents on
  the board. Task cards still open Task Detail and keep their type icons and
  Peek and Shell shortcuts where available. Finished cards use spare
  second-line room for completion recency (`done 2h ago`) without crowding the
  machine/project or shortcuts. The board remembers your choice.
- **Built-in onboarding.** The **⚙ Setup** panel lists projects that aren't
  tracked yet, each with a one-click **install** button that sets up global
  agent coverage on that machine first — plus copy-paste prompts and
  instructions. Everything can be done from inside the board, and tracked
  projects can be uninstalled there too.
- **Live agent links.** A task with `agent: macmini/t7` shows the agent's
  live status and title. Click the title to open Peek, or use the adjacent
  terminal icon to open the shell tab directly, even on another machine.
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

Open the **⚙ Setup** panel in the board's header. It has three tabs —
**Projects** (tracked and untracked projects), **Sources** (per-project
suggestion sources) and **Automation** (per-machine auto fetch). Long
instructions with copy buttons live behind the **Setup guide →** link:

1. **Fastest: paste a prompt.** Copy the ready-made prompt into any agent
   working in a project. It carries the whole format in compressed form —
   the agent starts tracking immediately, zero setup.
2. **One-click per project.** Untracked projects (git repos your terminals
   are sitting in) are listed on the **Projects** tab. Click **＋ install** and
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

On Setup's **Sources** tab, select a project — **Set up** when it has no
sources, or its configured source count to manage them.
The editor shows the machine and exact `.tasks.md` path before you save.
Add, edit, or remove each source by its ID. Enter a clean HTTPS project URL,
optional status/label filters, and a scan interval (default: one hour).
**Task routing prompt** is the existing **Task selection prompt** (formerly
**Scope**), now with a template, a filled example and routing guidance. There
is one prompt per source. **Environment file**, just below the URL, accepts
an optional absolute path on the project machine. Use a private file outside the repo;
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
board. Monday's routing prompt is for manual review only.

The board ID is the only project value sent to Monday. The connector sends
the token directly to Monday in the authorization header, not through Herdr.
Preview results only appear in the dialog. Preview never edits the tracker or
Backlog and never installs or starts a scheduled job.

### Preview a Linear team

In Sources, paste `https://linear.app/<workspace>/team/<team-key>/all`. The
form identifies the workspace and team from the link; you do not need a UUID
or a Monday status column. Save a private Environment file outside the repo,
owned by your account on the project machine (mode `600`), with one literal
`LINEAR_API_KEY` entry. Use a key with only **Read** permission and restrict it
to that team. Never enter the key in TaskBoard or `.tasks.md`.

**Preview** verifies the key's workspace and team, then reads only matching
issues from that team with Python 3.9+. **Statuses** and **Labels** use exact
names (e.g. `Todo`). The preview reads up to three pages of 25 matching issues,
shows up to 10 with unlinked issues first, and says if more matches remain.
Existing issue links count even if their title slug changed. An explicit Add
can create a local task with `remote-provider: linear`; Preview itself does
not write anything or use AI. To save matches, confirm **Run now** or enable
**Auto fetch** for the source.

### Auto fetch (opt-in)

On Setup's **Automation** tab, refresh the machine status, then confirm **Install**
for the project machine. This sets up one user timer per machine account:
`launchd` on macOS or `systemd --user` on Linux, with Python 3.9 or later.
The user's scheduler must be running; closing the Herdr window does not stop
it, but logging out, sleep, or an offline machine can delay checks. Install
does not approve or fetch any source.

In **Sources**, refresh Auto fetch and choose **Enable auto fetch** next to
one saved Monday or Linear source. Confirm to authorize recurring **reads** for that
source and connection. Only enabled sources use their **Scan interval**
(default `1h`). Refresh to see the last attempt, last success, next eligible
check, and result or error. The first complete check saves a baseline. Later
checks report new or changed matches and matches that disappeared. A check
is limited to 10 pages (500 active Monday items or 250 matching Linear issues); if it is incomplete or fails, it
keeps the last good result instead of reporting no changes. **Run history**
shows the latest 30 scheduled and manual attempts per source, newest first, with item
counts or a short error. It is read-only evidence — nothing there edits the
source or the schedule. Preview runs are not recorded. Pausing keeps the
history; uninstalling clears it along with approvals.

**Run now** scans and saves matches for one source after confirmation, even
without a scheduler or while Auto fetch is paused. It keeps the existing
schedule and records a **Manual** run. **Check worker** verifies the installed
script, state and scheduler without reading a tracker. Scheduling Linear
requires worker v3; for existing installations use **Update worker** first.

Use **Pause** to revoke approval for one source, or **Uninstall** to remove
that machine's worker and revoke its approvals. A deleted source or changed
board/connection will not be read; confirm again after updating the source.
Auto fetch never creates tasks, changes tracker status, posts comments or
starts agents. It does not send data to a model unless you separately approve
automatic quick check. Scanning and classifying do not write `.tasks.md`.
The worker keeps counts and fingerprints on the project machine and shows up
to 50 saved candidate IDs and titles. Run history contains no titles or tokens.

Use **Suggestions**, next to **New task** in the board header, to open the
review inbox. It lists pending items grouped by project — you see titles
before choosing a source. The inbox follows the board's machine, workspace
and project filters; the source filter narrows the list further without
leaving the modal. Both Monday and Linear saved matches appear in the
pending count. Select an item to review its details, then **Add to Backlog**,
**Add to Next** or **Dismiss**. Refresh loads saved suggestions only.
**Dismiss** hides that version; **Undo** restores it. A change to the
title, status or labels can bring the item back. Already linked items don't add
to the pending count. **Run history → View matches** shows retained match IDs
and their current local columns. Completed runs show checked, matched, and
not matched counts; these details are not backfilled for earlier runs.

### Linear quick check and next actions (opt-in)

Open **Setup → Sources → your project → Edit** and find **Classification &
next action**. Use **Task routing prompt** to say (1) what this repo owns,
(2) what makes a task **Ready**, (3) what is missing when it **Needs
clarification**, and (4) what should **Keep in Suggestions**. Give one concrete
example. Use **Insert template** for a blank field or **See a filled example**
for guidance. Keep coding and test instructions in your repo, not this field.
An existing prompt stays editable. Saving it does not approve any model calls.

Choose **Next action rules** to recommend Next, Backlog or keeping a Ready
item, and to show or hide the clarification question. Opening a suggestion
shows its classification, reason and next action. Recommendations never
change a column until you confirm Add. There is no automatic development.

For this first version, the worker calls OpenAI's GPT-5.4 mini directly from
that project machine, without agent tools. Place one literal
`OPENAI_API_KEY` entry in the private `taskboard/classifier.env` file (owned by
your account, mode `600`), next to the `connections` directory under the Herdr
config home on that machine. Keep it outside the repo. Do not paste the key
into TaskBoard or add it to the tracker environment file. Use a project key
and check your organization's data and spending policy before approving.

1. Save the prompt and choose **Model context**. The default sends title,
   status and labels, with an ID used only within that request. Description
   context adds at most 1,200 bytes of the issue description. Only an untruncated
   description with verifiable evidence can support a Ready recommendation.
2. **Run now** saves the current matches (and description excerpts only when
   selected and disclosed). It never calls the model. Then **Classify saved →
   Confirm classify** explicitly permits one quick check of the saved results.
   It does not fetch Linear again. **Preview**, **Refresh** and opening the
   inbox never call the model.
3. To classify after successful scheduled scans, **Update worker** to v4 in
   Setup → Automation, enable Auto fetch if needed, and separately choose
   **Enable automatic quick check** for that source. This also permits scheduled
   reads of short descriptions if selected. Confirmations apply only to the
   source settings shown. Changing the prompt, filters, or shared data scope
   asks for new approval. **Pause quick check** leaves the
   read schedule in place. **Pause** for Auto fetch stops future scheduled reads.

A quick check only sends a bounded batch of new or meaningfully changed,
unlinked, undismissed items, up to five per check and 30 per machine per UTC
day. The worker caches decisions, including Keep and Needs clarification,
with the issue, input and prompt version. Unchanged items reuse the cache
across restarts while the assessment is retained. Incomplete scans do not
produce new assessments, and model failures do not remove Suggestions. No
tracker key, repo files or local task notes go to the model. The request sets
`store: false` to opt out of storage for later retrieval; review the provider's
API data policy separately. The cache is
local and bounded. The confirmed Add of a classified item checks the saved
assessment and the task file again on the project machine before writing. The
short assessment goes into the task body as context, not instructions or
permission. Nothing is written to Linear.

**Preview** is a separate, manual sample. In either review, choose **Backlog**
or **Next** and confirm to create a local task with `remote-*` metadata (see
`tasks-md.md`). **Doing + analyze** asks for separate confirmation to add the task
and start a `swe-2.1` agent to summarize it and suggest next steps, not implement
it or access the tracker.
The action checks all columns and refuses to overwrite a concurrent edit.
A remote file over the safe edit limit must be edited from its project machine.
**Task Detail → Linked task** shows the source title/status separately from
local work, with **Copy ID** and **Open in Monday**. It overlays the latest
available worker snapshot without rewriting `.tasks.md`. The file keeps the
snapshot saved when you imported the item. Set the source's
**Primary status column ID** if there is more than one Monday status column.

If Setup offers **Update worker**, confirm on the correct machine. Updating a
recognized worker leaves its approvals, state, and timer in place; published
counts and details appear after the next completed scan. Do not uninstall to
upgrade: uninstall clears state.

## How it finds projects

Every terminal in every space on every connected machine is a candidate: the
board resolves each terminal's working directory to its git root and looks for
`.tasks.md` there. Projects sharing a machine merge in the "All" view; remote
files are read through the machine connection. Scanning is continuous (every
5s) and cheap (fileless roots re-probe at most every 30s). The default project
label is the root folder name; optional top-level `- project-name:` metadata in
that project's own file overrides the label only, never the machine-plus-root
identity used for filtering and writes.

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
