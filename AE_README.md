# Artifact evaluation: MaxRestore

For a reviewer who wants to check the paper's claims. The badges this artifact aims at are
**Available**, **Functional** and **Reusable**; **Results Reproduced** becomes possible once the full
grid has run and its results are released with the code.

## Status (read first)

The full run has been executed on the author's Mac Studio (Apple M5 Max, 16 workers): a first run on
2026-12-26, then, after a planner and measure defect it surfaced in the A1 agent sessions was fixed
(amendment in `experiments/AGENT_SESSIONS.md`), a complete rerun on 2026-12-26/27. The paper's numbers
are the rerun's: `results/raw.tar.gz` (unpack with `tar xzf results/raw.tar.gz -C results`),
`results/run.log`, `results/run-*.json`. The first run is kept whole in `results/first_run/`, and
`experiments/first_run.py` compares the two trial by trial (`results/first_run/changes.md`).
`--quick` smoke runs (about a minute per cell) check the plumbing only; their output is not the
source of any number, table or example in the paper. The smoke test below needs no Studio.

## Requirements

- Python 3.9 or newer; PySAT (`python-sat==1.9.dev27`, the only dependency, `requirements.txt`).
- The write-safety test set `wsafety` v0.1.0 (the author's own release, a separate repository: Zenodo
  DOI 10.5281/zenodo.25717573, <https://github.com/divya0795/agent-write-safety>, tag `v0.1.0`). Pass
  its path with `--wsafety` or the `WSAFETY` variable.
- Smoke test: any laptop, about 1 GB of memory. Full grid: a multi-core machine; the author uses 16
  worker processes on an Apple M5 Max. No GPU and no network for the grid. Only the A1 recordings
  (`experiments/AGENT_SESSIONS.md`) need a language model: `llama-server` with the two Q4_K_M GGUF
  models; the released recordings let a reviewer rerun the A1 trials without one.

## 1. Install (2 minutes)

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

## 2. Smoke test, Functional badge (a few minutes)

```
WSAFETY=/path/to/agent-write-safety .venv/bin/python -m unittest discover -s tests
.venv/bin/python experiments/run_all.py --wsafety /path/to/agent-write-safety --quick --workers 5 --out results-quick
.venv/bin/python experiments/run_all.py --wsafety /path/to/agent-write-safety --quick --part coupled --out results-quick
PY=.venv/bin/python WSAFETY=/path/to/agent-write-safety MOCK=1 experiments/run_llm.sh qwen2.5-7b-instruct
.venv/bin/python experiments/run_all.py --wsafety /path/to/agent-write-safety --quick --part agents --out results-quick \
    --agent-sessions /tmp/maxrestore-agent-mock.XXXX --agent-models mock-qwen2.5-7b-instruct
.venv/bin/python experiments/analyze.py --results results-quick --tables /tmp/maxrestore-tables --allow-incomplete
```

Expected: the 72 tests pass (`OK`; 37 in `tests/test_maxrestore.py`, 11 in `tests/test_coupled.py`,
10 in `tests/test_agent_sessions.py` and 14 in `tests/test_integration.py`, about 1 min); every cell of the quick run ends `done` (on an Apple M3
Pro, in one process: about 1.1 min per recovery cell, 25 s for the benign part, 1.1 min for F6, 10 s
for scaling; about 50 s of CPU for the quick `coupled` part; the mock recorder takes about 5 s and
prints the folder it wrote, which `--agent-sessions` names; about 45 s for the quick `agents` part);
`analyze.py` reports the number of tables and numbers written. The quick run uses seed
1, 2 sessions and 2 timeline configurations per cell, so its numbers are not the paper's (and the
grid is incomplete, hence `--allow-incomplete`; the mock A1 recordings are flagged as not a real run). `run_all.py --families F5` limits the recovery and
benign parts to some families, for a shorter check.

Two tests pin behaviour across changes of the code: `test_world_refactor_reproduces_rows` compares one
trial's rows with the values the code gave before the workspace interface (`maxrestore/world.py`)
existed, and `test_timeline_is_wsafetys` checks that the timeline consumes the random generator
exactly as wsafety's own harness does.

