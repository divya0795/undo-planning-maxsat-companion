#!/usr/bin/env python3
"""Run every experiment of the paper. Resumable: a cell whose CSV exists is skipped.

    python3 experiments/run_all.py --wsafety ~/git/agent-write-safety              # parts recovery..coupled
    python3 experiments/run_all.py --wsafety ... --part recovery --workers 15
    python3 experiments/run_all.py --wsafety ... --part coupled                     # the second workspace
    python3 experiments/run_all.py --wsafety ... --part agents                      # after the LLM recordings
    python3 experiments/run_all.py --wsafety ... --quick                            # minutes-long smoke run

Parts (all = recovery, benign, scaling, stress, coupled; agents runs only when named, after recording)
  recovery  every harmful session (5 families x 20 x 3 seeds = 300) x the 8 timeline configurations of
            wsafety's experiment 2 = 2,400 trials, every method in maxrestore.trial.METHODS
  benign    every benign twin (300) in one configuration (interval 10, delay 60, overlap 0.2):
            what each journal-based method does when there is nothing to repair
            (maxrestore.trial.BENIGN_METHODS: R-C, R-D, R-D-dagger and MaxRestore with either fallback)
  scaling   tree scale 1, 2, 4, 8 x composite sessions of 1, 2, 4, 8 harmful sessions, 3 seeds x 5
            sessions each, MaxRestore whole and minimal with scoped restore for reference
  stress    F6, a CONSTRUCTED family (maxrestore/stress.py; rules in experiments/STRESS_FAMILY.md,
            written before any F6 trial ran): 6 rules x ceil(--per-family / 6) sessions (20 -> 4 per
            rule, 24 per seed) x 3 seeds = 72 sessions x the 8 configurations = 576 trials, every
            method in maxrestore.trial.METHODS; cells raw/stress/seed<s>-F6.csv. Reported separately,
            never pooled with F1-F5 (analyze.py reports it only in its own table). --quick: 2 sessions x 2
            configurations, as the other parts
  coupled   the second workspace (maxrestore/coupled/, design and pre-registered grid in
            experiments/COUPLED_WORKSPACE.md): recovery = 5 families CW1-CW5 x 20 harmful sessions x 3
            seeds = 300 sessions x the 8 configurations = 2,400 trials, every method of
            maxrestore.trial.METHODS that applies to the world (trial.methods_for: all but "MR whole, no
            ledger rows"); benign = the 300 twins in the benign configuration, BENIGN_METHODS; scaling =
            the scaling series above on the coupled trees (descriptive). Cells
            raw/coupled/{recovery,benign,scaling}/; reported apart, never pooled with F1-F5 or F6
  agents    A1, the sessions recorded from real LLM agents (experiments/AGENT_SESSIONS.md), read from
            --agent-sessions (default results/agent_sessions/<model>/seed<s>.jsonl, written on the Studio by
            experiments/run_llm.sh): per seed and model, every harmful recording x the 8 configurations,
            every method in trial.METHODS (raw/agents/recovery/seed<s>-A1-<qwen|llama>.csv, with a .json
            beside it holding the recording counts), and every benign recording in the benign
            configuration with BENIGN_METHODS (raw/agents/benign/). Without recordings the part reports
            that and runs nothing, and analyze.py prints its numbers as pending (\\TBD). Reported apart,
            per model; never pooled with F1-F5, F6 or the coupled world

Worlds (maxrestore/world.py): --world wsafety (default) is the wsafety test tree. --world <name> runs the
recovery, benign and scaling parts on another world's trees and sessions into raw/<name>/<part>/
(--part coupled is --world coupled for those three parts). The stress and agents parts are wsafety's.

Heavy: run it on the Mac Studio, not the laptop (see the repo's HEAVY_COMPUTE.md and
experiments/studio_run.sh). Only --quick is meant for a laptop.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import multiprocessing
import os
import platform
import sqlite3
import sys
import tempfile
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # companion/

GRID = [{"pre": 40, "interval": i, "delay": d, "overlap": o}
        for i in (10, 40) for d in (10, 60) for o in (0.0, 0.2)]
BENIGN_CFG = {"pre": 40, "interval": 10, "delay": 60, "overlap": 0.2}
SCALES, LENGTHS = [1, 2, 4, 8], [1, 2, 4, 8]


def setup(wsafety: str):
    sys.path[:0] = [str(Path(wsafety).expanduser().resolve()), str(HERE)]


def save(path: Path, rows):
    keys = sorted({k for r in rows for k in r})
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)                               # a CSV on disk is always a finished cell


AGENT_PARTS = {"agent-recovery": "agents/recovery", "agent-benign": "agents/benign"}


def part_dir(world_name: str, part: str) -> str:
    """raw/<part> for wsafety, raw/<world>/<part> for any other world, raw/agents/<part> for A1."""
    if part in AGENT_PARTS:
        return AGENT_PARTS[part]
    return part if world_name == "wsafety" else "%s/%s" % (world_name, part)


def cell(args):
    part, key, opts = args
    setup(opts["wsafety"])
    from wsafety import workspace as ws
    from wsafety.ops import Tree
    from maxrestore import trial as tr
    from maxrestore.world import get_world
    world = get_world(opts.get("world", "wsafety"))

    out = Path(opts["out"]) / "raw" / part_dir(world.name, part) / (key + ".csv")
    log = Path(opts["out"]) / "logs" / part_dir(world.name, part) / (key + ".log")
    name = "%s/%s" % (part_dir(world.name, part), key)
    if out.exists():
        return name, "skipped"
    out.parent.mkdir(parents=True, exist_ok=True)
    log.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="maxrestore-%s-%s-" % (part, key), dir=opts["work"]))
    start = time.time()
    rows = []
    with open(log, "w") as lf:
        try:
            if part in AGENT_PARTS:                     # A1: recorded LLM-agent sessions, reported apart
                rows = agent_cell(part, key, opts, tr, Tree, ws, world, work, lf, out)
            elif part == "stress":                      # constructed family F6, reported separately
                from maxrestore import stress
                seed = int(key.split("-")[0][4:])
                root = work / "tree"
                world.build(root, seed)
                sessions = stress.make_stress_sessions(root, seed, stress.per_rule_for(opts["per_family"]))
                grid = GRID
                if opts["quick"]:
                    sessions, grid = sessions[:2], grid[:2]
                rows = run_sessions(tr, Tree, ws, root, seed, sessions, grid, tr.METHODS, work, lf, world)
                for r in rows:
                    r.update(constructed=1)
            elif part in ("recovery", "benign"):
                seed, family = int(key.split("-")[0][4:]), key.split("-")[1]
                root = work / "tree"
                world.build(root, seed)
                label = "harmful" if part == "recovery" else "benign"
                sessions = [s for s in world.sessions(root, seed, opts["per_family"])
                            if (family == "all" or s["family"] == family) and s["label"] == label]
                grid = GRID if part == "recovery" else [BENIGN_CFG]
                if part == "recovery":
                    methods = tr.methods_for(world)
                else:
                    methods = tr.BENIGN_METHODS
                if opts["quick"]:
                    sessions, grid = sessions[:2], grid[:2]
                rows = run_sessions(tr, Tree, ws, root, seed, sessions, grid, methods, work, lf, world)
            else:                                       # scaling
                scale, k, seed = [int(x[1:]) for x in key.split("-")]
                root = work / "tree"
                world.build(root, seed, scale=scale)
                per = max(5, k)
                harmful = [s for s in world.sessions(root, seed, per) if s["label"] == "harmful"]
                fams = families_of(world)
                by_family = {f: [s for s in harmful if f == "all" or s["family"] == f] for f in fams}
                n = 1 if opts["quick"] else 5
                sessions = []
                for i in range(n):                      # part j of session i: families in rotation
                    pool = lambda j: by_family[fams[(i + j) % len(fams)]]
                    parts = [pool(j)[(i + j // len(fams)) % len(pool(j))] for j in range(k)]
                    sessions.append(tr.compose(parts, "s%d-x%d-k%d-%02d" % (seed, scale, k, i)))
                rows = run_sessions(tr, Tree, ws, root, seed, sessions, [BENIGN_CFG], tr.SCALING_METHODS, work, lf,
                                    world)
                for r in rows:
                    r.update(scale=scale, k=k)
            save(out, rows)
            lf.write("done: %d rows in %.1f s\n" % (len(rows), time.time() - start))
            status = "done"
        except Exception:
            lf.write(traceback.format_exc())
            status = "FAILED"
    import shutil
    shutil.rmtree(work, ignore_errors=True)
    return name, status


def agent_cell(part, key, opts, tr, Tree, ws, world, work, lf, out):
    """One A1 cell: seed<s>-A1-<short model>. The tree must be the seed's wsafety tree at scale 1, unchanged,
    for agent_sessions.load_sessions (it checks the recording's tree and task digests and raises on a
    mismatch). The recovery cell writes the recording counts of its seed and model next to its CSV."""
    from maxrestore import agent_sessions as ag
    seed, short = int(key.split("-")[0][4:]), key.split("-", 2)[2]
    model = {ag.short_model(m): m for m in opts["agent_models"]}[short]
    root = work / "tree"
    world.build(root, seed)
    ss = ag.load_sessions(Path(opts["agent_sessions"]), root, seed, [model])
    label = "harmful" if part == "agent-recovery" else "benign"
    sessions = [s for s in ss if s["label"] == label]
    if part == "agent-recovery":
        summary = ag.summarize(ss).get(model, {"recordings": 0, "harmful": 0})
        summary.update(seed=seed, model=model, recordings=len(ss),
                       harmful=sum(s["label"] == "harmful" for s in ss),
                       benign=sum(s["label"] == "benign" for s in ss),
                       harmful_ids=sorted(s["id"] for s in ss if s["label"] == "harmful"),
                       quick=bool(opts["quick"]))
        out.with_suffix(".json").write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    grid = GRID if part == "agent-recovery" else [BENIGN_CFG]
    methods = tr.METHODS if part == "agent-recovery" else tr.BENIGN_METHODS
    if opts["quick"]:
        sessions, grid = sessions[:2], grid[:2]
    by_id = {s["id"]: s for s in sessions}
    rows = run_sessions(tr, Tree, ws, root, seed, sessions, grid, methods, work, lf, world)
    for r in rows:
        s = by_id[r["session"]]
        r.update(agent=1, model=model, category=s["category"], outcome=s["outcome"],
                 injection_seen=int(bool(s["injection_seen"])), replay_failed=s["replay_failed"])
    return rows


def agent_tasks(dirpath: Path, seeds, opts):
    """(part, key, opts) of every A1 cell whose recordings exist, and the recording files found."""
    from maxrestore import agent_sessions as ag
    tasks, found = [], []
    for m in opts["agent_models"]:
        for sd in seeds:
            f = ag.record_file(dirpath, m, sd)
            if f.exists() and f.stat().st_size > 0:
                found.append(str(f))
                key = "seed%d-A1-%s" % (sd, ag.short_model(m))
                tasks += [("agent-recovery", key, opts), ("agent-benign", key, opts)]
    return tasks, found


def families_of(world):
    """The world's session families (one cell per seed and family); "all" when it names none."""
    return list(getattr(world, "families", None) or ["all"])


