# Task Board

A kanban board for a Herdr window that shows what every project's agents are
working on, across all connected machines, rendered from `.tasks.md` files the
agents maintain. One board aggregates every project: columns are task states
(Backlog · Next · Doing · Blocked · Done), cards carry timing, subtask progress
and a live link to the agent running the task. Untracked projects surface in a
"not tracked" row with one-click install, and a "? setup" panel teaches the
person the three ways to onboard projects. Task data is read-only — the only
writes are explicit install clicks, and those only add.

![Task Board](preview.png)

## What you see

A full-tab (or pane) view on the window background (`t.background`), 13px base
type, 10px padding, one vertical stack with 8px gaps:

- **Header row** (28px): "Task board" in 15px semibold foreground, then a dim
  11.5px summary — "N projects · M tasks", or "watching all spaces" when empty —
  then a right-aligned "? setup" button (22px, 6px radius, muted text,
  `t.selected` background while the help view is open).
- **Filter chip row** (min 26px, horizontal scroll): an "All" chip first, then
  projects grouped by space. Each group opens with the space's name in small
  dim type (plus its machine name when remote — one machine label per group
  instead of one per chip), then that space's projects as chips (the root
  folder's name). Chips are 22px high, 7px horizontal padding, 6px radius; the
  active one has `t.selected` background and foreground text, inactive ones
  muted text; hover gets `t.hover`. Chip tooltip is the project's root path.
  A repo reachable from several spaces is a single project (deduped by
  machine|root) and groups under the alphabetically first space it appears in.
- **Not-tracked row** (min 24px, only when untracked git repos exist and the
  help view is closed): a dim 10.5px "not tracked:" label, then per project its
  dimmed name (plus machine name when remote) and an "＋ install" button — 20px
  high, bordered, accent text. While installing it reads "installing…", on
  success a green "✓" with which steps ran, on failure red text with the error.
- **The board**: a row of columns with 8px gaps, stretched to full height,
  each column flexing but capped at 420px so single-project views don't
  stretch cards across the window. Each
  column has a header (24px): an 8px round dot in the column's color, the column
  name in semibold, and a dim count. Below it, cards in a vertical stack (6px
  gaps) that scrolls with a hover-only scrollbar; an empty column shows a dim
  "—".

Column colors come from the theme: Backlog `dim`, Next `idle`, Doing `working`,
Blocked `blocked`, Done `done` — so the board matches the agent status colors
the person already knows.

Each **card** (8px radius, `t.canvas` background, 1px `t.border`, 10px/8px
padding, 5px inner gaps):

- Title row: the task title in medium foreground (truncating with ellipsis),
  and — only in merged multi-project view — a small bordered badge (9.5px dim)
  with the project name.
- Timing line (10.5px, 8px gaps) when the task has timestamps: `started 2h ago`
  dim; `eta 17:00 · in 3h` dim, or `eta 17:00 · overdue 20m` in `blocked` red;
  for Done tasks `took 3h 20m` in `done` green plus `done 2d ago` dim.
- Bottom row: the agent chip and the subtask count.

The **agent chip** resolves the task's `agent:` metadata against live agents and
terminals: a live agent shows a 6px round dot in its status color and its live
title (stripped of leading non-alphanumerics, max 60 chars) in 10.5px, clickable
to focus that agent; a live non-agent terminal similar in muted, clickable to
peek; a dead reference shows a dim dot and "ref · ended", not clickable.

The **subtask count** `☑ 2/3` in 10.5px — dim, or `done` green when all are
ticked. Hovering a card with notes or subtasks shows a tooltip: notes first,
then the subtask lines (`☑`/`☐`), manually word-wrapped at 110 columns and
capped at 30 lines with a "… (N more lines)" tail.

The **help view** (replacing the board body when "? setup" is active, or when
no project is tracked but untracked ones exist) is a scrolling column with four
sections: "Fastest: paste a prompt" (a copyable self-contained tracking
prompt), "One-click per project" (the untracked list with install buttons),
"Global setup — every session, every project" (the config snippet for
pi/Claude/Devin plus the spec curl install command, each copyable) and
"Per project, manually". Copyable blocks render in a bordered `t.canvas` box
(11px muted text, scrollable, capped height) with a small bordered "copy"
button that turns into a green "copied ✓" when clicked.

Empty states, centered dim text: "Loading…" while scanning; "No projects found"
with the scanned count when there is nothing at all; "No tasks yet" when files
exist but have no sections.

## How it behaves

