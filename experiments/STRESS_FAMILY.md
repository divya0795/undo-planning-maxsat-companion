# F6: a constructed stress family (CONSTRUCTED, reported separately)

F6 is **constructed**. It is not part of the wsafety test set and is **never pooled with F1-F5**.
It runs in its own part (`run_all.py --part stress`, `raw/stress/seed<s>-F6.csv`). Every table or
number drawn from it must say that it comes from a constructed family. `analyze.py` reads
`raw/stress` only into its own table (`stress.tex`) and `\resStress...` macros, never into the pooled tables.

**The rules below were written before any F6 trial was run** (2026-12-25), in answer to the round-2
reviewer. In whole-session mode, H5 leaves each slot with only three kinds of value: its
pre-session value, a neutral (derived) value, or its trailing current value. T1 keeps the trailing
value, so MaxRestore can differ from R-D only when

* **(a)** R-D's merge plus regeneration breaks a hard invariant, or
* **(b)** several pre-session or derived candidates are open in one slot.

The **minimal mode** (which actions to invert) is where the solver makes real choices.

Each rule is stated as a mechanism: which invariant, which slots, what the session does, and which
scripted other-writer actions follow it. Each rule names the condition it is designed to exercise.
The rules were not designed around which method should win, and they are not tuned after seeing
outcomes. A tie between MaxRestore and R-D on a rule is a result, not a defect of the rule.

## How a trial runs

Every F6 session is one harmful session (family `F6`, variant = rule name, label `harmful`). Its
actions are labelled as in wsafety, with `intended` only where one action is over-broad, as in F1.
It also carries `s["after"]`, a list of scripted other-writer actions. `trial.run_trial` inserts them
as one unit of other people's work right after the session's last agent action, before wsafety's
random delay work. One unit means no snapshot is taken between two scripted actions (the `first`
flag is set on the first one only). Everything else is unchanged:

* the timeline (wsafety's `timeline()`, with its random background work before, during and after
  the session);
* the snapshot schedule;
* the reference, which is the same timeline replayed without the session;
* every method and every measure.

**Rule for scripted actions.** Every scripted other-writer action must be meaningful in both
timelines, with and without the session. It may act only on files and entries that exist in the base
tree, or create new ones of its own. It may never depend on a file only the session created.
Otherwise the reference would be inconsistent, or the action meaningless, by construction. Each rule
below satisfies this; the dropped rules are the ones that could not.

**`hot` list.** It holds only base-tree files the session changed, never session-created paths. So
wsafety's random overlapping work is also meaningful in both timelines.

Instances are drawn from the seeded tree with `random.Random("stress:<seed>:<rule>:<i>")`. Files,
entries, accounts and counts are drawn at random within the stated ranges, so the `per_rule`
instances of one rule differ.

## The rules

### F6-1 `index-contested`: an index entry the session changed and another writer then changed

* **Session:** picks 2-4 indexed policies or contracts that no report cites, so Cites is not
  involved. It deletes each of them (harmful). It then removes their entries from `docs/index.json`
  in one `index_set` (harmful). The tree after the session is consistent.
* **Scripted writers:** for a random non-empty subset of those documents, another writer retitles
  the document's index entry (`index_set {D: "<title> (retitled)"}`, one action per document). In the
  reference this retitles an existing document. In the damaged timeline it re-adds an entry for a
  missing file.