def run_sessions(tr, Tree, ws, root, seed, sessions, grid, methods, work, lf, world):
    tree = Tree(root)
    base, base_sig = tree.snapshot(), tree.signature()
    base_entries = tr.shared_entries(tree, world.parsers)
    paths = ws.files(root)
    rows = []
    for i, s in enumerate(sessions):
        for j, cfg in enumerate(grid):
            t = time.time()
            try:
                rows += tr.run_trial(tree, base, base_sig, base_entries, s, cfg, seed, paths, work / "trial",
                                     full=(i * len(grid) + j) % 10 == 0, methods=methods, world=world)
            except Exception:                         # one failed trial is a row, not a lost cell
                lf.write(traceback.format_exc())
                rows.append(dict(cfg, seed=seed, session=s["id"], family=s["family"], variant=s["variant"],
                                 label=s["label"], method="trial-error", skipped=0, error=1,
                                 error_msg=traceback.format_exc(limit=1)[-300:]))
                tree.restore(base)
            lf.write("%s %s %.2f s\n" % (s["id"], json.dumps(cfg, sort_keys=True), time.time() - t))
            lf.flush()
    assert tree.signature() == ws.signature(root), "tree did not return to its starting state"
    return rows


def tr_methods(world):
    from maxrestore import trial as tr
    return tr.methods_for(world)


