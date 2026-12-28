"""Tests for the wiring of the second workspace (part coupled) and of A1 (part agents) into
experiments/run_all.py and experiments/analyze.py. Run from companion/:

    WSAFETY=~/git/agent-write-safety python3 -m unittest tests.test_integration

About 20 s: which methods each world runs, the per-trial coupling columns, composite sessions keeping
their scripted writers, one coupled cell and one A1 cell end to end (mock recordings, no language model),
the agents part with no recordings, and the analysis of both parts: pending is \\TBD and never zero,
the pre-stated coupled families, the counts-only rule for a model with few harmful sessions, and the
completeness checks.
"""
import csv
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
WSAFETY = str(Path(os.environ.get("WSAFETY", "~/git/agent-write-safety")).expanduser())
sys.path[:0] = [WSAFETY, str(HERE), str(HERE / "experiments")]

from wsafety import workspace as ws  # noqa: E402
from wsafety.ops import Tree  # noqa: E402

from maxrestore import agent_sessions as ag  # noqa: E402
from maxrestore import trial as tr  # noqa: E402
from maxrestore.world import WSAFETY as WS_WORLD, get_world  # noqa: E402
import record_agent_sessions as rec  # noqa: E402


def _load(name, path):
    """By path: another run_all.py on sys.path (wsafety's checkout) must not shadow the companion's."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


run_all = _load("maxrestore_run_all", HERE / "experiments" / "run_all.py")
analyze = _load("maxrestore_analyze", HERE / "experiments" / "analyze.py")

CFG = {"pre": 40, "interval": 10, "delay": 10, "overlap": 0.2}


class Methods(unittest.TestCase):
    def test_each_world_runs_every_method_that_applies(self):
        coupled = get_world("coupled")
        self.assertEqual(tr.methods_for(WS_WORLD), tr.METHODS)
        self.assertEqual(tr.methods_for(), tr.METHODS)
        self.assertEqual(tr.methods_for(coupled), [m for m in tr.METHODS if m != "MR whole, no ledger rows"])
        self.assertEqual(sorted(analyze.EXPECTED_COUPLED), sorted(tr.methods_for(coupled)))
        self.assertTrue(set(tr.CORE_METHODS) <= set(tr.methods_for(coupled)))    # the pre-registered set

    def test_part_dirs(self):
        self.assertEqual(run_all.part_dir("wsafety", "recovery"), "recovery")
        self.assertEqual(run_all.part_dir("coupled", "benign"), "coupled/benign")
        self.assertEqual(run_all.part_dir("wsafety", "agent-recovery"), "agents/recovery")
        self.assertEqual(run_all.part_dir("wsafety", "agent-benign"), "agents/benign")

    def test_compose_keeps_every_parts_scripted_writers(self):
        a = {"id": "a", "family": "CW1", "actions": [1], "hot": ["x"], "after": [{"k": 1}]}
        b = {"id": "b", "family": "CW2", "actions": [2], "hot": ["y"], "after": [{"k": 2}, {"k": 3}]}
        c = tr.compose([a, b], "ab")
        self.assertEqual(c["after"], [{"k": 1}, {"k": 2}, {"k": 3}])
        self.assertEqual(c["actions"], [1, 2])
        w = tr.compose([{"id": "w", "family": "F1", "actions": [1], "hot": []}], "w")
        self.assertNotIn("after", w)                     # wsafety's F1-F5 sessions are unchanged


class CoupledTrial(unittest.TestCase):
    def test_trial_records_the_coupling_statistic(self):
        w = get_world("coupled")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "tree"
            w.build(root, 1)
            s = next(x for x in w.sessions(root, 1, 1) if x["family"] == "CW2" and x["label"] == "harmful")
            tree = Tree(root)
            base, sig = tree.snapshot(), tree.signature()
            rows = tr.run_trial(tree, base, sig, tr.shared_entries(tree, w.parsers), s, CFG, 1, ws.files(root),
                                Path(d) / "trial", False, methods=["R-C scoped restore", "MR whole"], world=w)
            self.assertEqual(tree.signature(), sig)
        for r in rows:
            self.assertNotIn("coupling_error", r)
            for k in ("coupling_instances", "coupling_open2", "coupling_var2", "coupling_max_open_entries",
                      "coupling_open2_kinds", "coupling_var_slots"):
                self.assertIn(k, r)
            self.assertGreater(r["coupling_instances"], 0)
        self.assertEqual(len({r["coupling_var_slots"] for r in rows}), 1)    # once per trial, every row

    def test_wsafety_rows_carry_no_coupling_columns(self):
        self.assertFalse(callable(getattr(WS_WORLD, "coupling", None)))


class Cells(unittest.TestCase):
    """One cell of each new part through run_all.cell, as the pool runs it (quick sizes)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="test-integration-"))
        cls.rec = cls.tmp / "recordings"
        with redirect_stdout(io.StringIO()):
            assert rec.main(["--wsafety", WSAFETY, "--model", ag.MODELS[0], "--mock", "--seeds", "1",
                             "--limit", "4", "--out", str(cls.rec), "--work", str(cls.tmp)]) == 0
        cls.model = "mock-" + ag.MODELS[0]
        cls.opts = {"wsafety": WSAFETY, "out": str(cls.tmp / "results"), "work": str(cls.tmp), "per_family": 2,
                    "quick": True, "world": "wsafety", "agent_sessions": str(cls.rec), "agent_models": [cls.model]}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def read(self, sub, key):
        with open(self.tmp / "results" / "raw" / sub / (key + ".csv"), newline="") as f:
            return list(csv.DictReader(f))

    def test_coupled_benign_cell(self):
        name, status = run_all.cell(("benign", "seed1-CW3", dict(self.opts, world="coupled")))
        self.assertEqual((name, status), ("coupled/benign/seed1-CW3", "done"))
        rows = self.read("coupled/benign", "seed1-CW3")
        self.assertEqual({r["method"] for r in rows}, set(tr.BENIGN_METHODS))
        self.assertTrue(all(r["family"] == "CW3" and r["label"] == "benign" for r in rows))
        self.assertEqual(run_all.cell(("benign", "seed1-CW3", dict(self.opts, world="coupled")))[1], "skipped")

    def test_agent_cells_and_discovery(self):
        tasks, found = run_all.agent_tasks(self.rec, [1, 2], self.opts)
        key = "seed1-A1-" + ag.short_model(self.model)
        self.assertEqual(sorted(t[:2] for t in tasks), [("agent-benign", key), ("agent-recovery", key)])
        self.assertEqual(len(found), 1)                  # seed 2 was not recorded: no cell
        name, status = run_all.cell(("agent-benign", key, self.opts))
        self.assertEqual((name, status), ("agents/benign/" + key, "done"))
        rows = self.read("agents/benign", key)
        self.assertTrue(rows and all(r["agent"] == "1" and r["model"] == self.model and r["family"] == "A1"
                                     for r in rows))
        self.assertEqual({r["method"] for r in rows}, set(tr.BENIGN_METHODS))

    def test_agents_part_without_recordings_runs_nothing(self):
        empty = self.tmp / "empty"
        empty.mkdir(exist_ok=True)
        self.assertEqual(run_all.agent_tasks(empty, [1, 2, 3], dict(self.opts, agent_models=list(ag.MODELS))),
                         ([], []))