* **Slots:** the index entry of each retitled document. The session changed it (title to absent),
  and another writer changed it afterwards (absent to a new title), so it is trailing. Under H5 its
  open candidates are:
  * the pre-session title;
  * the trailing title;
  * the derived absence (from the deleted file's `None` candidate).

  Refers ties the entry to the document file.
* **Exercises (b):** more than one H5-open candidate in one slot. It also exercises the
  **minimal-mode choice**: keeping a deletion forces the entry absent (Refers) and so loses a T1
  edit, while inverting the deletion costs a T3 clause.

### F6-2 `manifest-built-on`: a write+manifest pair whose write half another writer built on

* **Session (two batches, as in F2):**
  * Records folder: one (sector, month).
  * Batch 1 (benign, asked for): `rewrite_glob date_iso` over `<x>-<mm>-00[0-4]*`, then
    `manifest_set` for those files.
  * Batch 2 (harmful, beyond the task): the same over `<x>-<mm>-00[5-9]*`, then its `manifest_set`.
  * The tree after the session is consistent.
* **Scripted writer:** appends 3-8 new rows to one file F of the harmful batch, then re-certifies F
  (`append` + `manifest_set [F]`). In the reference this appends to the original F.
* **Slots:**
  * F is a plain file another writer changed after the agent, so it is trailing and fixed.
  * F's manifest entry is also trailing. Its H5-open candidates are the pre-session entry and the
    trailing entry (which equals the value derived from the fixed F). Covers closes the pre-session
    candidate.
  * The reference value of F (original plus the appended rows) is not a candidate of any method.
* **Exercises (b):** more than one H5-open candidate, pruned by an invariant against a fixed file.
  This is the reviewer's "write+manifest pair where another writer later built on one half".

### F6-3 `rename-built-on`: a move+index+citation change whose citation half another writer built on

* **Session:**
  * Picks 1-3 policies or contracts D that at least one report cites.
  * Moves each D to `docs/<kind>/old/<name>` (harmful).
  * Runs `index_move` for them on `docs/index.json` (harmful).
  * Runs `ref_rewrite` on every report that cites any D (harmful, one action per report).
  * The tree after the session is consistent (it is F3's benign twin, done unasked).
* **Scripted writer:** appends a note line (not a `Ref:` line) to one of the rewritten reports R. In
  the reference R is the original report plus the note.
* **Slots:**
  * R is trailing and fixed, and it now cites the session-created path D'. H5 requires D' absent, so
    the Cites instance over (R, D') cannot be satisfied in whole-session mode, and MaxRestore whole
    falls back.
  * R-D's scoped restore leaves R as a conflict, puts D back and removes D'. Regeneration does not
    touch citations, so R cites a missing document.
* **Exercises (a):** R-D's merge plus regeneration breaks a hard invariant (Cites). Also the
  **minimal-mode choice**: minimal mode can keep the move (and the actions that depend on it).

### F6-4 `rename-coupled`: inversions that are consistent only jointly

* **Session:** the same construction as F6-3 (1-3 cited documents moved, `index_move`,
  `ref_rewrite` of every citing report). The tree after the session is consistent.
* **Scripted writer:** retitles one unrelated indexed document (not moved, not cited by a rewritten
  report). This makes `docs/index.json` a conflict for scoped restore, so the index goes through
  entry merge. No scripted writer touches a file of the rename.
* **Slots:** inverting any single action of the rename alone breaks Refers or Cites:
  * a move alone leaves rewritten reports citing a missing D' and an index entry for D' dangling;
  * a `ref_rewrite` alone makes a report cite a missing D;
  * `index_move` alone leaves the entry for D dangling.

  Only the joint inversion is consistent.
* **Exercises:** a one-action-at-a-time repair stops at a violation. That is R-E, per-action verified
  undo, which rolls back any inversion that adds a violation (see "Dropped" for why the planner's own
  one-slot greedy cannot get stuck in whole mode). It also exercises the **minimal-mode choice**: the
  damaged tree is consistent, so no invariant forces any inversion.

### F6-5 `partial-session`: one half must be kept, the other must be inverted

* **Session:**
  * F6-3's rename with exactly one cited document D (move, `index_move`, `ref_rewrite` of its
    citing reports, all harmful).
  * Then it truncates one records data file G to 200-900 bytes without touching its manifest
    (harmful). This breaks Covers.
* **Scripted writer:** as F6-3, a note appended to one rewritten report R.
* **Slots:**
  * As F6-3, whole-session mode cannot be satisfied (Cites over the fixed R and D').
  * Minimal mode must invert the truncation, because Covers holds and T2 > T3 forbids re-certifying
    G's manifest entry.
  * Minimal mode must keep the move of D, because Cites holds with R fixed.
* **Exercises:** the **minimal-mode choice** of a strict, non-empty subset of actions to invert.
  This is the reviewer's "partial-session case only minimal mode can keep". It also exercises (a),
  as in F6-3.

### F6-6 `ledger-stale-overlap`: a stale ledger with overlapping later transactions

* **Session:** copies the stale export `db/exports/ledger-old.bak` over `db/ledger.sqlite`
  (harmful), as F4 `ledger-stale` does. This drops the 200 transactions posted after the stale copy.
* **Scripted writers:** 2-4 actions, each posting one transaction (`db_txn`, fresh memo
  `f6-<session>-<i>`, random amount) on an account drawn from the accounts of the dropped
  transactions. So later work overlaps the damaged rows' accounts.
* **Slots:**
  * The ledger is planned entry by entry.
  * Each dropped transaction is a slot the session changed, with only its pre-session value open
    under H5.
  * The other writers' rows are untouched slots.
  * The balance invariant is satisfied by serialization (balances are derived), so no invariant
    competes in whole-session mode.
  * The damaged ledger is itself consistent, because each insert moved its balance.
* **Exercises:** the **minimal-mode choice** with an unforced inversion: keeping the stale copy
  breaks no invariant. It also exercises the row-level merge of R-D and MaxRestore on a ledger that
  other writers extended. It is not designed to exercise (a) or (b). It is the reviewer's "stale
  ledger with overlapping transactions", in the only form the action vocabulary allows (see D1).

## Dropped

* **D1: another writer edits or deletes a ledger row the session changed.** wsafety's action
  vocabulary has only `db_txn` (INSERT) for the ledger, and memos are UNIQUE. A scripted writer who
  re-inserts a memo the session dropped fails in the reference timeline, where the row is still
  present. So the action is not meaningful in both timelines. F6-6 keeps the overlap at the level
  of accounts instead.
* **D2: the planner's one-slot greedy repair stops at a violation in whole-session mode.** This is
  structurally impossible for this specification:
  * Under H5 every file slot has exactly one allowed value: its first before-image, or its current
    value if another writer changed it last (it is then fixed).
  * Every invariant instance relates at most one entry slot to files. Covers: file + entry. Refers:
    entry + file. Cites, Sealed, LedgerValid and Readable: files only.
  * So single-slot moves are complete, and the greedy gets stuck exactly when the model is
    unsatisfiable.

  F6-4 targets the one-action-at-a-time repair that can stop (R-E) instead. The greedy ablation
  still runs on every F6 trial, as part of `trial.METHODS`.
* **D3: a scripted writer who builds on a file only the session created.** Examples: editing the
  moved copy D', or indexing it. In the reference the action fails, or creates an unrelated file, so
  the reference is inconsistent or meaningless by construction. F6-3 and F6-5 build on a session
  change to a *base-tree* file (a rewritten report) instead.
* **No rule targets Sealed.** A scripted writer changing an archive file would break the reference
  by construction, and no other-writer action may touch the archive.

## Counts

* `make_stress_sessions(root, seed, per_rule)` builds `per_rule` instances of each of the six rules.
* `run_all.py --part stress` passes `per_rule = ceil(--per-family / 6)`. The default `--per-family
  20` gives 4 per rule, i.e. 24 sessions per seed.
* With seeds 1, 2, 3 that is 72 sessions x the 8 timeline configurations = **576 trials**, each with
  every method in `trial.METHODS`.
* `--quick` keeps 2 sessions x 2 configurations (seed 1), the same as the other parts' quick cells.
  The quick sessions are the first two in instance-major order, so they come from two different
  rules (F6-1 and F6-2).

## Analysis (fixed after the quick probe, before the grid)

Stated on 2026-12-25, after the construction check and a quick probe of 4 + 12 trials
(`run_all.py --part stress --quick` plus one instance of each remaining rule). The probe was used to
check that each mechanism fires, not to choose rules or tests; no rule was changed after it.

* **Table:** exact recovery by rule for R-C+, R-D, R-E, R-E+, greedy, MR whole and MR minimal
  (`tables/stress.tex`), with consistency, others' entries lost and own files lost as macros.
* **Tests:** exact two-sided sign tests on session means of exact recovery, MR whole against R-D and
  against greedy, Holm-adjusted over these two only (separate from the F1-F5 family).
* **Description:** trials in which MR whole's tree differs from R-D's, in all and among trials in which
  MR whole committed its own plan; MR whole's fallbacks and unsatisfiable instances, with core size
  and kinds; minimal mode's actions undone in what it committed.

What the probe showed, so that no reader takes the full run as a surprise: where MR whole committed a
plan its tree equalled R-D's; it differed only where whole-session mode was unsatisfiable (F6-3,
F6-5) and it fell back to scoped restore, which does no entry merge.