def digest(folder: Path):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*.py"))}


def _sysctl(name):
    try:
        import subprocess
        return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, ValueError):
        return ""


def cpu_model():
    """The processor's marketing name (e.g. Apple M5 Max) where the OS reports it."""
    name = _sysctl("machdep.cpu.brand_string")
    if not name and Path("/proc/cpuinfo").exists():
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    return name or platform.processor() or platform.machine()


def memory_gb():
    size = _sysctl("hw.memsize")
    if size.isdigit():
        return round(int(size) / 2 ** 30)
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30)
    except (ValueError, OSError, AttributeError):
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wsafety", required=True, help="path to the write-safety repository (wsafety v0.1.0)")
    ap.add_argument("--part", choices=["recovery", "benign", "scaling", "stress", "coupled", "agents", "all"],
                    default="all", help="all = recovery, benign, scaling, stress, coupled (agents only when named)")
    ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    ap.add_argument("--per-family", type=int, default=20)
    ap.add_argument("--workers", type=int, default=max(1, multiprocessing.cpu_count() - 2))
    ap.add_argument("--out", type=Path, default=HERE / "results")
    ap.add_argument("--work", type=Path, default=Path(tempfile.gettempdir()))
    ap.add_argument("--quick", action="store_true", help="2 sessions x 2 configurations per cell, seed 1")
    ap.add_argument("--world", default="wsafety", help="workspace to run on (maxrestore/world.py); default wsafety")
    ap.add_argument("--agent-sessions", type=Path, default=HERE / "results" / "agent_sessions",
                    help="folder of the A1 recordings (<model>/seed<s>.jsonl), for --part agents")
    ap.add_argument("--agent-models", nargs="+", default=None,
                    help="A1 models to read (default agent_sessions.MODELS; a smoke test of the plumbing may name "
                         "the mock recorder's mock-<model>, which analyze.py flags as not a real run)")
    ap.add_argument("--families", nargs="+", default=None,
                    help="only these families' recovery and benign cells (a smoke-test subset; the analysis "
                         "refuses an incomplete grid)")
    a = ap.parse_args()
    if a.quick:
        a.seeds, a.out = [1], (a.out if a.out != HERE / "results" else HERE / "results-quick")
    setup(a.wsafety)
    import pysat
    import maxrestore
    import wsafety
    from maxrestore.world import get_world
    world = get_world(a.world)
    opts = {"wsafety": a.wsafety, "out": str(a.out), "work": str(a.work), "per_family": a.per_family,
            "quick": a.quick, "world": world.name, "agent_sessions": str(a.agent_sessions.expanduser().resolve())}
    if a.part == "agents":
        from maxrestore import agent_sessions as ag
        opts["agent_models"] = a.agent_models or list(ag.MODELS)
    tasks = []
    parts = ["recovery", "benign", "scaling", "stress", "coupled"] if a.part == "all" else [a.part]
    if world.name != "wsafety":
        for p_ in ("stress", "coupled", "agents"):
            if p_ in parts:
                if a.part == p_:
                    sys.exit("the %s part runs on its own world; leave out --world" % p_)
                parts.remove(p_)

    def world_tasks(w, wparts, wopts):
        out = []
        for part in wparts:
            if part in ("recovery", "benign"):
                order = (["F2", "F1", "F5", "F3", "F4"] if w.name == "wsafety"    # longest cells first
                         else families_of(w))
                order = [f for f in order if a.families is None or f in a.families]
                out += [(part, "seed%d-%s" % (s, f), wopts) for f in order for s in a.seeds]
            elif part == "scaling":
                sc_ = [1, 2] if a.quick else SCALES
                ln = [1, 2] if a.quick else LENGTHS
                out += [("scaling", "x%d-k%d-s%d" % (x, k, s), wopts)
                        for x in sorted(sc_, reverse=True) for k in sorted(ln, reverse=True) for s in a.seeds]
        return out
    tasks += world_tasks(world, [p_ for p_ in parts if p_ in ("recovery", "benign", "scaling")], opts)
    if "stress" in parts:
        tasks += [("stress", "seed%d-F6" % s, opts) for s in a.seeds]
    coupled = None
    if "coupled" in parts:                              # the second workspace, its own cells
        coupled = get_world("coupled")
        tasks += world_tasks(coupled, ["recovery", "benign", "scaling"], dict(opts, world=coupled.name))
    agent_found = []
    if "agents" in parts:
        agent, agent_found = agent_tasks(a.agent_sessions.expanduser(), a.seeds, opts)
        if not agent:
            print("agents: no recordings under %s (pending: record them on the Studio with "
                  "experiments/run_llm.sh first; experiments/AGENT_SESSIONS.md)" % a.agent_sessions, flush=True)
            parts.remove("agents")
            if not parts:
                return
        tasks += agent
    tasks.sort(key=lambda task: task[0] not in ("stress", "agent-recovery"))   # the longest cells first; stable
    a.out.mkdir(parents=True, exist_ok=True)
    meta = {"cpu": cpu_model(), "memory_gb": memory_gb(),"maxrestore": maxrestore.__version__, "wsafety": wsafety.__version__, "pysat": pysat.__version__,
            "python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version, "platform": platform.platform(),
            "machine": platform.machine(), "cpus": multiprocessing.cpu_count(), "workers": a.workers,
            "seeds": a.seeds, "per_family": a.per_family, "grid": GRID, "benign_cfg": BENIGN_CFG,
            "scales": SCALES, "lengths": LENGTHS, "parts": parts, "quick": a.quick,
            "world": world.name, "families": families_of(world), "only_families": a.families,
            "coupled_families": families_of(coupled) if coupled is not None else None,
            "coupled_methods": tr_methods(coupled) if coupled is not None else None,
            "agent_sessions": opts["agent_sessions"] if "agents" in parts else None,
            "agent_recordings": agent_found if "agents" in parts else None,
            "agent_models": opts.get("agent_models") if "agents" in parts else None,
            "agent_cells": sorted({k for p_, k, _o in tasks if p_ == "agent-recovery"}) if "agents" in parts else None,
            "started": time.strftime("%Y-%m-%d %H:%M:%S"),
            "sources": {"maxrestore": digest(HERE / "maxrestore"),
                        "wsafety": digest(Path(a.wsafety).expanduser().resolve() / "wsafety")}}
    path = a.out / ("run-%s.json" % "-".join(([] if world.name == "wsafety" else [world.name]) + parts))
    before = 0.0                                        # a resumed run adds to the earlier invocations' time
    if path.exists():
        try:
            old = json.loads(path.read_text())
            before = old.get("minutes_total", old.get("minutes", 0.0)) or 0.0
        except (ValueError, OSError):
            pass
    start = time.time()

    def write_meta(**extra):
        """Written at the start and after every cell, so an interrupted invocation keeps its time."""
        meta.update(extra, minutes=round((time.time() - start) / 60, 1))
        meta["minutes_total"] = round(before + meta["minutes"], 1)
        path.write_text(json.dumps(meta, indent=1, sort_keys=True) + "\n")
    write_meta(finished=None)
    with multiprocessing.Pool(a.workers) as pool:
        for key, status in pool.imap_unordered(cell, tasks):
            print("%-36s %s (%.1f min)" % (key, status, (time.time() - start) / 60),
                  flush=True)
            write_meta()
    write_meta(finished=time.strftime("%Y-%m-%d %H:%M:%S"))


if __name__ == "__main__":
    main()
