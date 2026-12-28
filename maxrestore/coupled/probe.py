"""The plumbing probe of the second workspace (experiments/COUPLED_WORKSPACE.md, "Probe"): a few
damaged trees through trial.run_trial with the coupled world, to check that

  (a) whole-session models have instances with two or more whole-session-open entry slots,
  (b) the checker and the specification agree on every damaged tree,
  (c) every method finishes quickly.

It is not an experiment: 3 sessions per family, one timeline configuration each, seed 1.

    PYTHONPATH=~/git/agent-write-safety:. python3 -m maxrestore.coupled.probe [--per-family 3] [--start 0]
        [--out probe.json]
"""
from __future__ import annotations

import argparse
import json
import tempfile
import time
from pathlib import Path

CFGS = [{"pre": 40, "interval": 10, "delay": 10, "overlap": 0.2},
        {"pre": 40, "interval": 10, "delay": 60, "overlap": 0.2},
        {"pre": 40, "interval": 40, "delay": 10, "overlap": 0.0}]
SHOW = ["R-C scoped restore", "R-C+ scoped restore + regenerate", "R-D scoped restore + entry merge + regenerate",
        "R-D + shadow check", "R-E per-action verified undo", "MR whole", "MR whole, R-D fallback",
        "MR whole, greedy (no solver)", "MR minimal"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-family", type=int, default=3)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--start", type=int, default=0, help="skip each family's sessions numbered below this")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()

    from wsafety import workspace as ws
    from wsafety.ops import Tree
    from maxrestore import planner, trial as tr
    from maxrestore.coupled import spec as cs, world

    w = world()
    tmp = Path(tempfile.mkdtemp(prefix="coupled-probe-"))
    root = tmp / "tree"
    w.build(root, a.seed)
    sessions = [s for s in w.sessions(root, a.seed, a.per_family)
                if s["label"] == "harmful" and int(s["id"].split("-")[2]) >= a.start]
    tree = Tree(root)
    base, base_sig = tree.snapshot(), tree.signature()
    base_entries = tr.shared_entries(tree, w.parsers)
    paths = ws.files(root)

    captured = []
    real_model = planner.Model

    def model(*args, **kw):
        m = real_model(*args, **kw)
        if not captured or captured[-1] is None:
            tree_ = args[0]
            chk = cs.checker_ids(w.violations(tree_.root))
            spc = cs.spec_violations(tree_.root)
            captured[-1:] = [dict(cs.coupling(m), agree=chk == spc, checker=len(chk),
                                  var_slots=sum(not s.fixed for s in m.slots), slots=len(m.slots))]
        return m

    out, t_all = [], time.perf_counter()
    planner.Model = model
    try:
        for i, s in enumerate(sessions):
            cfg = CFGS[i % len(CFGS)]
            captured.append(None)
            t = time.perf_counter()
            rows = tr.run_trial(tree, base, base_sig, base_entries, s, cfg, a.seed, paths, tmp / "trial", False,
                                methods=tr.CORE_METHODS, world=w)
            secs = time.perf_counter() - t
            assert tree.signature() == base_sig, "tree did not return to its base state"
            r = {row["method"]: row for row in rows}
            rec = {"session": s["id"], "family": s["family"], "cfg": cfg, "seconds": round(secs, 2),
                   "after": len(s["after"]), "coupling": captured[-1],
                   "errors": sorted(m for m, row in r.items() if row.get("error")),
                   "skipped": int(any(row.get("skipped") for row in rows))}
            mw = r.get("MR whole", {})
            for m in SHOW:
                row = r.get(m, {})
                rec[m] = {k: row.get(k) for k in ("violations", "exact", "others_entries_lost", "others_entries",
                                                  "status", "fallback", "committed_by", "ms", "core")}
                rec[m]["same_as_MR_whole"] = int(bool(row.get("tree_digest")) and row.get("tree_digest") == mw.get("tree_digest"))
            out.append(rec)
            print("%-15s %-4s %5.1fs after=%d coup=%s | %s" % (
                s["id"], s["family"], secs, len(s["after"]),
                None if captured[-1] is None else {k: captured[-1][k] for k in ("open2", "var2", "max_open_entries", "agree")},
                " ".join("%s:v%s/x%s%s" % (k.split()[0] + ("+" if "+" in k else "") + ("g" if "greedy" in k else "")
                                           + ("dag" if "shadow" in k else "") + ("fb" if "R-D fallback" in k else "")
                                           + ("m" if "minimal" in k else ""),
                                           rec[k]["violations"], rec[k]["exact"],
                                           "" if "MR" not in k else "(%s)" % rec[k]["status"]) for k in SHOW)),
                flush=True)
    finally:
        planner.Model = real_model
    print("total %.1f s for %d trials" % (time.perf_counter() - t_all, len(out)))
    if a.out:
        a.out.write_text(json.dumps(out, indent=1, sort_keys=True, default=str) + "\n")


if __name__ == "__main__":
    main()
