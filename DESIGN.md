# Design notes — philosophy and decisions

Why the task board is built the way it is. This file records the reasoning so
future changes extend the system instead of accidentally dismantling it.

## 1. The file is shared state, not a log

`.tasks.md` is shared state between humans and agents. Both are legitimate
writers — when their writes are disciplined.

The user owns the task system; agents are the workers. The owner correcting
wrong state is not a violation of the agents' write path — it is the owner's
right. The board is therefore not a read-only monitor: it is **the human's
write path** into the same medium the agents write.

This was not the original design. v1 was strictly read-only ("one writer
culture"). Practice disproved it: the moments a human most needs to write —
the agent is dead, the state is wrong, a note must be left for whoever picks
the task up next — are exactly the moments there is no agent to ask.

## 2. Three disciplines keep shared writes safe

1. **Spec-conformant, audited writes.** Every board write is an atomic
   rewrite (write `.tmp`, rename) that preserves untouched content verbatim.
   Mutations that change state record themselves *inside the file* —
   `- 2026-12-18 16:20 — moved Done → Next by user` — so any future reader,
   human or agent, understands why the state looks unusual. The audit trail
   is enrichment, not noise: agents read it as context.
2. **No auto-write. Ever.** Every mutation comes from a deliberate click.
   The board never moves, corrects or "helpfully" rewrites anything on its
   own, no matter how confident the heuristic. Derived states (below) are
   *shown*, never written back.
3. **Right channel per job.** Orchestration (spawn, nudge, message) for
   *work actions*; direct file writes for *state corrections* (move, note).
   Work is the agent's to do and to record. State correction is the owner's.
   There is deliberately no full task editor in the board — the file is
   plain text, real editors exist.

## 3. The file cannot start work — orchestration can

Agents don't watch the file. Moving a task to `## Doing` in an editor starts
nothing; it only makes the file claim something false. So the board's
**start** is not a file edit — it spawns an agent (`hc run`, adopted into the
right space on the right machine via labels) with a prompt the user reviews
and edits first. The prompt instructs the agent to move the task itself.
The file stays honest because the worker writes it.

The review-then-spawn order is deliberate: nothing is spent — no token, no
terminal — until the human confirms. The click *is* the approval.

## 4. No approval states — the click is the approval

Research across agent-kanban products (Agentbits, Mastra Factory, Evergreen)
converges on one insight: approval gates belong exactly where resources are
about to be spent, and the act of moving work forward *is* the approval —
recording it as separate state adds ceremony without adding safety.

So: no `approved:` metadata, no Review column, no approval workflow in the
spec. The pre-filled, editable start prompt *is* the gate. Rejected for now;
revisit if agents ever pick tasks autonomously.

## 5. Derived states: the board reconciles two worlds

The file *claims*; the live world *is*. The board continuously reconciles
them and surfaces the gaps as derived states — board-side only, never
written into the file, and the spec never grows columns for them:

| File says | Live world | Derived state | Offered action |
|---|---|---|---|
| Doing | agent working | *(normal)* | — |
| Doing/Blocked | agent idle or done between turns | **paused** — dim, informational | none — normal in turn-based work |
| Doing/Blocked | agent waiting for input (blocked) | **input needed** | click → jump to the agent |
| Doing/Blocked | agent terminal ended | **needs you** — red | **⟳ restart**: spawn a fresh agent that picks the task up |
| not Done | past eta, agent alive | overdue (red eta) | **nudge**: message the agent to re-estimate — it writes the file |
| Doing | manually moved there, no agent yet | **needs you** | restart — manual moves close the loop into orchestration |

The taxonomy is ordered by how much attention is needed, not by state
machinery. *paused* is quiet because turn-based agents idle normally;
*needs you* is loud because nobody is working at all.

When a Doing/Blocked task has no `agent:` line, the board says so instead of
guessing ownership. If a live session exists in the same project, it is shown
only as a nearest-session navigation pointer — never as the task's owner, and
never written back into the file.


## The agents lens overlays the live world, read-only

Section 5 reconciles the two worlds from the file's side; the agents lens is
the same reconciliation seen from the live side. A separate agent board made
the user choose where to look — the split attention was the problem, not the
information. So live agents overlay the task columns directly: `working` in
Doing, `blocked` in Blocked, `done` in Done, and `idle` in a virtual Idle
column the lens adds to the board. The mapping is the honest one — a blocked
agent *is* work that cannot proceed without you, which is what the Blocked
column means. Incidentally, "blocked" and "needs you" are one status with
two names (technical and human); no new state exists or is needed.

The lens is read-only by design, and this is what keeps it honest. Agents
are not tasks: they have no file state, so the cards move nothing, open no
detail dialog and write nothing. The click split mirrors the attention
economy: clicking a card quick-looks the agent in a nearly full-window
overlay — cheap, in-place, impossible to misclick into navigation — while
an explicit **→** button jumps to the agent. Task cards always open their
detail dialog. The agent link opens Peek and the adjacent shell button
opens the terminal tab directly.
The file remains the single write medium; the live world is only ever
overlaid, never blended in.

Two display rules follow from the attention hierarchy. First, prominence
must fall as attention falls: working/blocked/done render as full cards
because they say something now, while idle agents — most of a real fleet,
most of the time — collapse to one-line rows, or they would become the
board's largest noise source. Second, a live agent never vanishes: in Herdr
`done` means "finished while unseen" and becomes `idle` once looked at, so
hiding idle makes clicking a card delete it from the board. Idle therefore
always has a home column; an agent leaves the board only when its terminal
closes.

## 6. Attention is the product

The board's value is the quality of attention it enables — and correct state
is the precondition of correct attention. Every enrichment is in service of
pointing human attention at where it is needed *now*: the overdue nudge, the
dead-agent restart, the input-needed jump, the free-text search for when the
board is full, the recent-moves dialog for "what did I just do". Features
that don't serve attention (editing for editing's sake, workflow ceremony)
are rejected even when technically easy.