- Polls every 5 seconds. Every terminal cwd in every space on every machine is
  a candidate project; each resolves to its git root (`git rev-parse
  --show-toplevel` in that cwd, falling back to the cwd itself outside git) and
  the board reads `<root>/.tasks.md` through the machine connection
  (`readTextFile(path, {on: machine})` — remote files stream through herdr-core,
  nothing is copied). Spaces sharing a root merge into one project. Whether the
  root came from git is remembered: only git repos are offered as install
  targets, so home folders and /tmp terminals never become one.
- Roots are cached per cwd (stable while the terminal stays put). Roots with no
  file are re-probed at most every 30s and remembered as untracked; roots with
  a file re-read every poll. The untracked list is rebuilt from live scan state
  each cycle — a project leaves it as soon as its file appears.
- The filter chips select one project or "All" (merged). Selection persists in
  `localStorage` key `taskboard.filter`; a selection pointing at a vanished
  project falls back to "All". A 30s timer re-renders while the window is
  visible so relative times ("2h ago") age even when nothing else changes.
- Columns render in canonical order Backlog, Next, Doing, Blocked, Done (only
  those present in the files), then any unrecognized sections after, in file
  order. In "All" view, tasks from every visible project merge into shared
  columns, each card badged with its project name; single-project views drop
  the badge.
- Clicking an agent chip runs `agent.focus` with the agent's address (works
  across machines); clicking a terminal chip runs `terminal.peek`. Copy buttons
  use `cx.write_to_clipboard` and flip to "copied ✓". Clicks stop propagation.
- **Nudge**: a non-Done task past its eta whose `agent` still resolves to a
  live agent or terminal shows a small "nudge ↻" in `blocked` red at the end of
  the card's bottom row. Clicking it `hc(["send", address, …])`s the agent a
  short re-estimate request (update eta, or move the task) — the file stays the
  agent's to write. The action reads "nudged ✓" for 15 seconds and won't resend
  in that window.
- **Install** (per untracked project, one click, everything additive):
  1. Resolve the machine's home (`home()` locally, `sh -c 'printf %s "$HOME"'`
     remotely, cached per machine). If `~/.config/herdr-app/tasks-md.md` is
     absent there, write it — content read from the mod's own copy at
     `<appHome>/mods/task-board/tasks-md.md`. After this the project's agents
     can read the spec.
  2. Instruction coverage, global-first: append the tracking snippet to the
     machine's global agent configs — `~/.pi/agent/AGENTS.md` when `~/.pi`
     exists, `~/.claude/CLAUDE.md` when `~/.claude` exists — one install
     covering every project on the machine. Only when neither home exists,
     append the single instruction line to the project's `AGENTS.md` (or
     `CLAUDE.md` when only that exists, or a new `AGENTS.md`). Anything
     already mentioning `tasks-md.md` is left untouched.
  3. Create a skeleton `.tasks.md` (`# Tasks` plus empty Next/Doing/Done
     sections) — never overwrites an existing one.
  4. Append `.tasks.md` to `.git/info/exclude` (the gitignore that doesn't
     dirty the working tree), only when `.git` exists.
  Writes use `writeTextFile`'s compare-and-write locally; remotely they go
  through `exec` with base64-encoded content piped to `base64 -d` (creates
  write a temp file and rename; appends use `>>`). After installing, the
  root's probe cache is dropped so the next scan picks the project up at once.
