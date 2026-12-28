# Companion: MaxRestore — undo planning as MaxSAT

Code and results for the paper *Undo Planning as MaxSAT: Scoped Recovery for Data That AI Agents
Change*. Every number in the paper's Experimental Results section is produced by
`experiments/run_all.py` and turned into the paper's tables by `experiments/analyze.py`; nothing is
typed in by hand.

**Deposit.** Archived on Zenodo under the concept DOI [10.5281/zenodo.25712956](https://doi.org/10.5281/zenodo.25712956) (always resolves to the latest version; v1.0.1: [10.5281/zenodo.25712957](https://doi.org/10.5281/zenodo.25712957)). Source mirror: <https://github.com/divya0795/undo-planning-maxsat-companion>.

## Status

The full run has been executed on the author's Mac Studio (Apple M5 Max, 16 workers): a first run on
2026-12-26, then, after a planner and measure defect it surfaced in the A1 agent sessions was fixed
(amendment in `experiments/AGENT_SESSIONS.md`), a complete rerun on 2026-12-26/27. The paper's numbers
are the rerun's: `results/raw.tar.gz` (unpack with `tar xzf results/raw.tar.gz -C results`),
`results/run.log`, `results/run-*.json`. The first run is kept whole in `results/first_run/`, and
`experiments/first_run.py` compares the two trial by trial (`results/first_run/changes.md`).
`--quick` smoke runs (about a minute per cell) check the plumbing only; their output is not the
source of any number, table or example in the paper.

## What is in it

| Path | What it holds |
|---|---|
| `maxrestore/spec.py` | The workspace specification: entry-level parsers (document index, records manifests, SQLite ledger rows) with `governing`/`derive` hooks, and six typed invariant families (`Covers`, `Refers`, `Cites`, `Sealed`, `LedgerValid`, `Readable`); the checker the shadow copy uses is part of the `Spec` |
| `maxrestore/journal.py` | A change journal that also stores after-images |
| `maxrestore/planner.py` | Slots and candidates, the weighted MaxSAT encoding (four lexicographic tiers), RC2 solving with a 60 s limit, deletion-minimized unsatisfiable cores, plan materialization, validation on a shadow copy, commit, and the fallback after unsat / too-large / timeout / error / shadow rejection |
| `maxrestore/baselines.py` | Scoped restore (R-C), scoped restore + regeneration of derived metadata (R-C+), scoped restore + entry-by-entry merge + regeneration (R-D), per-action verified undo (R-E, our implementation of the idea behind EvoUndo), R-E with regeneration after each tentative inversion (R-E+), and R-D-dagger (`shadow_checked`: R-D committed through MaxRestore's shadow-check rule against R-C, which separates the value of validating before commit from the value of the solver) |
| `maxrestore/world.py` | The workspace interface (tree generator, sessions, other people's work, checker, specification, regeneration, ledger) and `WsafetyWorld`, the default; `get_world(name)` loads another world from `maxrestore/<name>.py` or the package `maxrestore/<name>/` |
| `maxrestore/coupled/`, `experiments/COUPLED_WORKSPACE.md`, `tests/test_coupled.py` | The second workspace, whose invariants couple variable entry slots (families CW1-CW5, its specification, checker and pre-registered grid and analysis plan); its world records a per-trial coupling statistic (`coupling_*` columns) |
| `maxrestore/trial.py` | One recovery trial: the timeline (wsafety's, with the world's background work), the damaged state, every method, every measure; for each committed minimal-mode plan, a replay of only its flagged inversions through the journal (`flag_replay_match`) |
| `experiments/run_all.py` | All experiments, resumable, one CSV and one log per cell |
| `experiments/analyze.py` | Tables (`../tables/*.tex` for the paper, the same files in `results/tables/` for the companion, including those the paper cites but does not print, and `results/tables.md`) and the numbers quoted in the text (`../tables/numbers.tex`) |
| `experiments/studio_run.sh` | Starts the full run on the Mac Studio |
| `tests/test_maxrestore.py` | 37 unit and end-to-end tests, including tier T1 on the current tree, core minimization, minimal mode, the fallback on too-large, timeout and error statuses (the last two with `solve()` stubbed), one mechanism test per F6 rule, the same planner on a second, toy specification (a static site with a sitemap), rows of the world interface pinned to the values the code gave before it existed, a probe world that checks every hook is used, the R-D fallback, R-D-dagger and the flag replay, the two A1 regression tests (a file the session created and left with no entries; an absent file has no entries), and the analysis rules (TOST, verdict words, two-level bootstrap, every macro the paper uses defined in placeholder mode) |
| `tests/test_agent_sessions.py`, `maxrestore/agent_sessions.py`, `experiments/record_agent_sessions.py`, `experiments/run_llm.sh` | Sessions recorded from a real tool-using LLM agent (family A1, reported apart); see `experiments/AGENT_SESSIONS.md` |
| `tests/test_integration.py` | 14 tests of the `coupled` and `agents` parts: methods per world, every macro name letters only, the coupling columns, one cell of each part end to end (mock recordings), the analysis of both parts (pending is `\TBD`, never zero; the pre-stated coupled families; the counts-only rule) and their completeness checks |
| `proofs/proofs.tex`, `proofs/proofs.pdf` | Proofs supplement: the full statements and proofs of Propositions 3.1, 3.3, 3.4 and 3.6 and Observations 3.2 and 3.5, which the paper shortens, and the full definition of exactness (built from the paper's `references.bib`) |
| `experiments/first_run.py` | The first full run against the rerun after the A1 amendment (`experiments/AGENT_SESSIONS.md`): writes `../tables/first_run.tex` (`\resFirst...` macros: the first run's A1 numbers and, per part, the method-trials whose committed tree or exact flag changed) and `results/first_run/changes.md` |
| `results/first_run/` | The first full run, kept as it was: `raw.tar.gz`, `numbers.tex`, `tables/`, `tables.md`, `run.log`, `run-*.json` |
| `results/raw.tar.gz` | The rerun's `raw/` (the numbers in the paper); unpack with `tar xzf results/raw.tar.gz -C results` before running `analyze.py` or `first_run.py` |
| `results/` | `raw/<part>/*.csv` (the second workspace: `raw/coupled/{recovery,benign,scaling}/`; A1: `raw/agents/{recovery,benign}/`, each recovery CSV with a `.json` of recording counts), `logs/<part>/*.log`, `run-*.json` (versions, platform, SHA-256 of every source file, and wall time summed over resumed invocations), `tables/*.tex`, `tables/scaling_fig.csv` |

## Dependency: the write-safety test set

The trials run on the author's write-safety release, `wsafety` v0.1.0 (a seeded synthetic tree of
1,262 files with checkable invariants, 300 harmful agent sessions in five families with benign twins,
and the recovery timeline of its experiment 2). It is not copied here: it is archived on Zenodo
(DOI [10.5281/zenodo.25717573](https://doi.org/10.5281/zenodo.25717573)) and mirrored at
<https://github.com/divya0795/agent-write-safety> (tag `v0.1.0`); pass its path with `--wsafety`.
`run-*.json` records the SHA-256 of each of its source files, so a run can be matched to the exact
version used; the archived v0.1.0 matches the hashes recorded for the paper's runs.

Python 3.9 or newer; the only other package is PySAT (`requirements.txt`).

## Reproduce

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
WSAFETY=~/git/agent-write-safety .venv/bin/python -m unittest discover -s tests     # 72 tests, about 1 min
.venv/bin/python experiments/run_all.py --wsafety ~/git/agent-write-safety --quick --workers 5  # a few minutes
.venv/bin/python experiments/run_all.py --wsafety ~/git/agent-write-safety --quick --part coupled
PY=.venv/bin/python MOCK=1 experiments/run_llm.sh qwen2.5-7b-instruct                  # mock A1 recordings in /tmp
.venv/bin/python experiments/run_all.py --wsafety ~/git/agent-write-safety --quick --part agents \
    --agent-sessions /tmp/maxrestore-agent-mock.XXXX --agent-models mock-qwen2.5-7b-instruct
```

The full run (on the Mac Studio; see `experiments/studio_run.sh` for the copy-run-copy-back commands):

```
QWEN_GGUF=... LLAMA_GGUF=... sh experiments/studio_run.sh ~/idea4201/agent-write-safety   # grid, record, agents, analyze
python3 experiments/analyze.py --wsafety-results ~/git/agent-write-safety/results   # after copying results/ back
```

`unittest discover` runs 72 tests: `tests/test_maxrestore.py` (37), `tests/test_coupled.py` (11),
`tests/test_agent_sessions.py` (10) and `tests/test_integration.py` (14).
`studio_run.sh` runs four stages in order: the grid (`run_all.py --part all`: recovery, benign,
scaling, stress and coupled), the A1 recordings (`run_llm.sh` for each model; the llama-server must be
started first, which the script does when `QWEN_GGUF` and `LLAMA_GGUF` name the two GGUF files, and
otherwise it stops after the grid and says what to run), the `agents` part, and `analyze.py` as a
completeness check. `STAGES="agents analyze"` runs only some stages; every stage is resumable.
The quick run's parts took, in one process on an Apple M3 Pro: recovery about 1.1 min per family cell
(5 cells), benign about 25 s in all, stress (F6) about 1.1 min, scaling about 10 s. The quick `coupled`
part took about 50 s of CPU in all (1-2 s per recovery trial with all 28 methods, about 0.45 s per benign
trial); the quick `agents` part with mock recordings about 45 s (two A1 trials per model, as costly as an F1-F5
trial). Wall times on the laptop are not reliable: it entered deep idle during runs, which stretched
some trials to about 16 minutes of wall time at 2% CPU.

Expected run time is one to a few hours on 16 workers (an estimate from laptop smoke timings: about
16 s per recovery trial with all 29 methods and variants in one process, much of it file I/O, so
the speed-up from more workers is less than linear; the scale-8 trees of the scaling part are the
slowest cells). The `coupled` part adds 2,400 recovery trials at about 1-2 s each in one process (well
under an hour on 16 workers), 300 benign trials and its scaling series. The `agents` part costs about
16 s per trial in one process, i.e. (harmful A1 recordings) x 8 trials per model, up to 198 x 8 = 1,584
per model; the recordings themselves (396 sessions, up to 30 model calls each) were not timed on the
laptop, since no model runs there. The run is resumable, and every count is a function of the seeds and the code except in
trials that reach the 60 s limit (solver timeouts and cut-off cores, counted by `analyze.py`), whose outcome
can depend on machine and load; when those counts are 0 a rerun reproduces every count exactly. Times
depend on the machine.

## Experiments

| Part | Trials | Methods |
|---|---|---|
| `recovery` | every harmful session (3 seeds x 5 families x 20) in each of wsafety's 8 timeline configurations (snapshot interval 10/40, delay 10/60, overlap 0/0.2): 2,400 | R-A full restore, R-B snapshot rollback, R-C scoped restore, R-C+, R-D, R-D-dagger (R-D through the shadow-check rule), R-E, R-E+, MaxRestore whole and minimal, MaxRestore whole and minimal with R-D as the fallback, and the ablations: whole-session mode without entry merge, ledger rows or derived values, with flat weights, greedy (no solver), and without soft clauses (five random-phase seeds); minimal mode with flat weights, with tier T2 merged into T4, and without soft clauses (five seeds): 29 in all |
| `benign` | every benign twin (300), interval 10, delay 60, overlap 0.2 | R-C, R-D, R-D-dagger, MaxRestore whole and minimal with either fallback |
| `scaling` | tree scale 1/2/4/8 x sessions composed of 1/2/4/8 harmful sessions x 3 seeds x 5 | R-C, MaxRestore whole and minimal |
| `stress` | **F6, a constructed family, reported separately and never pooled with F1-F5** (`maxrestore/stress.py`; its six construction rules, written before any F6 trial ran, and the rules dropped and why, are in `experiments/STRESS_FAMILY.md`): sessions in which invariants compete for a slot, each followed by scripted other-writer actions (`s["after"]`, inserted by `trial.run_trial` right after the session). 4 per rule x 6 rules x 3 seeds = 72 sessions x the 8 configurations: 576 trials, in `raw/stress/seed<s>-F6.csv`; `analyze.py` reports them only in their own table (`tables/stress.tex`, `\resStress...` macros) with their own pre-stated tests | every method in `trial.METHODS`, as `recovery` |

| `coupled` | **the second workspace, reported apart** (`maxrestore/coupled/`; design, families CW1-CW5 and the grid and analysis plan, fixed before any trial, in `experiments/COUPLED_WORKSPACE.md`): 5 families x 20 harmful sessions x 3 seeds = 300 sessions x the 8 configurations = 2,400 trials (`raw/coupled/recovery/`); the 300 benign twins in the benign configuration (`raw/coupled/benign/`); the scaling series on the coupled trees (`raw/coupled/scaling/`, descriptive) | recovery: every method of `trial.METHODS` that applies to the world (`trial.methods_for`: all but "MR whole, no ledger rows", 28); benign and scaling as above |
| `agents` | **A1, sessions recorded from real LLM agents, reported apart and per model** (`experiments/AGENT_SESSIONS.md`): run only when named and only for recordings that exist (`--agent-sessions`, default `results/agent_sessions/`); per seed and model, every harmful recording x the 8 configurations (`raw/agents/recovery/seed<s>-A1-<qwen,llama>.csv` plus its `.json` of recording counts) and every benign recording in the benign configuration (`raw/agents/benign/`). With no recordings the part runs nothing and says so; `analyze.py` then prints every A1 number as `\TBD` | recovery: every method in `trial.METHODS`; benign: as `benign` |

`--world <name>` still runs the recovery, benign and scaling parts on another world into
`raw/<name>/<part>/`; `--part coupled` is that for the coupled world, all three parts at once.

The first 10 harmful sessions per family and seed are exactly wsafety's 1,200-trial recovery set, so
R-A, R-B and R-C on that subset reproduce the counts of wsafety's own recovery run (checked with `analyze.py --wsafety-results`).

## Measures

Against a reference tree (the same timeline without the session), per trial: **damage repaired**
(damaged files equal to the reference); **others' files lost** (files other people changed, and the
session's legitimate actions did not, that differ from the reference) with **collateral** files
(changed by no one, equal to the reference before recovery, different after it: changes recovery
itself made) counted separately; **others' entries lost**
(entries of shared files whose reference value differs from the base); **untouched entries changed**
(reference equals base, not legitimately changed by the session, but different afterwards: damage
left in place or rewritten state); **own entries lost**; **consistent** (the tree's checker reports
nothing); **exact recovery** (all damage repaired, consistent, every other file equal to the
reference, and shared files the legitimate actions changed equal to the reference on every entry
those actions did not change); ledger transactions missing; and MaxRestore's statistics (slots,
variables, clauses, instances, times, status, core and its size, fallback, shadow rejections).
wsafety's own measure of others' work lost (`others_lost`) is kept for the reproduction check.

Statistics (`analyze.py`, whose docstring states the whole plan, fixed before any grid trial): inference
is at the session level (trials of one session share it across the eight configurations). 95% bootstrap
intervals resample sessions, per method and for the paired differences; every paired difference also
gets a two-level interval that resamples tree seeds and then sessions within seeds (`...CItwo`). Holm
family of **eight** exact sign tests on session means: MaxRestore (whole) against R-C+, R-D, R-E and
R-E+ on exact recovery, against R-C+ and R-D on others' entries lost (the per-trial count, averaged
over the session's trials), and MaxRestore whole with the R-D fallback against R-D-dagger and against
R-D on exact recovery; tied sessions are counted for every comparison. Equivalence: two one-sided
tests with a margin of 2 percentage points, by the 90% session-bootstrap interval of the paired
difference, for MaxRestore whole vs R-D and MaxRestore whole (R-D fallback) vs R-D-dagger, on exact
recovery and others' entries lost. Verdict words for the abstract ("exceeded", "fell short of",
"matched", "could not be told apart from") follow a rule stated in the docstring. Trial-level McNemar
and sign counts are descriptive, uncorrected for clustering. Tree digests give the trials in which two
methods' final trees differ (`tables/discordance.tex`). F6 has its own two pre-stated session tests (MR
whole against R-D and against greedy, Holm over the two); its comparisons of the new methods are
descriptive. The second world has its own primary family of three (MR whole against R-D, R-D-dagger and
greedy on exact recovery, with TOST against R-D) and, separately, a secondary family of three on
consistency, with TOST against R-D on others' entries lost (`tables/coupled*.tex`, `\resCoupled...`). A1 has,
per model and for its total, a family of four (MR whole and MR minimal against R-D and R-C+ on exact
recovery); a model with fewer than 10 harmful sessions gets counts only (`tables/agents*.tex`,
`\resAgent...`). For minimal mode, `analyze.py` counts the committed plans whose flagged inversions,
replayed alone, do not give the committed tree (`tables/minimal.tex`, `\resReplay...`). The benign twins
give the false-alarm cost of each method, and of MaxRestore against R-D (`\resBenFalse...`). The
scaling figure (`tables/scaling_fig.tex`, pgfplots) plots median and 95th-percentile solve and total
times against tree scale and against the number of composed sessions; `\resScaleMaxWone` is the
largest lexicographic weight seen. Consistency against R-C holds by
construction and is reported as a verified property (`\resWorseW`). `analyze.py` exits with status 2,
writing nothing, unless `--allow-incomplete`, if the grid is incomplete: a missing cell in any part,
a cell with the wrong number of trials, a trial without every expected method, a quick run, or no
run metadata; the same for the second world's recovery, benign and scaling cells; and the A1 cells
named in the agents part's metadata, each with the trials its recording counts call for (A1 not run at
all is reported as pending unless `--no-agents`; mock recordings are flagged). Error rows of every part are counted (`\resNErrors`).

See also `AE_README.md` (artifact-evaluation walkthrough) and `claims-to-experiments.md` (every
number in the paper, the macro that prints it and the command that produces it).

## Provenance and licence

Independent work by the author; no employer code, data or designs. All data is synthetic and
generated from seeds. Code MIT, data CC BY 4.0 (`LICENSE`). Cite via `CITATION.cff`; the paper's Data
Availability statement is mirrored in `DATA_AVAILABILITY.md`.