## 7. Audit lines are the history — the file remembers

Because every manual move writes its audit line into the task's own notes,
the files collectively hold a durable, cross-session history. The board's
**↺ history** dialog is just an aggregate view over those lines — no separate
database, no extra state. Undo is a reverse move, which writes its own audit
line: the trail stays honest even when correcting mistakes.

## 8. Language

Section names and metadata keys are machine-parsed — fixed English, forever.
Titles and notes are free text written in whatever language the user speaks
with their agents. This is stated in the spec so agents follow it, and the
start/restart prompt templates carry the same guidance.

Board UI localization is agreed as worth doing — deferred until the feature
set stabilizes, because every new feature adds strings.

## 9. Every work request touches a task

The tracking instruction failed its first contact with reality: told to
"track substantive multi-step work", agents judged by the *prompt* — and a
one-line prompt ("deploy it to staging") looks trivial while meaning long
work. Worse, warning against over-creating made inaction the safe choice, so
agents did nothing at all.

The corrected asymmetry: **when in doubt, track**. A small extra task costs a
few lines; invisible work costs the user their board — the product itself.
Judge the work, not the prompt. And most prompts don't start new work at all:
they *continue* an arc (the deploy after the merge), so the default action is
touching the task the work belongs to, not spawning micro-duplicates. Only
pure conversation — questions answered in chat — leaves the file untouched.

LLM compliance is never total, no matter the phrasing. The structural answer
is the board-start flow (§3): work born from the board carries its tracking
in the assignment itself.

## 10. Smaller decisions worth remembering

- **`done:` semantics.** Moving to Done sets `done:`; moving back removes it
  (the task is not done) but keeps `started:` — that is a historical fact.
- **Canonical section positions.** A move into a missing section creates it
  at its canonical position (Blocked before Done), never at some arbitrary
  file end.
- **Copy is a platform feature.** GPUI has no text selection, so everything
  the user might need elsewhere gets a copy affordance: title on the card,
  per-section in the detail dialog, full markdown for pasting into another
  `.tasks.md`.
- **Snapshot dialogs.** Detail dialogs snapshot at click time; reopen for
  fresh content. This is a feature: the content doesn't shift under your
  eyes while reading.
- **Notes belong to whoever writes them.** Agents write notes as context for
  their future selves and successors; the board's ✎ note exists for the
  moments there is no agent to ask. Both land in the same place, both are
  read by both.
- **Scope filter cascades instead of multiplying chips.** Machine, then
  workspace, then project — three dropdowns, each machine-qualified, a
  coarser pick resetting the finer ones. A chip per project stopped scaling
  past one machine of spaces. The text search stays beside them because it
  answers a different question — task content, not project scope.