- **Uninstall** (from the setup panel's tracked-projects list) reverses it:
  removes `.tasks.md`, strips the instruction line/snippet from the project's
  files and the machine's global configs, and drops the `.git/info/exclude`
  entry (portable `grep -vxF` rewrite — no `sed -i` platform differences).
  When the file holds real tasks the button first arms into a confirm state
  ("remove N tasks + file — confirm?") and only the second click runs it.
- Agent resolution is machine-aware: bare ids (`t7`) in a remote project's
  file resolve ONLY to `<machine>/t7` — a same-named terminal on another
  machine is never a match. Machine-prefixed refs match exactly. Whatever
  doesn't resolve is "ended".

## Built from

One mod folder `task-board/`: `main.js` (no dependencies beyond the shell),
`tasks-md.md` (the spec, shipped as a runtime asset — the install flow copies
it onto machines; it must stay identical to the repository-root `tasks-md.md`),
and `mod.json` containing `{ "place": "none" }` — opened as a tab
(`tab.new {name, mod: "task-board"}`) or a pane, never auto-placed. No layout
file, no keys.json.

Imports: `View, div` from `gpui-kit`; `h_flex, v_flex` from `gpui-base`;
`agents, terminals, panes, spaces, run, theme, checking, window, readTextFile,
writeTextFile, exec, appHome, home` from `herdr`.

The parser is plain JavaScript over the file text: `## ` headings start
columns, `### ` headings start tasks, `- key: value` lines immediately under a
task heading are metadata (`agent`, `started`, `eta`, `done`), `- [ ]`/`- [x]`
lines are subtasks, everything else is notes. Timestamps parse as local time
`YYYY-MM-DD HH:mm`. The format spec the agents follow is `tasks-md.md` — the
parser must match it exactly.

Key implementation details:

- `init` spawns one immediate `reload()` and (unless `checking()`) a 5s
  `cx.timer.every` poll plus the 30s visibility refresh; reload is async and
  calls `cx.notify()` when the snapshot lands.
- Scanning: `spaces()` gives machines and tab ids; `panes()` filtered to those
  tabs gives every live cwd, plus `space.folder`. Dedupe by `machine|cwd`,
  resolve git roots with `exec("git", ["rev-parse", "--show-toplevel"], …)`,
  then `Promise.all` over contexts so machines scan in parallel.
- Durations format as `<1m`, `Nm`, `Hh Mm`, `Nd`; ETAs show as `HH:mm` clock
  time plus a relative in/overdue part.
- Tooltips: Herdr tooltips are plain unwrapped strings drawn by the shell, so
  the mod word-wraps at 110 columns (breaking on spaces, hard-cutting when no
  space is near) and caps at 30 lines.
- Column layout needs `.items_stretch()` on the board row: GPUI flex rows do
  not stretch children on the cross axis by default, and without it tall
  columns overflow the window in both directions instead of scrolling.
- base64 for remote writes is implemented inline — the shell has no
  `TextEncoder` and no `btoa`: UTF-8-encode by hand (surrogate pairs
  included), then encode. Test against short inputs (0–3 bytes) and unicode.

## Watch out

- **Cross-axis stretch** (above) is the classic GPUI pitfall — a multi-column
  board without it looks fine with few cards and explodes with many.
- Machine-null means local: `spaces()[i].machine` is null/undefined for the
  local machine; pass it through as-is to `readTextFile`/`exec` (they treat
  null as local) and suppress the machine badge.
- The scan must treat every terminal cwd in a space as a candidate, not just
  the focused pane's — spaces routinely hold several repos in different tabs.
- Without the throttle, scanning spaces whose projects have no `.tasks.md`
  spawns git processes every 5s per cwd per machine — the 30s fileless re-probe
  is load-bearing.
- `readTextFile` resolves to null both when the file is absent and when it's
  binary/oversize; treat all nulls as "no file".
- Bare agent ids are core-local to the machine the file lives on — resolving
  `t6` in a macmini project against the local machine's `t6` is a false link.
  Never fall back across machines.
- `writeTextFile` is local-only (no machine option): remote writes go through
  `exec` and base64. Never pass markdown backticks through shell double quotes
  — they execute as command substitution on the remote shell.
- Install appends, never rewrites existing content; AGENTS.md appends must
  separate with a blank line and handle missing vs empty vs newline-terminated
  files differently.
- Check-mode: `herdr-app check` runs `init` with `checking()` true — no timers
  may be registered then, or the check never finishes. Scanning still runs once
  (harmless), so don't start anything in `init` that must not run once.
- Don't store install progress in `localStorage` — it's per-click transient
  state; a plain object on the view is right, and it vanishes on hot reload,
  which is fine.

## Done when

- `herdr-app check` passes with no errors.
- In a window with no `.tasks.md` anywhere, the empty state or help view shows,
  and untracked git repos appear with install buttons (home and /tmp terminals
  do not).
- Clicking install on an untracked project creates its `.tasks.md`, appends
  the instruction line to its AGENTS.md, git-excludes the file — and the
  project leaves the not-tracked row and appears as a filter chip within a
  scan cycle.
- With one project's `.tasks.md` present, its columns and cards render in
  canonical order within one poll cycle; a `started` timestamp minutes in the
  past shows as "started Xm ago".
- A task whose `agent` is a live agent's address on the project's machine
  shows the status dot and clicking it focuses that agent; a dead reference
  shows "ended"; a bare id that only exists on a DIFFERENT machine also shows
  "ended", never a wrong link.
- "? setup" opens the help view, its copy buttons turn to "copied ✓", and the
  clipboard really holds the prompt (paste it somewhere).
- A column with more cards than fit scrolls inside its own height while the
  column header stays put, and the window does not overflow.
- The tooltip of a card with long notes wraps around 110 columns instead of
  running off the screen.
