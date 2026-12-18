# Task Board for Herdr

A kanban board mod for the [Herdr](https://herdr.dev) desktop app that renders
what your coding agents are working on — across every project and every
machine — from plain `.tasks.md` files the agents maintain themselves.

![Task Board in Herdr](preview.png)

The board is only half of the product. The other half is a file convention:
each project keeps a `.tasks.md` at its root, and the agents working there keep
it current as they start, re-estimate, block and finish tasks. The file is the
source of truth; the board is just a view. Because the files are plain markdown,
the system works with any agent that can edit text — Claude Code, pi, Devin,
Codex, or a shell script — with zero plugins or services.

## What you get

- **One board for everything.** Every project with a `.tasks.md`, on every
  machine connected to your Herdr, merged into shared columns
  (Backlog · Next · Doing · Blocked · Done). Filter chips per project, grouped
  by space, or "All".
- **Overdue nudges.** A task past its eta whose agent is still alive shows a
- **Detail dialog** — click any card for a centered detail view with copy
  buttons per part: title, notes, subtasks, or the whole task as markdown.
  The card's own small copy button copies just the title.
  **nudge** action: one click sends the agent a message asking it to
  re-estimate — the file stays the agent's to write.
- **Built-in onboarding.** Projects that aren't tracked yet show up in a
  "not tracked" row, each with a one-click **install** button that sets up
  global agent coverage on that machine first. The **? setup** panel in the
  corner has copy-paste prompts and setup instructions — everything below can
  be done from inside the board, and tracked projects can be uninstalled
  there too.
- **Live agent links.** A task with `agent: macmini/t7` shows the agent's live
  status dot and current title. Click it to jump straight to that agent's
  terminal — even on another machine. Ended agents show a dimmed badge instead.
- **Timing at a glance.** `started 2h ago`, `eta 17:00 · in 3h` (red when
  overdue), and `took 3h 20m` for finished work — computed from the file's
  timestamps.
- **Subtasks and notes.** Checkbox progress (`☑ 2/3`) on the card; notes and
  subtask details in the hover tooltip.
- **Nothing leaves your machines.** The board reads each file through the
  herdr-core connection Herdr already has to that machine — no copies, no sync,
  no network beyond that. The only writes it ever makes are the explicit
  Install clicks, and those only ever *add* lines and files.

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

Open the **? setup** panel in the board's header — it walks you through all
three ways, with copy buttons:

1. **Fastest: paste a prompt.** Copy the ready-made prompt into any agent
   working in a project. It carries the whole format in compressed form —
   the agent starts tracking immediately, zero setup.
2. **One-click per project.** Untracked projects (git repos your terminals
   are sitting in) appear in the "not tracked" row. Click **＋ install** and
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

## How it finds projects

Every terminal in every space on every connected machine is a candidate: the
board resolves each terminal's working directory to its git root and looks for
`.tasks.md` there. Projects sharing a machine merge in the "All" view; remote
files are read through the machine connection. Scanning is continuous (every
5s), cheap (fileless roots re-probe at most every 30s), and read-only.

## What it doesn't do

- **No task editing from the board.** Mutation discipline stays with the
  agents — one writer culture, no conflicting write paths. Click cards to
  navigate, not to mutate.
- **No services, accounts, or sync.** If you need multi-user task management,
  this isn't it.
- **Tasks are whatever agents write.** The board renders faithfully, including
  empty columns and overdue ETAs. Garbage in, garbage rendered.

## Files

- `mods/task-board/` — the mod: `main.js` (one file, no dependencies) plus
  `tasks-md.md`, the spec it installs onto machines
- `tasks-md.md` — the format and workflow spec your agents follow (same file,
  at the repo root for reading)
- `agents-instruction.md` — the ready-to-paste instruction for agent configs
- `RECIPE.md` — the build brief, for rebuilding the mod from scratch

## License

MIT — see LICENSE.