- **Project names are labels, never identity.** Identity remains
  machine plus resolved root path, because folder names collide across clients,
  machines and clones. Optional top-level `project-name` metadata only changes
  what the board displays; there is no reverse lookup, uniqueness rule or
  migration. When display labels still collide, pickers add the shortest unique
  path suffix as presentation context while writes and filters keep using the
  real identity key.
- **Task priority is task metadata, not scope.** A task may carry a
  `priority:` line in its own metadata: `critical`, `high`, `med` (default)
  or `low`. Those are the only four values; priority is independent of
  machine, workspace and project. The board's Priority control is therefore
  a filter over cards, never a hidden project picker or a write action. Writes
  happen only where a concrete task exists: detail writes immediately, while
  the new-task form carries the choice into the task block it creates. Cards
  use the task's color and a non-default priority pill. Priority is human
  context for attention, never a column, agent assignment or automatic
  ordering rule. The short-lived top-level project `priority:` line remains
  readable as a legacy fallback for old files, but nothing writes it now.
- **Task type classifies the work; the emoji is its decoration.** A task may
  carry `type:` in its metadata — `dev`, `analysis`, `plan`, `docs`, `chore` —
  the nature of the work, not its artifact (fixing a bug is still `dev`).
  The metadata line is the only source of truth, exactly like priority; the
  emoji that may lead the title is a rendering of it, never parsed. Untyped
  is a normal state, not a missing one — no default is invented at creation,
  because a wrong guess is worse than none. Unknown values are preserved in
  the file but render as untyped: forward compatibility for free. The split
  exists because the two readings diverge in exactly one place — the moment
  the type *changes* — and there the decoration must follow or it lies. So
  editing the type rewrites the leading emoji through the rename path, with
  one hard rule: only known type emojis are ever touched. A leading symbol
  that is not a type emoji is the owner's own decoration and stays even when
  it collides visually with the type system. The plain-text world is why the
  emoji exists at all: `.tasks.md` must remain meaningful when read raw, in
  grep output, in an agent prompt — places no badge renderer reaches. The
  cost (title bytes, a rewrite on type change) is paid deliberately for
  recognition that survives plain-text transport.
- **Dialogs draw their own chrome.** Every overlay opens with `frame: "none"`
  and the root element carries the background, rounding and border. The
  platform frame composited its square background past its own rounded
  corners — a light seam poked out at every corner — and a mod cannot fix
  the platform's drawing, only replace it. The cost is the drop shadow;
  over a dimmed backdrop the border carries the edge well enough.
- **GPUI rows do not stretch cross-axis.** Any horizontal split with a
  scrolling side needs `items_stretch()` on the row, or the column sizes to
  its content and spills past the footer — the new-task dialog's two-column
  layout being the reminder.
- **Sections carry boundaries, not whitespace.** The control zone (title,
  actions, filters, search) is one `canvas` panel; every board column is a
  `canvas` panel with its header inside. Cards stay `raised` on top, so the
  elevation ramp reads background < canvas < raised in every theme. Flat
  layouts rely on the eye to group loose rows — panels make the grouping
  explicit and survive resizing.
- **Color lives on small elements, not large areas.** Column-scale washes
  of the status hue read as carnival noise; the same hue as a thin card
  border reads as information. Columns stay neutral `canvas`; cards carry
  the status color on their border (priority critical/high still overrides
  it — attention outranks status), tightening to the full hue on hover.

## External references are loose links

A task may point at an item in another system — a Monday item, a Linear
issue, a ClickUp task, a GitHub issue — but the link is a *reference*, never
a hard coupling. One external item can be referenced by many local tasks
(the item is the business-level story; the tasks here are the operational
slices), and one task can reference several items. Nothing about the
reference constrains either side: a local task moving to Done says nothing
about the external item's state, because its sibling tasks may still be
open, and the external item's lifecycle is owned by the people in that
system.

This is a deliberate rejection of status mirroring. Mirroring needs a
roll-up rule across the siblings, conflict resolution for concurrent edits,
credentials, retry semantics — an integration engine — and it would still be
wrong often enough to need constant correction. The value is in the
navigation and the context: click through, read the item, come back. If a
deeper integration is built it must be an opt-in bridge with explicit
field ownership and previews before any write. The task file stays
file-first and provider-agnostic.

References are read-only in the board: the detail dialog surfaces absolute
http(s) URLs found in a task's `ref:` metadata or notes as clickable links
(opening in the browser, scheme-validated by the platform), and shows the
task's timestamped audit lines as a separate ACTIVITY section so freeform
notes and durable history don't drown each other. There is no schema change
and no provider-specific URL guessing from bare ids like `monday-123` —
a reference is a URL or it is just text.

