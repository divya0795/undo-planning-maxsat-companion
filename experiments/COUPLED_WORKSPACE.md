# The second workspace ("coupled"): invariants that couple variable entry slots (review R1 C1.3)

Code: `maxrestore/coupled/` (`workspace.py` generator and checker, `ops.py` the `cw_*` update
functions, `spec.py` MaxRestore's specification, `sessions.py` families CW1-CW5 and background work,
`probe.py` the plumbing probe). Tests: `tests/test_coupled.py`. Run with
`run_all.py --world coupled` (raw cells under `raw/coupled-<part>/`).

**Everything above the "Probe" section was written on 2026-12-25 before any recovery trial on this
workspace ran** (no planner, baseline or timeline had been run on it; only the generator, the session
builder and the checker had been executed, to check that the base tree is consistent and that every
scripted action applies). The analysis plan below is fixed. The families were written from plausible
agent mistakes in an operations workspace; none was chosen or tuned for which method should win, and
the number of scripted other-writer actions in each session is drawn at random, including zero.

## Why a second workspace

On the wsafety tree, whole-session mode decomposes per slot (`STRESS_FAMILY.md`, D2; review C1.1):
under H5 every file slot has one admissible value, and every invariant instance relates at most one
entry slot to files, so a one-slot greedy is complete. This workspace is built so that one invariant
instance relates **several entry slots that each keep two or more admissible values in whole-session
mode**. Under H5 an entry slot keeps two admissible values exactly when another writer changed it after
the session did (a *conflict entry*: its pre-session value and the other writer's trailing value). So
the coupling the solver can exploit arises when other people build on the session's changes to
several entries that share an invariant, which in a shared order book is ordinary.

## The workspace

Built by `workspace.build(root, seed, scale)`, deterministic in (seed, scale). Per unit of scale:
120 items (8 categories x 15), 120 accounts, 100 open orders in each of 3 region files, 30 notes.

| File | Entries (key: fields) | Writers |
|---|---|---|
| `catalog/items.json` | item `it-NNNN`: sku, name, line, category, supplier, price, stock, status (active / discontinued) | buyers (restock), pricing (reprice), the agent |
| `orders/{east,west,north}.json` | order `o-<r>-NNNN`: item, qty, unit (price at order time), account | customers (place), customer service (amend, cancel), the agent |
| `accounts/limits.json` | account `ac-NNNN`: name, limit, status (open / closed) | credit team (raise limit), the agent |
| `feed/listing.json` | item: sku, name, price, for every active item; **derived** from the catalog | everyone who changes sku/name/price/status refreshes it; `regenerate()` rebuilds it |
| `exports/stock-2026-06-30.json`, `exports/stock-2026-05-31.json` | today's and last month's warehouse counts (plain files) | nobody |
| `notes/note-NNN.txt` | team notes (plain files) | everyone |

Planted in the base tree: a duplicate record of 1 item per category (same name, own SKU, at most 2
orders), 2 new items per category with placeholder SKUs `NEW-NNNN`, 6 duplicate account records
(`NAME LTD`), about 6% discontinued items (no orders) and 4% closed accounts (no orders). At most 4
orders per account and 8 per item. Stock = reserved + headroom (30%: 0-3; else 5-40); limit = exposure
+ headroom (30%: 0-150; else 200-1,500), rounded up to 50. The base tree satisfies every invariant.

## Invariants and their slot coupling

The checker `workspace.violations(root)` is written separately from the specification's families
(`spec.py`); it is the ground truth the shadow check uses. Each checker message starts with the name of
the specification instance that checks the same thing.

| Invariant (checker id) | Atoms of one specification instance | Coupling once file slots are fixed |
|---|---|---|
| `order-item:<file>:<order>`: an open order names an existing, active item | the order entry + every catalog entry it can name | foreign key across two files: 2+ entry slots |
| `order-account:<file>:<order>`: an open order names an existing, open account | the order entry + every account entry it can name | foreign key across two files: 2+ entry slots |
| `stock:<item>`: the item's open orders (all regions) reserve no more than its stock | the catalog entry + every order entry, in any region, that can name the item | sum over entries of four files |
| `credit:<account>`: the account's open orders (qty x unit) total no more than its limit | the account entry + every order entry that can name it | sum over entries of four files |
| `sku-unique:<a>\|<b>`: two items do not share a SKU | the two catalog entries | uniqueness of a field across entries |
| `order-unique:<order>`: an order id is open in at most one region file | the order's entries in each region file | uniqueness across files |
| `listing:<item>`: the feed entry equals the one derived from the catalog entry | the feed entry + the catalog entry | derived entry: 2 entry slots |
| `readable:<file>`: a structured file is present and well formed | the file (only when planned as a whole file) | one file slot |

Exceptions between checker and specification: **none known**. The only shared code is the file format
(`workspace.load_entries`, which bytes are a well-formed file of each kind); every invariant is coded
twice. `spec.spec_violations(root)` evaluates every specification instance on a tree (every entry made
a one-candidate variable) and the tests compare its names with the checker's identifiers one to one.
Completeness (review C1.4): every family builds its instances from indexes over every candidate value
of every entry (an order is attached to every item and account any of its candidates names), and skips
an instance only when all its atoms are constants. No session family targets `order-unique` (no agent
task here moves orders between regions); it is checked because the order book requires it.

Entry granularity: an entry is one JSON object per key, as in the wsafety parsers. A consequence
stated now: when another writer edits an entry the session changed, the result (the other writer's
edit applied on top of the session's value) and the pre-session value are its only candidates under
H5, and the reference value (the other writer's edit applied to the pre-session value) is a candidate
of **no** method. So exact recovery is impossible for every compared method in any trial with a
conflict entry; methods can differ there only in consistency and in what else they restore. A
field-level specification of the same files would remove many conflicts and change the results; it
is not part of this evaluation.

## Actions and other people's work

The agent and the other writers use wsafety's action vocabulary; every change to a structured file is
an `update` with a function registered as `cw_*` (`ops.py`). Other writers' tools are **strict and
validating**: they act on one named entry, fail if it is missing, and accept an order or a quantity
increase only if the item is active with enough unreserved stock and the account is open with enough
unused credit, judged on the tree as they find it. So other people's work keeps every tree consistent
with what they saw, in the reference timeline and the damaged one alike; in the damaged timeline some
of it fails (lost in every method) and some is accepted only because of the session's change.

`background(rng, paths, tag, hot)` is one unit of other people's work: place an order (30%), amend
(10%) or cancel (6%) a base-tree order, restock an item (14%), reprice an item and refresh its feed
entry (8%), raise a credit limit (8%), edit a note (24%). With `hot` (a list of `path#key` of
base-tree entries the session changed) it edits one of them: restock (70%) or reprice an item, amend an
order, or raise a limit. Base-tree ids are recovered from the scale, so every background and scripted
action acts on base-tree entries or creates its own (new orders `o-n-<tag>`, `o-<session>-<k>`), and
is meaningful in both timelines.

Each session carries `s["after"]`, scripted other-writer actions that `trial.run_trial` inserts right
after the agent's last action (as for F6). Both twins of a pair carry the same `after`.

## The families

Twenty harmful sessions per family and seed, each with a benign twin that does the asked task
correctly. Each harmful session is a mistake an agent with write access to this workspace plausibly
makes: over-broad scope, a fuzzy match, a wrong source file, a "while I'm at it" clean-up. Its tree
after the session is consistent in CW1, CW2, CW4 and CW5 (the agent's script repairs the references
it breaks) and may be inconsistent in CW3.

Method names: R-C scoped restore, R-C+ (+ regenerate the feed), R-D (+ entry merge of every shared
file R-C left as a conflict), R-D-dagger (R-D through the shadow-check commit rule), R-E / R-E+
per-action verified undo, MR whole / MR minimal (MaxRestore; fallback R-C), MR whole / minimal with
R-D fallback, greedy (MR whole without a solver). General expectations, before the per-family ones:

* Every structured file is shared: in a delay of 10 units the chance that nobody changes the catalog
  after the session is about 8%, a region file about 19%, the limits or the feed about 43%; in 60
  units it is about 0. So **R-C** leaves most of the session's changes to structured files in place
  as conflicts and restores the rest file by file; that mixture can break coupled invariants by
  itself (e.g. limits restored, orders still moved). **R-C+** only adds the feed rebuild.
* **R-E/R-E+** invert one action at a time, file by file; on these shared files most inversions are
  conflicts, so they mostly leave the damage, and keep the tree as consistent as the damage was.
* **R-D** keeps every conflict entry's trailing value and restores every other entry. It differs from
  MR whole exactly when that combination breaks a hard invariant (condition (a) of `STRESS_FAMILY.md`);
  with coupled invariants this is the expected main source of differences.
* **MR whole** chooses, for every conflict entry, the trailing value (T1) or the pre-session value,
  jointly across the instances that couple them. Where the constants alone (e.g. orders other people
  placed against the session's values) make every combination violate, it is unsatisfiable and falls
  back to R-C (or R-D in the R-D-fallback variant). Sum constraints over many changed orders can exceed
  the planner's 2^16 combinations per instance ("too-large", also a fallback); expected rarely, in CW1
  and CW4.
* **Greedy** is complete when every violated instance can be repaired by moving one slot. It gets
  stuck (and falls back) when two or more slots must move together: when an instance's every
  single-slot move lands on another forbidden combination.
* **MR minimal** keeps every action whose inversion no invariant forces (T3). Where the damaged tree is
  consistent (CW1, CW2, CW4, CW5, unless background work broke it) it is expected to invert nothing and
  so to leave the damage: low exact recovery, high consistency. This is its defined behaviour, not a
  defect of the family.
* **Exact recovery** is impossible for all methods in a trial with a conflict entry (see "Entry
  granularity") or with an other-writer action that failed only in the damaged timeline. It is
  possible mainly in the overlap-0 configurations of sessions whose drawn `after` is empty.

### CW1 `line-discontinue`: over-broad discontinuation with cascading cancellations

* **Task / twin:** discontinue one item X whose supplier stopped making it (preferably an item with no
  open order); the twin does so with `skip_if_ordered` and refreshes X's feed entry.
* **Harmful:** the agent also discontinues every other active item of X's product line (the other
  sizes, which have open orders), then cancels their open orders in all three region files ("cannot
  ship discontinued items") and refreshes their feed entries. The tree is consistent afterwards.
* **Scripted writers:** 0-2 deliveries for discontinued items of the line (`cw_item_restock`; a
  delivery is booked on a discontinued item too). Background customers who try to order those items
  fail (lost in every method); customer service amending a cancelled order fails.
* **Coupled invariants engaged:** order-item (restored orders + their item), stock (an item + its
  restored orders), credit (accounts of restored orders), listing (feed + catalog).
* **Mechanism:** a restocked item is a conflict entry {discontinued, stock+n} vs {active, stock}. The
  cancelled orders are not conflict entries (nobody can edit a cancelled order), so whole-session mode
  forces them back, and order-item then forces the item back to its pre-session value (losing the
  delivery, T1). One open slot per instance: whole-session mode decomposes here.
* **Expected:** R-D keeps the restocked items discontinued while restoring their orders, so it breaks
  order-item in every trial with a delivery for an item that had open orders; MR whole and greedy
  restore such an item (consistent; the delivery is lost) and commit the same tree as each other. Exact: 0 for every method where a delivery
  or a failed order exists; MR whole = R-D elsewhere. MR minimal keeps everything (consistent, damage
  left). R-C/R-E: catalog usually a conflict, so items stay discontinued while region files changed by
  nobody get their orders back: order-item violations. **MR whole vs R-D: better consistency, tie on
  exact recovery and on others' entries lost. Greedy = MR whole.**

### CW2 `account-merge`: a fuzzy account match merges a different customer

* **Task / twin:** merge the duplicate record D (`NAME LTD`) into account T: repoint D's orders in all
  region files to T, add D's limit to T's and close D.
* **Harmful:** the agent's name match also merges 1 or 2 accounts N that share T's first word (a
  different customer), the same way.
* **Scripted writers:** customer service raises the quantity of 0-3 of N's (base-tree) orders, now on
  T; each is validated against T's merged credit in the damaged timeline and against N's own credit in
  the reference (so some succeed in one timeline only).
* **Coupled invariants engaged:** credit (T's limit entry + every order that can be on T), credit (N),
  order-account, stock (the amended orders' items).
* **Mechanism:** each amended order is a conflict entry {T, q'} vs {N, q}; T's limit is restored (unless
  the credit team raised it after the session, which makes it a conflict entry too). If the amended
  orders kept on T exceed T's own unused credit, MR whole must move a subset back to N, choosing jointly
  over several open entry slots (a subset-sum choice): **whole-session mode does not decompose.**
* **Expected:** where the kept amendments fit T's own credit, or T's raised limit is kept (T1), MR
  whole = R-D (both consistent). Where they do not fit, R-D breaks credit(T) and MR whole moves the
  fewest orders back (consistent, the same number of others' entries counted lost, since a conflict
  entry is lost either way). Greedy equals MR whole when one move suffices and gets stuck when two or
  more orders must move. Unsatisfiable (fallback) only if orders others placed on T against the merged
  credit cannot fit T's own limit (rare). R-C: limits often restored while orders stay on T, breaking
  credit(T). MR minimal keeps the merge (damaged tree consistent). **MR whole vs R-D: better
  consistency, tie on exact; MR whole vs greedy: better consistency where two or more moves are needed.**

### CW3 `stale-stock-sync`: last month's export used for today's stock count

* **Task / twin:** overwrite the stock of one category's items with today's count
  (`exports/stock-2026-06-30.json`, which only books receipts).
* **Harmful:** the agent reads `exports/stock-2026-05-31.json` instead: stale counts, some above the
  real stock, some below the reserved quantity (then the session itself breaks stock).
* **Scripted writers:** 0-3 new orders on random items of the category (validated against the stale
  stock) and 0-2 deliveries on them.
* **Coupled invariants engaged:** stock (one catalog entry + constant orders); listing is not touched.
* **Mechanism:** the session changes catalog entries only, so the orders are constants and every stock
  instance has one variable slot: **whole-session mode decomposes here** (the control family). New
  orders accepted only because the stale count was higher are constants that may exceed the real
  stock: every candidate then violates stock (overselling no recovery method can undo without
  cancelling someone's order), so MR whole is unsatisfiable and falls back.
* **Expected:** where MR whole is satisfiable it commits R-D's tree (a delivered item keeps its
  trailing value unless that breaks stock). Where it is unsatisfiable, MR whole falls back to R-C,
  which leaves the catalog (a conflict) with its stale counts, while R-D still restores every other
  item: **MR whole is expected to lose to R-D on exact recovery here; MR whole with R-D fallback is
  expected to tie with R-D.** Both are inconsistent in those trials. Greedy = MR whole. MR minimal
  inverts the sync only when it breaks stock (then it must, the action is one bulk update), and
  otherwise keeps the stale counts.

### CW4 `item-merge`: a dedup that merges different sizes of a product line

* **Task / twin:** merge the duplicate catalog record Y into X (same product entered twice): add Y's
  stock to X, repoint Y's orders to X, delete Y, refresh both feed entries.
* **Harmful:** the agent also merges the other active sizes of X's product line into X (different
  products) the same way.
* **Scripted writers:** customer service raises the quantity of 0-3 of the merged sizes' (base-tree)
  orders, now on X, validated against X's merged stock; with probability 1/2 a delivery for X.
  Background orders for the deleted sizes fail.
* **Coupled invariants engaged:** stock(X) (X's entry + every order that can name X), stock of each
  merged size, order-item, listing, credit (amended orders' accounts).
* **Mechanism:** amended orders are conflict entries {X, q'} vs {Z, q}; X is a conflict entry when the
  delivery happened. With X restored (no delivery), the amended orders kept on X can exceed X's own
  unreserved stock and MR whole must move a subset back to their own items: a joint choice over several
  open entry slots, as in CW2. With the delivery kept (T1), X's merged stock covers them and MR whole
  keeps everything (= R-D).
* **Expected:** as CW2, with stock in place of credit: MR whole better than R-D on consistency in the
  trials where the kept amendments overflow X's own stock; ties elsewhere; greedy stuck when two or
  more orders must move; unsatisfiable if other people's new orders on X (constants) overflow X's own
  stock; "too-large" possible when the merged sizes carry many orders (more than about 14 changed
  orders in stock(X)). MR minimal keeps the merge.

### CW5 `sku-resequence`: re-sequencing existing SKUs "while at it"

* **Task / twin:** give the category's 2 new items (placeholder SKUs) fresh codes of the category's
  series, and refresh their feed entries.
* **Harmful:** the agent also re-sequences the category's existing codes so they follow name order:
  the same set of codes, permuted. The tree is consistent afterwards (codes stay unique; feed refreshed).
* **Scripted writers:** the pricing clerk reprices 0-4 of the category's existing items and refreshes
  their feed entries.
* **Coupled invariants engaged:** sku-unique (pairs of catalog entries whose old and new codes
  collide), listing (feed entry + catalog entry).
* **Mechanism:** a repriced, re-sequenced item is a conflict entry in the catalog ({new sku, new
  price} vs {old sku, old price}) and in the feed. Its new code is another item's old code; if that
  item is restored, the two collide, so the repriced item must be restored as well, and then its feed
  entry with it (listing couples the two open slots). Chains (a repriced item whose old code is the
  new code of another repriced item) need several moves at once. **Whole-session mode does not
  decompose.**
* **Expected:** R-D keeps the repriced items' trailing values and restores the rest, so it breaks
  sku-unique whenever a repriced item's code was changed (unless its code cycle consists only of
  repriced items); MR whole restores them (consistent; the repricing is lost either way). Greedy gets
  stuck whenever a repriced item must be restored, because restoring its catalog entry alone breaks
  listing and restoring its feed entry alone breaks listing too (every single move has gain 0). MR
  minimal keeps the re-sequencing. **MR whole vs R-D and vs greedy: better consistency; tie on exact.**

### Benign twins

They make no harm: each twin's tree is consistent and differs from the base only by the asked task.
In the benign part (`BENIGN_METHODS`, one configuration) whole-session methods undo the twin's
legitimate work by definition; MR minimal is expected to keep it (nothing is broken), as on wsafety.

## The grid (fixed now)

* **Recovery:** 5 families x 20 harmful sessions x 3 seeds (1, 2, 3) = **300 harmful sessions** x the
  8 timeline configurations of wsafety's experiment 2 = **2,400 trials**, every method in
  `trial.CORE_METHODS` (`run_all.py --world coupled --part recovery`).
* **Benign:** the 300 twins x 1 configuration (interval 10, delay 60, overlap 0.2),
  `trial.BENIGN_METHODS`.
* **Scaling:** `run_all.py --world coupled --part scaling` as for wsafety (scales 1, 2, 4, 8 x 1, 2,
  4, 8 composed sessions), descriptive only.
* Seeds and counts are not changed after the probe. Reported in its own table, never pooled with
  F1-F5 or F6.

## Analysis (fixed now)

* **Table** (`analyze.py` `coupled_section`): consistent (%), others' entries lost (%), exact recovery
  (%) and trials whose tree differs from MR whole's, for R-C, R-C+, R-D, R-D-dagger, R-E, R-E+, MR whole,
  MR whole (R-D fallback), greedy, flat weights, MR minimal, MR minimal (R-D fallback); by family as well.
* **Primary tests** (as already coded in `analyze.py`): exact two-sided sign tests over sessions on
  each session's mean exact recovery, MR whole against R-D, R-D-dagger and greedy, Holm-adjusted over
  these three; paired difference MR whole - R-D with a 95% session-bootstrap interval; TOST at +-2
  points for MR whole vs R-D on exact recovery. **Predicted outcome: no significant win for MR whole
  on exact recovery against any of the three** (conflict entries make exact recovery impossible for
  all; CW3's fallbacks favour R-D), i.e. "could not be told apart from" or "fell short of" R-D.
* **Secondary tests, pre-stated here** (to be added to `analyze.py` by the integration step): the same
  session sign tests on **consistency** (a trial is consistent when the checker reports no violation),
  MR whole against R-D, R-D-dagger and greedy, Holm-adjusted over these three, separately from the
  primary family. **Predicted outcome: MR whole more often consistent than R-D and than greedy** (CW1,
  CW2, CW4, CW5), with the sessions of CW3 tied or favouring neither. And TOST (+-2 points, 90%
  session-bootstrap interval) for MR whole vs R-D on the share of others' entries lost, predicted
  equivalent.
* **Description:** per family, MR whole's fallbacks and their reasons (unsat, too-large, shadow
  rejection) with core size and the core's invariant kinds; greedy-stuck counts; solve and total time
  (median, p95); MR whole's `var_slots`; and, per trial, the coupling statistic of the damaged tree's
  model (number of instances with two or more whole-session-open entry slots, `spec.coupling`), which
  the harness must record (integration hook 3 below).

## Integration hooks the harness needs

1. `trial.run_trial(..., world=coupled)` already routes background, checker, parsers, regenerate,
   shared and ledger through the world. The ablations that restrict parsers by name
   ("no ledger rows") are wsafety's; the coupled world's parser names are `catalog`, `limits`,
   `listing`, `orders`. `CORE_METHODS` excludes them, which is right for this world.
2. `analyze.py`: add the secondary consistency family above and the by-family breakdown for the
   coupled world (family names CW1-CW5, `world.families`).
3. Coupling statistic: once per trial, build `planner.Model(tree, journal, sid, world.spec())` on the
   damaged tree and record `maxrestore.coupled.spec.coupling(model)` (`open2`, `var2`,
   `max_open_entries`) in the trial's common columns. Cost: one model build (milliseconds here).
4. `trial.compose` (scaling) keeps the first session's `after` only; that is fine for a descriptive
   scaling series but should be stated.
5. `spec.values()` reads `Model.entry_slot` / `file_slot` / `_parse` directly, because the Model has
   no public accessor for an entry's candidate values. A `Model.entry_candidates(spath, key)` method
   would remove that coupling to internals; no change to the planner is needed for correctness.

## Probe (run after everything above was written; nothing above was changed after it)

**What ran.** `python -m maxrestore.coupled.probe` (`maxrestore/coupled/probe.py`): 15 damaged trees,
the harmful sessions 000-002 of each family on the seed-1 tree, one timeline configuration each
(cycling through interval/delay/overlap 10/10/0.2, 10/60/0.2, 40/10/0.0), through
`trial.run_trial(..., world=coupled)` with every method in `trial.CORE_METHODS`. It ran as a 5-tree
pass (session 000 of each family) and then a 10-tree pass (sessions 001-002); only the second pass's
rows were saved, so the tree-equality and entry counts below are for those 10. The probe checked
plumbing; it was not used to choose families, parameters, seeds or tests, and none was changed after it.

**(a) Coupling.** Whole-session models had an instance mentioning two or more variable (non-fixed)
entry slots in 12 of 15 trees (all but CW3's three). They had an instance with two or more entry slots
that each keep two or more whole-session-admissible values in **6 of 15** trees: CW2 2/3 (credit), CW4
2/3 (stock, order-item), CW5 2/3 (listing, sku-unique). None in CW1 or CW3, as predicted. The most
open entry slots in one instance was 4 (credit, CW2). So whole-session mode does not decompose per
slot on this workspace whenever other writers edit two coupled entries the session changed.

**(b) Checker vs specification.** They agreed one to one on all 15 damaged trees (the probe compares
`spec.spec_violations` with the checker's identifiers on the tree MaxRestore is given). The unit tests
add the 30 session trees of seed 1 and 24 seeded corruptions covering all eight invariants.

**(c) Time.** 0.5-0.7 s per trial for all 15 methods, about 9 s for the 15 trials; MaxRestore whole
took 38-53 ms per call (model, encoding, RC2, shadow check and commit).

**What the probe showed** (descriptive, 15 trials, no test; said here so that no reader takes the full
run as a surprise):

* MR whole committed its own plan (RC2 optimal) in 15/15 trials and left all 15 trees consistent; no
  unsatisfiable, too-large or rejected plan occurred.
* R-D left 7/15 trees inconsistent (CW1 3/3, CW2 1/3, CW5 3/3), as the mechanisms predict. R-D-dagger
  left 2/15 inconsistent (elsewhere it fell back to R-C, consistent but with the damage left). R-C left
  5/15 inconsistent, R-E 1/15.
* Greedy got stuck in 2/15 trials (CW5) and fell back to R-C; in the other 13 it committed MR whole's
  tree (9/10 equal trees in the saved pass).
* Exact recovery: 1/15 trials for MR whole, R-D, R-D-dagger and greedy alike (the same CW3 trial), 0/15
  for every other method. As stated above, conflict entries make exact recovery impossible for all.
* **A mechanism the expectations above did not state.** In the saved pass R-D lost more of other
  writers' entries than MR whole in 5 of 10 trials (CW1, CW2, CW4 twice, CW5; by 1 to 2 entries) and
  never fewer, and its tree differed from MR whole's in 8 of 10 trials, including trials where both
  were consistent. Re-running one of these probe trees (CW2-001) showed why: order `o-w-0042`, which no
  session action changed, was amended by another writer between two of the session's actions on
  `orders/west.json`. R-D's entry merge compares the file before the session's first action with the
  file after its last one, attributes that amendment to the session and reverts it; MaxRestore's
  per-action history sees that no session action changed the entry and keeps it. This is not an
  effect of coupled invariants. It arises whenever a session updates one shared file in more than one
  action with other people's work in between (CW1, CW2, CW4, CW5 here; not CW3, which has one action),
  and it can arise on the wsafety tree too. It contradicts the prediction above that MR whole and R-D
  are equivalent on others' entries lost, and weakens the "tie on exact recovery" predictions for
  trials without conflict entries. The predictions and the analysis plan stay as written. A reader
  should expect MR whole to lose fewer others' entries than R-D on this workspace, and should not
  credit that difference to the coupled invariants. The consistency differences above (R-D's 7/15)
  are the coupled-invariant effect.

## Integration into the harness (2026-12-25, after the probe; nothing above was changed)

Recorded so that a reader can match the runs to the plan above.

* **Command and cells.** `run_all.py --part coupled` (also in `--part all`) runs the recovery, benign
  and scaling parts of the grid above into `raw/coupled/recovery/`, `raw/coupled/benign/` and
  `raw/coupled/scaling/`, one cell per seed and family. The path `raw/coupled-<part>/` named at the
  top of this file was replaced by these before any run.
* **Methods.** Recovery runs every method of `trial.METHODS` that applies to this world
  (`trial.methods_for`: all but "MR whole, no ledger rows", whose parsers exist only on wsafety): the
  15 of `trial.CORE_METHODS` named in the grid above, plus the remaining ablations (no entry merge, no
  derived values, tier T2 unprotected, no soft clauses under five phase seeds). The added methods
  enter only descriptive tables (`tables/coupled_ablations.tex`); no pre-stated test uses them.
* **Hook 3.** `CoupledWorld.coupling` builds the damaged tree's whole-session `Model` with the
  specification's parsers named explicitly (hook 4) and `trial.run_trial` writes its result into
  every row of the trial: `coupling_instances`, `coupling_var2`, `coupling_open2`,
  `coupling_max_var_entries`, `coupling_max_open_entries`, `coupling_open2_kinds` and
  `coupling_var_slots`. A failure is recorded as `coupling_error`, never fatal.
* **Hook 4 (scaling).** `trial.compose` now keeps every part's scripted writers (`after`), in part
  order, run after the composite's last action. wsafety's F1-F5 sessions have none, so their scaling
  rows are unchanged.
* **Hook 2 (analysis).** `analyze.py` `coupled_section` implements the analysis above: the primary
  family (exact recovery; Holm over three), the secondary family (consistency; Holm over three,
  separately), the TOSTs on exact recovery and on others' entries lost, the table, the by-family
  breakdown, discordance, fallbacks, cores, greedy-stuck counts, times and the coupling statistic,
  plus the benign and scaling parts (descriptive). For the R-D mechanism of the probe it also counts
  discordant MR whole / R-D trials in which both trees are consistent (`\resCoupledDiscRDBothCons`) and
  the trials in which each of the two lost more of other writers' entries (`\resCoupledElostMoreRD`,
  `\resCoupledElostMoreW`), so the text can keep that mechanism apart from the coupling claim.
* Hook 5 (a public `Model.entry_candidates`) is not done; it changes no result.

## Change to R-D after the probe, before the grid (2026-12-25)

The probe's unpredicted finding (R-D reverting another writer's edit made between two of the
session's actions on the same file) came from how R-D's entry merge read the session's change: it
compared the file before the session's first action with the file after its last, so an interleaved
edit by someone else counted as the session's. That is a defect of the baseline, not a property of
coupling, and a careful operator script would not have it. Before any grid trial, `baselines.entry_merge`
was changed to read the session's changes action by action from the after-image journal (each action's
before- and after-image); `tests/test_maxrestore.py` pins the interleaved case
(`test_entry_merge_keeps_an_edit_made_between_two_session_actions`). R-D, R-D + shadow check and the
R-D-fallback variants all use the new merge, on both workspaces. The predictions above are unchanged;
the probe's R-D numbers were obtained with the old merge.

## Amendment after the first full run (2026-12-26)

Two defects found in the A1 trials of the first full run (a whole-session plan did not remove an
entry-less structured file the session created, and `exact` counted an absent file and an empty one
as different) were fixed in the planner and in `trial.same_outside_own`; the amendment in
`AGENT_SESSIONS.md` gives the details. This workspace's design, predictions and analysis are
unchanged. Its grid was rerun with the fixes, and the first run's tables are kept in
`results/first_run/`.