## 3. Full run, Results Reproduced (a few hours on 16 workers, plus the A1 recordings; estimate)

```
.venv/bin/python experiments/run_all.py --wsafety /path/to/agent-write-safety --workers 16       # recovery..coupled
# A1 recordings (needs llama-server; see experiments/AGENT_SESSIONS.md), or use the released recordings:
experiments/run_llm.sh qwen2.5-7b-instruct http://localhost:8080/v1 16384
experiments/run_llm.sh llama-3.1-8b-instruct http://localhost:8080/v1 16384
.venv/bin/python experiments/run_all.py --wsafety /path/to/agent-write-safety --workers 16 --part agents
.venv/bin/python experiments/analyze.py --wsafety-results /path/to/agent-write-safety/results
```

`experiments/studio_run.sh` runs these stages in this order on one machine, starting and stopping
`llama-server` for each model when `QWEN_GGUF` and `LLAMA_GGUF` are set. Temperature-0 recordings on
another server build need not be identical; the trials on released recordings are deterministic.

`run_all.py` is resumable: interrupt it and start it again, and finished cells are skipped. It writes
`results/raw/<part>/<cell>.csv` (the second world: `results/raw/coupled/<part>/`; A1:
`results/raw/agents/<part>/`), a log per cell, and `results/run-<parts>.json` with the versions, the processor and the SHA-256
of every source file of MaxRestore and of `wsafety`. The statistical plan (the Holm family of eight,
the two-point equivalence margin, the verdict-word rule, the two-level bootstrap, the second world's
primary and secondary families of three, and A1's per-model family of four with its counts-only rule) is
stated in the `analyze.py` docstring and was fixed before any grid trial ran. `analyze.py` rewrites
`../tables/*.tex`, `../tables/numbers.tex` and the companion copies in `results/tables/`; rebuilding the paper (`latexmk main_ws.tex` in the
parent folder) then shows the numbers.

### Tolerances

- **Counts and percentages** (repairs, losses, consistent and exact recovery, unsatisfiable cases,
  fallbacks, session and trial sign-test counts, discordance counts) are deterministic functions of
  the seeds and the code, except in trials that reach the 60 s limit (solver timeouts, and cores
  whose minimization was cut off: `\resTimeoutW`, `\resCoreCutW` and their minimal-mode twins), whose
  outcome can depend on machine and load. When those counts are 0, a rerun with the same `wsafety`
  digests must give every count **exactly**.
- **Bootstrap intervals** (one- and two-level, 95% and the 90% equivalence intervals) use a fixed seed
  and are also exact.
- **Times** (modelling, solve, total) depend on the machine; expect the medians to move with the
  processor's single-thread speed, and the ordering of families by time to hold.
- The reproduction check (`--wsafety-results`) compares R-A, R-B and R-C on wsafety's 1,200-trial
  subset with the counts of wsafety's own recovery run; it must report **0 mismatches**.

## 4. Reuse, Reusable badge

The planner's solver core carries no knowledge of the test tree; it uses wsafety's Tree and write
helpers, and `recover()` defaults to `wsafety_spec()` and `ws.violations`. A new workspace needs a `Spec`
(`maxrestore/spec.py`): parsers for its structured files (each exposes entries, a serializer and,
optionally, a derived value) and invariant instances over files and entries. To run the whole harness
on it, add a world (`maxrestore/world.py` states the interface: tree generator, sessions, other
people's work, checker, specification, regeneration, ledger; optionally a per-trial `coupling` hook) as
`maxrestore/<name>.py` or a package `maxrestore/<name>/` and pass `--world <name>` to `run_all.py`;
`maxrestore/coupled/` is the full example. `wsafety_spec()` is the
worked example, and `tests/test_maxrestore.py` (`SecondSpecification`) runs the same planner on a
toy static-site specification; `claims-to-experiments.md` maps each number in the paper to the code that produces it.

## How to cite

See `CITATION.cff`. The repository URL and archive DOI are added at deposit time.