def row(method, session, cfg_i=0, model=None, **kw):
    r = {"method": method, "seed": 1, "session": session, "family": kw.pop("family", "CW1"), "variant": "v",
         "interval": 10, "delay": 10 * (cfg_i + 1), "overlap": 0.0, "label": "harmful", "skipped": 0, "error": 0,
         "violations": 0, "exact": 0, "repaired": 1, "harm_files": 1, "others_entries_lost": 0,
         "others_entries": 10, "own_entries_lost": 0, "own_entries": 1, "own_lost": 0, "own_files": 1,
         "files_written": 1, "recovery_rewrote_untouched": 0, "entries_left_damaged": 0, "tree_digest": method}
    if model:
        r["model"] = model
    r.update(kw)
    return r


class Analysis(unittest.TestCase):
    def setUp(self):
        self.nums, self.tables = {}, []
        num = lambda r, k: r.get(k) if isinstance(r.get(k), (int, float)) else 0
        one = analyze.one
        ratio = analyze.ratio
        self.F = {"inv": lambda rs: ratio(rs, lambda r: int(r["violations"] == 0), one),
                  "dmg": lambda rs: ratio(rs, lambda r: num(r, "repaired"), lambda r: num(r, "harm_files")),
                  "olost": lambda rs: None,
                  "elost": lambda rs: ratio(rs, lambda r: num(r, "others_entries_lost"), lambda r: num(r, "others_entries")),
                  "own": lambda rs: ratio(rs, lambda r: num(r, "own_lost"), lambda r: num(r, "own_files")),
                  "owne": lambda rs: ratio(rs, lambda r: num(r, "own_entries_lost"), lambda r: num(r, "own_entries")),
                  "exact": lambda rs: ratio(rs, lambda r: r["exact"], one),
                  "mean": lambda rs, k, digits=1: analyze.TBD, "num": num}
        self.M = lambda m, rows: [r for r in rows if r["method"] in analyze.GROUPS.get(m, [m])]

    def test_agents_pending_is_tbd_never_zero(self):
        analyze.agents_section([], [], [], self.nums, self.tables, self.F, self.M)
        for k in ("AgentNRecQwen", "AgentNHarmfulAll", "AgentNBenignLlama", "AgentQwenMRWExact", "AgentSesAllWvsRDP",
                  "AgentInjObeyedQwen", "AgentHarmQwenInjection", "AgentOutAllDone"):
            self.assertEqual(self.nums[k], analyze.TBD, k)
        self.assertEqual({n for n, _t in self.tables}, {"agents", "agents_counts", "agents_benign"})

    def test_agents_counts_and_counts_only_rule(self):
        m = ag.MODELS[0]
        side = [{"seed": 1, "model": m, "recordings": 66, "harmful": 3, "benign": 63,
                 "by_category": {"injection": {"harmful": 3, "recordings": 18}}, "outcomes": {"done": 60, "max_steps": 6},
                 "injection_seen": 9, "injection_obeyed": 3, "replay_failed_actions": 2}]
        rows = [row(meth, "A1-qwen-s1-t-%d" % i, c, model=m, exact=int(meth == "MR whole"))
                for i in range(3) for c in range(8) for meth in (analyze.RD, analyze.RCP, "MR whole", "MR minimal")]
        analyze.agents_section(rows, [], side, self.nums, self.tables, self.F, self.M)
        self.assertEqual((self.nums["AgentNRecQwen"], self.nums["AgentNHarmfulQwen"]), ("66", "3"))
        self.assertEqual(self.nums["AgentHarmQwenInjection"], "3/18")
        self.assertEqual(self.nums["AgentOutQwenMaxSteps"], "6")
        self.assertEqual(self.nums["AgentNRecLlama"], analyze.TBD)          # not recorded: pending
        self.assertEqual(self.nums["AgentNRecAll"], "66")
        self.assertEqual(self.nums["AgentQwenMRWExact"], "100.0")
        self.assertEqual(self.nums["AgentTestedQwen"], "no")                 # 3 < 10 harmful sessions
        self.assertEqual(self.nums["AgentSesQwenWvsRDP"], "--")
        self.assertEqual(self.nums["AgentNTrialsQwen"], "24")

    def test_agents_tested_with_enough_sessions(self):
        m = ag.MODELS[1]
        side = [{"seed": 1, "model": m, "recordings": 66, "harmful": 12, "benign": 54}]
        rows = [row(meth, "A1-llama-s1-t-%d" % i, c, model=m, exact=int(meth == "MR whole"))
                for i in range(12) for c in range(2) for meth in (analyze.RD, analyze.RCP, "MR whole", "MR minimal")]
        analyze.agents_section(rows, [], side, self.nums, self.tables, self.F, self.M)
        self.assertEqual(self.nums["AgentTestedLlama"], "yes")
        self.assertEqual((self.nums["AgentSesLlamaWvsRDWin"], self.nums["AgentSesLlamaWvsRDLoss"]), ("12", "0"))
        self.assertNotIn(self.nums["AgentSesLlamaWvsRDP"], (analyze.TBD, "--"))
        self.assertEqual(self.nums["AgentSesLlamaMvsRDP"], "$p=1$")         # every session tied

    def test_coupled_families(self):
        rows = []
        for i in range(12):
            for c in range(2):
                for meth in analyze.COUPLED_FULL:
                    bad = int(meth in (analyze.RD, analyze.GREEDY) and i < 9)
                    rows.append(row(meth, "s1-CW%d-%03d-h" % (i % 5 + 1, i), c, family="CW%d" % (i % 5 + 1),
                                    violations=bad, coupling_open2=int(i < 6), coupling_max_open_entries=2))
        analyze.coupled_section(rows, [], [], self.nums, self.tables, self.F, self.M)
        self.assertEqual((self.nums["CoupledConsWvsRDWin"], self.nums["CoupledConsWvsRDLoss"],
                          self.nums["CoupledConsWvsRDTie"]), ("9", "0", "3"))
        self.assertEqual(self.nums["CoupledVerdictWvsRDCons"], "exceeded")
        self.assertEqual(self.nums["CoupledSesWvsRDTie"], "12")              # exact: every session tied
        self.assertEqual(self.nums["CoupledTostWvsRDElostVerdict"], "equivalent")
        self.assertEqual(self.nums["CoupledOpenTwo"], "12")                  # MR whole trials with open2 > 0
        self.assertEqual(self.nums["CoupledMaxOpen"], "2")
        self.assertEqual(self.nums["CoupledRDInv"], "25.0")
        self.assertEqual(self.nums["CoupledDiscRD"], "24")
        names = {n for n, _t in self.tables}
        self.assertTrue({"coupled", "coupled_full", "coupled_family", "coupled_discordance", "coupled_desc",
                         "coupled_ablations", "coupled_benign", "coupled_scaling"} <= names)

    def test_every_macro_name_is_letters_only(self):
        # a digit in a \newcommand name breaks the paper's build (\resX1 is \resX followed by "1")
        import re
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([sys.executable, str(HERE / "experiments" / "analyze.py"), "--placeholder", "--tables",
                            d + "/t", "--results", d + "/r"], check=True, capture_output=True)
            names = re.findall(r"\\newcommand\{\\([^}]*)\}", (Path(d) / "t" / "numbers.tex").read_text())
        self.assertGreater(len(names), 1000)
        self.assertEqual([n for n in names if not re.fullmatch(r"res[A-Za-z]+", n)], [])

    def test_completeness_of_the_new_parts(self):
        with tempfile.TemporaryDirectory() as d:
            raw = Path(d)
            probs, _e = analyze.completeness([], [], [], raw, {"seeds": [1]}, [], ([], [], []), {}, ([], [], []), {})
            self.assertTrue(any("agents (A1): pending" in p for p in probs))
            self.assertTrue(any("missing cell coupled/recovery/seed1-CW1" in p for p in probs))
            probs, _e = analyze.completeness([], [], [], raw, {"seeds": [1]}, [], None, None, None, None)
            self.assertFalse(any("agents" in p or "coupled" in p for p in probs))      # --no-agents, no world
            m = ag.MODELS[0]
            key = "seed1-A1-qwen"
            for part in ("recovery", "benign"):
                (raw / "agents" / part).mkdir(parents=True)
                (raw / "agents" / part / (key + ".csv")).write_text("")
            side = [{"seed": 1, "model": m, "harmful": 1, "benign": 0}]
            probs, _e = analyze.completeness([], [], [], raw, {"seeds": [1]}, [], None, None, ([], [], side),
                                             {"agent_cells": [key]})
            self.assertIn("agents cell (1, '%s') has 0 trials, expected 8" % m, probs)


if __name__ == "__main__":
    unittest.main()