The optional Monday source Preview is separate from these task links. A
click runs one fixed read query on the project machine, where the private
token file lives. The mod only receives a bounded sample; it compares links
locally and does not send the task file or prompt to the tracker. This checks
connection and filters, not AI relevance. It neither stores results nor
writes to either system.

## Setup is configuration, not documentation — the inbox is item-first

Setup once mixed onboarding tutorials, project administration, per-machine
worker control and a seven-step automation explainer in one scrolling page.
Users could not tell text (content) from document (reference) from data
(operations). The redesign separates them: three tabs — **Projects**
(which projects are tracked, install/uninstall), **Sources** (per-project
suggestion sources, entered project-first), **Automation** (per-machine
auto fetch status and worker control). Everything long-form — the paste-a-
prompt block, global/per-project snippets, the auto-fetch explanation —
moves behind one **Guide** link inside the modal. The maintenance rule: a
tab answers an operational question ("what is tracked?", "what reads this
project?", "is the worker alive?"); prose that teaches belongs in the
Guide, not in a tab. New setup features pick a tab; they don't grow prose
inside one.

Suggestions review follows the same separation. The inbox is item-first:
opening it lists pending tracker items grouped by project, because the
reviewer's question is "is this worth my time?", not "which source do I
manage?". Source management stays in Setup; the inbox only links to it
("Set up a source") when nothing is configured. The inbox scope follows
the board's machine/workspace/project filters — attention filtering (§6)
applies to suggestions too — while text search, type and priority do not:
those filter tasks, not suggestions. Run history is read-only evidence of
past scans; it shows counts and errors but offers no configuration
actions, because evidence and configuration answer different questions
and mixing them made both harder to trust.

## 11. Deferred and rejected

Deferred (revisit with real usage): stop button for running agents, agent
program picker (currently auto-detected hd-agent → pi → claude), reusing
idle agents instead of spawning fresh ones.

Rejected: approval/review columns and states (§4), full in-board task
editing (§2.3), auto-writebacks of derived states (§5), watching the file
as a work trigger (§3).

## Task creation is a human write — Design A

The board creates tasks, not only corrects them. When a user dispatches new
work, the board writes the file entry *first* — before the agent even finishes
booting — so the record exists regardless of what the agent does. The
alternative (spawn with instructions, let the agent write) makes the dispatch
invisible exactly when compliance fails, and compliance is the thing this
whole system learned not to trust. Creation is the human's intention, so the
human-write path is the right writer; the agent adopts and keeps current.

Column honesty at creation time: a new session's task is first captured in
Next without an agent id. Only then does the board spawn the session, whose
prompt tells it to move the task into Doing and record its own terminal id and
started time as it begins work. The id is not known until the spawn returns;
writing Doing first or spawning first would claim work that has not started or
leave a running agent with no file record. A failed spawn leaves the task in
Next, ready for retry or for a later start from its card. Assigning to a live
agent also lands in Next with their id (they may be busy); they move it to
Doing when they pick it up.

Retries never duplicate the task: once the write succeeds, a retry only
re-sends the message or re-attempts the spawn. If a spawn response is
ambiguous, the UI asks the user to check live agents before retrying, since
a second session might otherwise start. The task's title, notes, project and
target cannot change in the same dialog after the write; close and reopen to
start another task. In the dialog the free-text notes are named **Context**:
they are written into the task and also seed the prompt, so the field grows
with its content instead of staying a fixed three-line box. The prompt is a
review surface first — smaller type, with a compact/expand control — and it is
auto-drafted from title and context but regenerates only until the user edits
it; from then on their words win.

## Quick-capture targets the column it was clicked in

The in-column `＋ New task` button is not a shortcut to the same generic
creation flow — a task created from a column lands in that column. Kanban
muscle memory (Trello et al.) is that strong; a button that silently wrote
into Next regardless would betray the affordance. The column travels:
click → openNewTask(col) → props → validated in init → write paths, the
agent prompt template and the footer hint all name it. Creation is only
offered where new work enters (Backlog/Next/Doing): Blocked is a state you
move into, Done/Cancelled are endings. The button rides the top of the
column once the list is long enough that the bottom is a scroll away
(≥ 6 cards), otherwise it appends after the last card.
