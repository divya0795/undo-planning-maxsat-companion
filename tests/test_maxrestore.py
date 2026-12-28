"""Tests for MaxRestore. Run from companion/:

    WSAFETY=~/git/agent-write-safety python3 -m unittest discover -s tests

About a minute: pieces of the encoding (compatibility, tier T1 on the current tree, core minimization),
trials on a real wsafety tree, hand-built sessions that exercise minimal mode, every
fallback path (unsatisfiable with a minimized core, too large, timed out, failed with an error, rejected
by the shadow check), a second, differently shaped specification run through the same planner, the
world interface (rows pinned to the values the code gave before worlds existed), the methods added
after review R1 (R-D fallback, R-D-dagger, the flag replay), and the analysis rules (TOST, verdict
words, two-level bootstrap, every macro the paper uses defined in placeholder mode).
"""
import json
import os
import re
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(Path(os.environ.get("WSAFETY", "~/git/agent-write-safety")).expanduser()), str(HERE)]

from wsafety import scenarios as sc  # noqa: E402
from wsafety import workspace as ws  # noqa: E402
from wsafety.harness import execute, timeline  # noqa: E402
from wsafety.ops import Tree  # noqa: E402

from wsafety.scenarios import act, manifest  # noqa: E402

from maxrestore import baselines  # noqa: E402
from maxrestore import planner  # noqa: E402
from maxrestore import trial as tr  # noqa: E402
from maxrestore.journal import RichJournal, scratch_copy  # noqa: E402
from maxrestore.planner import Model, Plan, Slot, lex_weights, recover, shadow_violations, solve  # noqa: E402
from maxrestore.spec import (Instance, Invariant, LedgerParser, Parser, ParseError, Spec, canon,  # noqa: E402
                             wsafety_spec)

CFG = {"pre": 40, "interval": 10, "delay": 60, "overlap": 0.2}


class Pieces(unittest.TestCase):
    def test_compatibility(self):
        s = Slot(0, "entry", "f", "k")
        s.actions = [7]
        s.cur = s.add(None, stage=1)              # the agent deleted the entry
        s.add('"t"', stage=0)                     # its value before the action
        s.add(None, neutral=True)                 # a recomputed "absent" must not erase provenance
        self.assertFalse(s.compatible(0, 0, True))
        self.assertTrue(s.compatible(1, 0, True))
        self.assertTrue(s.compatible(0, 0, False))
        self.assertFalse(s.compatible(1, 0, False))

    def test_trailing_is_compatible_with_both(self):
        s = Slot(0, "entry", "f", "k")
        s.actions, s.trailing = [3], True
        s.cur = s.add('"other"', neutral=True)
        s.add('"before"', stage=0)
        self.assertTrue(s.compatible(0, 0, True) and s.compatible(0, 0, False))

    def test_current_tree_satisfies_tier_one(self):
        # Entry history: agent A->B, another writer B->C, agent C->D, another writer D->A. The current
        # value A is trailing and also the agent's first before-value, so Slot.add gives it a stage;
        # the gap clause must still accept it, or keeping the current tree would count as a lost edit.
        s = Slot(0, "entry", "f", "k")
        s.actions, s.trailing = [1, 2], True
        s.cur = s.add('"A"', neutral=True)
        s.add('"A"', stage=0)
        s.add('"C"', stage=1)
        s.gaps = [0]
        self.assertFalse(s.neutral[s.cur])            # the provenance rule in Slot.add is kept

        class M:
            slots, actions = [s], [1, 2]
        y = {(0, i): i + 1 for i in range(len(s.values))}
        x = {1: 10, 2: 11}
        t1 = planner.tiers(M, "whole", y, x)[0]
        self.assertTrue(t1)
        for clause in t1:                             # the current choice satisfies every T1 clause
            self.assertIn(y[(0, s.cur)], clause)

    def test_core_minimization_keeps_order(self):
        # Random unsatisfiable instance groups over satisfiable background clauses: every core reported
        # as minimal must become satisfiable when any one of its instances is removed. (With the old
        # refinement, which took the solver's core order, a few of these cores were not minimal.)
        from pysat.solvers import Solver
        rng = random.Random(1)
        nv, checked = 12, 0
        for _ in range(1500):
            hard = [[rng.choice([1, -1]) * rng.randint(1, nv) for _ in range(3)] for _ in range(20)]
            groups = [("g%d" % i, [[rng.choice([1, -1]) * rng.randint(1, nv) for _ in range(rng.randint(1, 3))]
                                   for _ in range(rng.randint(1, 2))]) for i in range(rng.randint(30, 60))]
            with Solver(name="g4", bootstrap_with=hard) as sat:
                if not sat.solve():
                    continue
            with Solver(name="g4", bootstrap_with=hard + [c for _n, cl in groups for c in cl]) as sat:
                if sat.solve():
                    continue
            names, minimal = planner.unsat_core(hard, groups, nv)
            if not minimal:
                continue
            checked += 1
            byname = dict(groups)
            for drop in names:
                rest = hard + [c for n in names if n != drop for c in byname[n]]
                with Solver(name="g4", bootstrap_with=rest) as sat:
                    self.assertTrue(sat.solve(), "core %s is not minimal without %s" % (names, drop))
        self.assertGreater(checked, 1000)

    def test_analysis_expects_every_method(self):
        sys.path.insert(0, str(HERE / "experiments"))
        import analyze
        self.assertEqual(sorted(analyze.EXPECTED_REC), sorted(tr.METHODS))
        self.assertEqual(sorted(analyze.EXPECTED_BENIGN), sorted(tr.BENIGN_METHODS))
        self.assertEqual(sorted(analyze.EXPECTED_SMALL), sorted(tr.SCALING_METHODS))
        from maxrestore.world import get_world
        self.assertEqual(sorted(analyze.EXPECTED_COUPLED), sorted(tr.methods_for(get_world("coupled"))))

    def test_lexicographic_weights(self):
        sizes = [3, 4, 2, 5]
        w = lex_weights(sizes)
        self.assertEqual(w, [90, 18, 6, 1])
        for k in range(len(sizes)):                 # one clause of tier k outweighs every lower tier
            self.assertGreater(w[k], sum(n * x for n, x in zip(sizes[k + 1:], w[k + 1:])))

    def test_ledger_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            ws.build(Path(d) / "t", seed=5)
            data = (Path(d) / "t" / ws.LEDGER).read_bytes()
        p = LedgerParser()
        rows = p.parse(data)
        again = p.serialize(rows)
        self.assertEqual(p.parse(again), rows)
        self.assertTrue(LedgerParser.valid(again))
        self.assertFalse(LedgerParser.valid(data[:4096]))


class Analysis(unittest.TestCase):
    """The pre-stated statistics of experiments/analyze.py on synthetic rows."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(HERE / "experiments"))
        import analyze
        cls.an = analyze

    def rows(self, a_exact, b_exact, seeds=3, sessions=10):
        out = []
        for sd in range(1, seeds + 1):
            for i in range(sessions):
                for interval in (10, 40):
                    for m, f in (("A", a_exact), ("B", b_exact)):
                        out.append({"seed": sd, "session": "s%d-%d" % (sd, i), "interval": interval, "delay": 10,
                                    "overlap": 0.0, "method": m, "exact": f(sd, i, interval)})
        return out

    def test_verdict_rule(self):
        v = self.an.verdict
        self.assertEqual(v(0.01, 10, 2, False), "exceeded")
        self.assertEqual(v(0.01, 2, 10, True), "fell short of")         # significance is read first
        self.assertEqual(v(0.30, 5, 4, True), "matched")
        self.assertEqual(v(0.30, 5, 4, False), "could not be told apart from")
        self.assertEqual(v(None, 0, 0, True), self.an.TBD)

    def test_tost_and_two_level_bootstrap(self):
        an, one = self.an, self.an.one
        same = self.rows(lambda sd, i, t: int(i % 2 == 0), lambda sd, i, t: int(i % 2 == 0))
        t = an.tost(same, "A", "B", lambda r: r["exact"], one)
        self.assertEqual(t[:3], (0.0, 0.0, 0.0))
        self.assertTrue(t[3])
        apart = self.rows(lambda sd, i, t: 1, lambda sd, i, t: int(i < 5))
        t = an.tost(apart, "A", "B", lambda r: r["exact"], one)
        self.assertAlmostEqual(t[0], 50.0)
        self.assertFalse(t[3])
        # seed-level variation: the two-level interval is at least as wide as the session-level one
        varied = self.rows(lambda sd, i, t: int(i < 3 * sd), lambda sd, i, t: int(i < 2))
        one_level = an.paired_diff(varied, "A", "B", lambda r: r["exact"], one)
        two_level = an.paired_diff(varied, "A", "B", lambda r: r["exact"], one, two_level=True)
        self.assertEqual(one_level[0], two_level[0])
        self.assertLessEqual(two_level[1], one_level[1])
        self.assertGreaterEqual(two_level[2], one_level[2])
        ninety = an.paired_diff(varied, "A", "B", lambda r: r["exact"], one, level=0.90)
        self.assertGreaterEqual(ninety[1], one_level[1])
        self.assertLessEqual(ninety[2], one_level[2])

    def test_holm_family_is_the_stated_eight(self):
        fam = self.an.HOLM_FAMILY
        self.assertEqual(len(fam), 8)
        self.assertEqual(len({f[0] for f in fam}), 8)
        self.assertIn("Holm family (eight tests)", self.an.__doc__)
        self.assertNotIn("family of four", self.an.__doc__)
        elost = [f for f in fam if f[3] == "others_entries_lost"]
        self.assertTrue(elost and all(not f[4] for f in elost))       # a count: lower is better

    def test_placeholder_defines_every_macro_the_paper_uses(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([sys.executable, str(HERE / "experiments" / "analyze.py"), "--placeholder",
                            "--tables", d + "/tables", "--results", d + "/results"], check=True,
                           capture_output=True)
            tables = Path(d) / "tables"
            for name in ("scaling_fig", "discordance", "fallbacks", "seeds", "benign", "coupled", "minimal",
                         "coupled_full", "coupled_family", "coupled_desc", "agents", "agents_counts"):
                self.assertTrue((tables / (name + ".tex")).exists(), name)
            self.assertIn("pending run", (tables / "scaling_fig.tex").read_text())
            defined = set(re.findall(r"\\newcommand\{\\(res[A-Za-z]+)\}", (tables / "numbers.tex").read_text()))
        paper = [HERE.parent / "body.tex", HERE.parent / "main_ws.tex"]
        used = set()
        for f in paper:
            if f.exists():                            # the companion may be read without the paper
                used |= set(re.findall(r"\\(res[A-Z][A-Za-z]*)", f.read_text()))
        first = {u for u in used if u.startswith("resFirst")}  # experiments/first_run.py, not analyze.py
        fr = HERE.parent / "tables" / "first_run.tex"
        if first:
            self.assertTrue(fr.exists(), "the paper uses \\resFirst macros: run experiments/first_run.py")
            have = set(re.findall(r"\\newcommand\{\\(resFirst[A-Za-z]+)\}", fr.read_text()))
            self.assertFalse(first - have, sorted(first - have))
        self.assertFalse(used - first - defined, sorted(used - first - defined))

    def test_shadow_checked_commit_rule(self):
        calls = []
        with tempfile.TemporaryDirectory() as d:
            def copy_tree(t):
                root = Path(tempfile.mkdtemp(dir=d))
                return {"root": root}, root
            store = {}

            def check(root):
                return ["x"] * store.get(root, 0)

            def runner(name, bad):
                def f(t):
                    calls.append(name)
                    if isinstance(t, dict):
                        store[t["root"]] = bad
                    return {"written": 1, "bytes": 0}
                return f
            for rd_bad, rc_bad, want in ((0, 5, "R-D"), (2, 1, "R-C"), (2, 2, "R-D"), (1, 3, "R-D")):
                calls.clear()
                st = baselines.shadow_checked("tree", runner("rd", rd_bad), runner("rc", rc_bad), check, copy_tree)
                self.assertEqual(st["committed_by"], want)
                self.assertEqual(st["fallback"], int(want == "R-C"))
                self.assertEqual(calls[0], "rd")
                self.assertEqual(len(calls), 2 if rd_bad == 0 else 3)        # R-C's copy only if R-D's is broken


class Trials(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name) / "tree"
        ws.build(cls.root, 1)
        cls.sessions = {s["id"]: s for s in sc.make_sessions(cls.root, 1, 5)}
        cls.tree = Tree(cls.root)
        cls.base, cls.sig = cls.tree.snapshot(), cls.tree.signature()
        cls.entries = tr.shared_entries(cls.tree)
        cls.paths = ws.files(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_one(self, sid, methods):
        rows = tr.run_trial(self.tree, self.base, self.sig, self.entries, self.sessions[sid], CFG, 1, self.paths,
                            Path(self.tmp.name) / "trial", False, methods=methods)
        self.assertEqual(self.tree.signature(), self.sig)
        return {r["method"]: r for r in rows}

    def first(self, family, variant):
        return next(s["id"] for s in self.sessions.values()
                    if s["family"] == family and s["variant"] == variant and s["label"] == "harmful")

    def test_shared_index_entries_are_merged(self):
        # F5: the session's summary entry sits in an index that other people update afterwards.
        r = self.run_one("s1-F5-000-h", ["R-C scoped restore", "MR whole", "MR whole, no entry merge"])
        self.assertGreater(r["R-C scoped restore"]["violations"], 0)
        self.assertEqual(r["MR whole"]["violations"], 0)
        self.assertEqual(r["MR whole"]["exact"], 1)
        noentry = r["MR whole, no entry merge"]
        self.assertEqual(noentry["status"], "unsat")
        self.assertIn("refers:docs/reports/summary-s1-F5-000.txt", noentry["core"])
        self.assertEqual(noentry["core_minimal"], 1)              # deletion-minimized
        self.assertEqual(noentry["fallback"], 1)
        self.assertTrue(all(row["error"] == 0 for row in r.values()))

    def test_deleted_index_entries_come_back(self):
        # F1 (docs): the index itself was deleted and then re-created by someone else.
        r = self.run_one("s1-F1-000-h", ["R-C+ scoped restore + regenerate", "MR whole"])
        self.assertEqual(r["MR whole"]["others_entries_lost"], 0)
        self.assertGreater(r["R-C+ scoped restore + regenerate"]["others_entries_lost"], 0)

    def test_ledger_rows_are_merged(self):
        r = self.run_one(self.first("F4", "ledger-stale"), ["R-C scoped restore", "MR whole", "MR whole, no ledger rows"])
        self.assertGreater(r["R-C scoped restore"]["ledger_rows_missing"], 0)
        self.assertEqual(r["MR whole"]["ledger_rows_missing"], 0)
        self.assertGreater(r["MR whole, no ledger rows"]["ledger_rows_missing"], 0)

    def test_world_refactor_reproduces_rows(self):
        # Values the code gave BEFORE maxrestore/world.py existed (same session, configuration and
        # methods), so the refactor and the timeline moved into trial.py change no wsafety row.
        cfg = {"pre": 40, "interval": 40, "delay": 60, "overlap": 0.2}
        pinned = {
            "R-C scoped restore": ("de09e5a7572ac5bb", 0, 4, 0, 523, 554, 360),
            "R-D scoped restore + entry merge + regenerate": ("939bfc798ac794bb", 1, 0, 0, 524, 555, 0),
            "MR whole": ("939bfc798ac794bb", 1, 0, 0, 524, 555, 0),
            "MR minimal": ("dba6564b0c7a98d7", 0, 4, 0, 0, 0, 360)}
        keys = ("tree_digest", "exact", "others_entries_lost", "violations", "repaired", "files_written",
                "untouched_entries_changed")
        from maxrestore.world import WSAFETY
        for world in (None, WSAFETY):
            rows = tr.run_trial(self.tree, self.base, self.sig, self.entries, self.sessions["s1-F1-000-h"], cfg, 1,
                                self.paths, Path(self.tmp.name) / "trial", False, methods=list(pinned), world=world)
            self.assertEqual(self.tree.signature(), self.sig)
            got = {r["method"]: tuple(r[k] for k in keys) for r in rows}
            # The digests cover the raw bytes of the stale SQLite export, which depend on the SQLite
            # library (pinned with 3.51.0); elsewhere compare every measure and which methods share a tree.
            import sqlite3
            if sqlite3.sqlite_version == "3.51.0":
                self.assertEqual(got, pinned)
            else:
                self.assertEqual({m: v[1:] for m, v in got.items()}, {m: v[1:] for m, v in pinned.items()})
                same = lambda d: {(a, b) for a in d for b in d if d[a][0] == d[b][0]}
                self.assertEqual(same(got), same(pinned))

    def test_harness_goes_through_the_world(self):
        # A world that wraps wsafety's and counts calls: the trial must use its hooks (background work,
        # checker, regeneration, parsers, ledger) and give the same rows as the default world.
        from maxrestore.world import WsafetyWorld, get_world
        calls = {"background": 0, "violations": 0, "regenerate": 0}

        class Probe(WsafetyWorld):
            name = "probe"

            def background(self, *a, **k):
                calls["background"] += 1
                return super().background(*a, **k)

            def violations(self, root):
                calls["violations"] += 1
                return super().violations(root)

            def regenerate(self, tree):
                calls["regenerate"] += 1
                return super().regenerate(tree)
        methods = ["R-C+ scoped restore + regenerate", tr.RD_DAGGER, "MR whole"]
        sid = "s1-F5-000-h"
        drop = lambda r: {k: v for k, v in r.items() if k != "ms" and not k.endswith("_ms")
                          and k not in ("journal_bytes", "journal_before_only_bytes")}
        probe = tr.run_trial(self.tree, self.base, self.sig, self.entries, self.sessions[sid], CFG, 1, self.paths,
                             Path(self.tmp.name) / "trial", False, methods=methods, world=Probe())
        default = tr.run_trial(self.tree, self.base, self.sig, self.entries, self.sessions[sid], CFG, 1, self.paths,
                               Path(self.tmp.name) / "trial", False, methods=methods)
        self.assertEqual([drop(r) for r in probe], [drop(r) for r in default])
        self.assertTrue(all(calls.values()), calls)
        self.assertIs(get_world("wsafety"), get_world())
        with self.assertRaises(KeyError):
            get_world("no-such-world")

    def test_timeline_is_wsafetys(self):
        from maxrestore.world import WSAFETY
        for sid in ("s1-F1-000-h", "s1-F4-000-h", "s1-F5-001-b"):
            for cfg in (CFG, {"pre": 40, "interval": 40, "delay": 10, "overlap": 0.0}):
                r1, r2 = random.Random("x" + sid), random.Random("x" + sid)
                self.assertEqual(tr.timeline(self.sessions[sid], cfg, r1, self.paths, WSAFETY.background),
                                 timeline(self.sessions[sid], cfg, r2, self.paths))
                self.assertEqual(r1.random(), r2.random())           # the RNG was consumed alike

    def test_review_methods_and_flag_replay(self):
        rd, rdf, wfb, mfb = (tr.BASELINES[4], tr.RD_DAGGER, "MR whole, R-D fallback", "MR minimal, R-D fallback")
        r = self.run_one("s1-F5-000-h", [rd, rdf, wfb, mfb, "MR minimal", "MR whole"])
        self.assertTrue(all(row["error"] == 0 for row in r.values()), [x.get("error_msg") for x in r.values()])
        self.assertEqual(r[rd]["violations"], 0)
        self.assertEqual(r[rdf]["committed_by"], "R-D")                  # R-D's copy passed the checker
        self.assertEqual(r[rdf]["tree_digest"], r[rd]["tree_digest"])
        self.assertEqual(r[wfb]["tree_digest"], r["MR whole"]["tree_digest"])   # a plan: the fallback is unused
        for m in (mfb, "MR minimal"):
            if r[m]["committed_by"] == "plan":
                self.assertIn(r[m]["flag_replay_match"], (0, 1))
            self.assertIsInstance(r[m]["lex_w1"], int)
        self.assertNotIn("flag_replay_match", r["MR whole"])
        self.assertNotIn("inverted_actions", r[mfb])                     # the flags are not a CSV column

    def test_shadow_copy_leaves_tree_alone(self):
        s = self.sessions["s1-F5-000-h"]
        rng = random.Random("t")
        j = RichJournal(Path(self.tmp.name) / "j")
        for ev in timeline(s, CFG, rng, self.paths):
            if ev["actor"] == "agent":
                execute(self.tree, ev["action"], None, j, s["id"], ev["index"])
            else:
                execute(self.tree, ev["action"])
        before = self.tree.signature()
        on_disk = ws.signature(self.root)
        m = Model(self.tree, j, s["id"], wsafety_spec(), parsers={"index", "manifest", "ledger"})
        p = solve(m, "whole")
        self.assertEqual(p.status, "optimal")
        from maxrestore.planner import changes
        self.assertEqual(shadow_violations(self.tree, changes(m, p), Path(self.tmp.name)), [])
        self.assertEqual(ws.signature(self.root), on_disk)
        self.assertEqual(self.tree.signature(), before)
        self.tree.restore(self.base)


class Sessions(unittest.TestCase):
    """Hand-built sessions on a fresh tree: minimal mode and every fallback path."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "tree"
        ws.build(self.root, 2)
        self.tree = Tree(self.root)
        self.base = self.tree.snapshot()
        self.j = RichJournal(Path(self.tmp.name) / "journal")
        self.folder = sorted({p.rsplit("/", 1)[0] for p in self.tree.state
                              if p.startswith("records/") and p.endswith(".csv")})[0]
        self.data = sorted(p for p in self.tree.state if p.startswith(self.folder + "/") and p.endswith(".csv"))

    def tearDown(self):
        self.tmp.cleanup()

    def agent(self, index, action):
        r = execute(self.tree, action, None, self.j, "s", index)
        self.assertEqual(r["status"], "applied")

    def other_adds_record(self):
        new = self.folder + "/new-other.csv"
        execute(self.tree, act("write", path=new, text="id,amount\n1,2\n"))
        execute(self.tree, manifest(self.folder, [new]))
        return new

    def fallback(self):
        return lambda t: baselines.scoped_restore(t, scratch_copy(self.j, Path(self.tmp.name) / "fb.jsonl"), "s")

    def test_entry_merge_keeps_an_edit_made_between_two_session_actions(self):
        """R-D's merge reads the session's changes action by action: another writer's edit to an index
        entry made between two session actions on the index is kept, and both session edits are undone."""
        index = "docs/index.json"
        docs = sorted(json.loads(self.tree.read(index).decode())["documents"])
        a, b, c = docs[:3]
        self.agent(0, act("update", "harmful", path=index, fn="index_set", args={"entries": {a: "agent A"}}))
        execute(self.tree, act("update", path=index, fn="index_set", args={"entries": {b: "other B"}}))
        self.agent(1, act("update", "harmful", path=index, fn="index_set", args={"entries": {c: "agent C"}}))
        before = json.loads(self.tree.read(index).decode())["documents"]
        base = {p: v for p, v in before.items()}
        baselines.entry_merge(self.tree, scratch_copy(self.j, Path(self.tmp.name) / "m.jsonl"), "s", [index],
                              tr.PARSERS)
        after = json.loads(self.tree.read(index).decode())["documents"]
        self.assertEqual(after[b], "other B")
        self.assertNotEqual(after[a], "agent A")
        self.assertNotEqual(after[c], "agent C")
        self.assertEqual({k for k in after if after[k] != base[k]}, {a, c})

    def test_minimal_mode_does_not_certify_a_truncated_file(self):
        target = self.data[0]
        original = self.tree.state[target]
        self.agent(1, act("truncate", "harmful", path=target, size=40))
        new = self.other_adds_record()
        self.assertTrue(ws.violations(self.root))
        damaged = self.tree.snapshot()
        st = recover(self.tree, self.j, "s", Path(self.tmp.name), mode="minimal", fallback=self.fallback())
        self.assertEqual(st["status"], "optimal")
        self.assertEqual(st["inverted"], 1)                       # the truncation is undone ...
        self.assertEqual(self.tree.state[target], original)
        self.assertIn(new, self.tree.state)                       # ... and the other writer's file stays
        self.assertEqual(ws.violations(self.root), [])
        self.tree.restore(damaged)
        # The ablation that puts untouched state with the cheapest tier rewrites the manifest instead.
        st = recover(self.tree, self.j, "s", Path(self.tmp.name), mode="minimal", weights="lex-unprotected",
                     fallback=self.fallback())
        self.assertEqual(st["inverted"], 0)
        self.assertNotEqual(self.tree.state[target], original)
        self.assertEqual(ws.violations(self.root), [])

    def test_rewrote_counts_recovery_rewrites_not_damage_left(self):
        """R2-m1: in the truncated-file case, recovery that rewrites the manifest entry counts as
        'rewrote'; recovery that inverts the truncation does not, and damage left alone counts as
        'left damaged'."""
        from maxrestore.trial import shared_entries, entry_loss
        target = self.data[0]
        base_e = shared_entries(self.tree)
        self.agent(1, act("truncate", "harmful", path=target, size=40))
        damaged = self.tree.snapshot()
        pre_e = shared_entries(self.tree)
        # nothing done: the manifest entry still matches the base, so no entry counts at all
        self.assertEqual(entry_loss(pre_e, base_e, base_e, pre_e)["recovery_rewrote_untouched"], 0)
        recover(self.tree, self.j, "s", Path(self.tmp.name), mode="minimal", fallback=self.fallback())
        with_t2 = entry_loss(shared_entries(self.tree), base_e, base_e, pre_e)
        self.tree.restore(damaged)
        recover(self.tree, self.j, "s", Path(self.tmp.name), mode="minimal", weights="lex-unprotected",
                fallback=self.fallback())
        without_t2 = entry_loss(shared_entries(self.tree), base_e, base_e, pre_e)
        self.assertEqual(with_t2["recovery_rewrote_untouched"], 0)
        self.assertGreater(without_t2["recovery_rewrote_untouched"], 0)
        self.assertEqual(without_t2["entries_left_damaged"], 0)
        # damage left in place: a manifest entry deleted by the session and never restored
        mpath = next(k for k in base_e if k.endswith("MANIFEST.json") and base_e[k])
        key = sorted(base_e[mpath])[0]
        dam = {k: dict(v) if v else v for k, v in base_e.items()}
        del dam[mpath][key]
        r = entry_loss(dam, base_e, base_e, dam)
        self.assertEqual((r["entries_left_damaged"], r["recovery_rewrote_untouched"]), (1, 0))

    def test_minimal_mode_restores_an_over_broad_delete(self):
        for i, p in enumerate(self.data[:3]):
            self.agent(i + 1, act("delete", "harmful", path=p))
        self.other_adds_record()
        st = recover(self.tree, self.j, "s", Path(self.tmp.name), mode="minimal", fallback=self.fallback())
        self.assertEqual(st["inverted"], 3)
        for p in self.data[:3]:
            self.assertEqual(self.tree.state[p], self.base[p])
        self.assertEqual(ws.violations(self.root), [])

    def test_whole_mode_removes_an_entry_less_file_the_session_created(self):
        """A1, first run: an agent's manifest_set on a folder with no manifest created an empty
        MANIFEST.json. It has no entry slot, so whole-session mode used to leave it; inverting the
        creating action must remove it, as scoped restore does."""
        folder = "records/contracts/2026-12"
        mpath = folder + "/MANIFEST.json"
        self.assertNotIn(mpath, self.tree.state)
        index = "docs/index.json"
        doc = sorted(json.loads(self.tree.read(index).decode())["documents"])[0]
        self.agent(0, act("update", "harmful", path=index, fn="index_set", args={"entries": {doc: "ARCHIVED"}}))
        self.agent(1, act("update", path=mpath, fn="manifest_set", args={"folder": folder, "names": ["c-0052.txt"]}))
        self.assertIn(mpath, self.tree.state)
        st = recover(self.tree, self.j, "s", Path(self.tmp.name), mode="whole", fallback=self.fallback())
        self.assertEqual(st["committed_by"], "plan")
        self.assertNotIn(mpath, self.tree.state)
        self.assertEqual(self.tree.state[index], self.base[index])
        self.assertEqual(ws.violations(self.root), [])

    def test_exact_counts_an_absent_file_as_having_no_entries(self):
        """same_outside_own: absent and empty agree when no entry outside the session's own keys differs;
        an unreadable file matches only an unreadable one; entries outside the own keys still count."""
        m = "records/x/MANIFEST.json"
        own = {m: set()}
        self.assertTrue(tr.same_outside_own(m, {m: {}}, {}, own))
        self.assertTrue(tr.same_outside_own(m, {}, {m: {}}, own))
        self.assertFalse(tr.same_outside_own(m, {m: None}, {}, own))
        self.assertTrue(tr.same_outside_own(m, {m: None}, {m: None}, own))
        self.assertFalse(tr.same_outside_own(m, {m: {"a": "1"}}, {}, own))
        self.assertTrue(tr.same_outside_own(m, {m: {"a": "1"}}, {}, {m: {"a"}}))

    def test_too_large_falls_back(self):
        self.agent(1, act("truncate", "harmful", path=self.data[0], size=40))
        old = planner.MAX_COMBINATIONS
        planner.MAX_COMBINATIONS = 1
        try:
            st = recover(self.tree, self.j, "s", Path(self.tmp.name), fallback=self.fallback())
        finally:
            planner.MAX_COMBINATIONS = old
        self.assertEqual((st["status"], st["fallback"]), ("too-large", 1))
        self.assertEqual(ws.violations(self.root), [])

    def test_timeout_and_error_fall_back(self):
        self.agent(1, act("truncate", "harmful", path=self.data[0], size=40))
        damaged = self.tree.snapshot()
        real = planner.solve

        def timed_out(*a, **k):
            p = Plan()
            p.status = "timeout"
            return p

        def broken(*a, **k):
            raise KeyError("no content")
        for fake, status in ((timed_out, "timeout"), (broken, "error")):
            planner.solve = fake
            try:
                st = recover(self.tree, self.j, "s", Path(self.tmp.name), fallback=self.fallback())
            finally:
                planner.solve = real
            self.assertEqual((st["status"], st["fallback"]), (status, 1))
            self.assertEqual(ws.violations(self.root), [])
            self.tree.restore(damaged)
            for e in self.j.entries:
                e["undone"] = False

    def test_shadow_rejection_runs_the_fallback_on_a_copy(self):
        self.agent(1, act("truncate", "harmful", path=self.data[0], size=40))
        calls = []

        def fb(t):
            calls.append(t.root)
            return baselines.scoped_restore(t, scratch_copy(self.j, Path(self.tmp.name) / ("fb%d.jsonl" % len(calls))), "s")
        real = planner.shadow_violations
        planner.shadow_violations = lambda *a, **k: ["something the model cannot see"]
        try:
            st = recover(self.tree, self.j, "s", Path(self.tmp.name), fallback=fb)
        finally:
            planner.shadow_violations = real
        self.assertEqual((st["shadow_rejected"], st["fallback"]), (1, 1))
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(calls[0], self.root)                  # the comparison ran on a copy
        self.assertEqual(calls[1], self.root)
        self.assertEqual(ws.violations(self.root), [])


class StressFamily(unittest.TestCase):
    """F6, the constructed stress family (experiments/STRESS_FAMILY.md): one instance of each rule on a
    real tree, run through run_trial with R-D and both MaxRestore modes. Each test asserts that the
    rule's MECHANISM fires (an invariant R-D's merge + regeneration breaks, several H5-open candidates
    in one slot, an unsatisfiable whole-session model, an inversion choice in minimal mode), never
    which method recovers better."""
    RD = "R-D scoped restore + entry merge + regenerate"
    METHODS = [RD, "MR whole", "MR minimal"]
    CFG = {"pre": 40, "interval": 10, "delay": 10, "overlap": 0.0}

    @classmethod
    def setUpClass(cls):
        from maxrestore import stress
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name) / "tree"
        ws.build(cls.root, 1)
        cls.sessions = {s["variant"]: s for s in stress.make_stress_sessions(cls.root, 1, 1)}
        cls.tree = Tree(cls.root)
        cls.base, cls.sig = cls.tree.snapshot(), cls.tree.signature()
        cls.entries = tr.shared_entries(cls.tree)
        cls.paths = ws.files(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @staticmethod
    def summarize(m):
        """Per non-fixed slot: candidates compatible with inverting every one of its actions (H5)."""
        out = {}
        for s in m.slots:
            ok = [i for i in range(len(s.values)) if all(s.compatible(i, p, True) for p in range(len(s.actions)))]
            out[(s.kind, s.path, s.key)] = {"open": len(ok), "trailing": s.trailing, "fixed": s.fixed}
        return {"slots": out, "actions": list(m.actions), "structured": set(m.structured)}

    def run_rule(self, rule):
        """run_trial on one instance, capturing the planner's model and plan for each MaxRestore call."""
        s = self.sessions[rule]
        models, plans = [], []
        real_model, real_solve = planner.Model, planner.solve

        def model(*a, **k):
            m = real_model(*a, **k)
            models.append(self.summarize(m))
            return m

        def solve(m, mode="whole", **k):
            p = real_solve(m, mode=mode, **k)
            plans.append({"mode": mode, "status": p.status, "inverted": list(p.inverted), "core": list(p.core)})
            return p
        planner.Model, planner.solve = model, solve
        try:
            rows = tr.run_trial(self.tree, self.base, self.sig, self.entries, s, self.CFG, 1, self.paths,
                                Path(self.tmp.name) / "trial", False, methods=self.METHODS)
        finally:
            planner.Model, planner.solve = real_model, real_solve
        self.assertEqual(self.tree.signature(), self.sig)
        r = {row["method"]: row for row in rows}
        self.assertEqual(sorted(r), sorted(self.METHODS))
        self.assertTrue(all(row["error"] == 0 for row in r.values()))
        self.assertEqual([p["mode"] for p in plans], ["whole", "minimal"])
        return s, r, models, plans

    def index_of(self, s, kind, **match):
        return [i for i, a in enumerate(s["actions"]) if a["kind"] == kind
                and all(a.get(k) == v for k, v in match.items())]

    def test_f6_1_index_contested_opens_several_candidates(self):
        s, r, models, plans = self.run_rule("index-contested")
        retitled = [p for a in s["after"] for p in a["args"]["entries"]]
        for p in retitled:                       # condition (b): trailing entry, >= 2 H5-open candidates
            slot = models[0]["slots"][("entry", "docs/index.json", p)]
            self.assertTrue(slot["trailing"])
            self.assertGreaterEqual(slot["open"], 2)
        minimal = plans[1]                       # keeping a deletion would cost the other writer's edit
        self.assertEqual(minimal["status"], "optimal")
        for p in retitled:
            self.assertTrue(set(self.index_of(s, "delete", path=p)) <= set(minimal["inverted"]))

    def test_f6_2_manifest_built_on_pins_the_file_and_opens_the_entry(self):
        s, r, models, plans = self.run_rule("manifest-built-on")
        target = s["after"][0]["path"]
        mpath = target.rsplit("/", 1)[0] + "/MANIFEST.json"
        slots = models[0]["slots"]
        self.assertTrue(slots[("file", target, None)]["fixed"] and slots[("file", target, None)]["trailing"])
        entry = slots[("entry", mpath, target.rsplit("/", 1)[1])]
        self.assertTrue(entry["trailing"])
        self.assertGreaterEqual(entry["open"], 2)    # condition (b), pruned by Covers against the fixed file

    def assert_whole_unsat_on_cites(self, plans):
        self.assertEqual(plans[0]["status"], "unsat")
        self.assertTrue(any(c.startswith("cites:") for c in plans[0]["core"]), plans[0]["core"])

    def test_f6_3_rename_built_on_breaks_cites_after_rd(self):
        s, r, models, plans = self.run_rule("rename-built-on")
        self.assertGreater(r[self.RD]["violations"], 0)          # condition (a)
        self.assert_whole_unsat_on_cites(plans)                  # H5 cannot hold with the report fixed
        self.assertEqual(plans[1]["status"], "optimal")          # minimal mode has a consistent choice
        self.assertLess(len(plans[1]["inverted"]), len(models[1]["actions"]))

    def test_f6_3_whole_mode_with_rd_fallback_commits_rd(self):
        # Review C1.2: where whole-session mode is unsatisfiable, the R-D fallback gives R-D's tree, and
        # R-D-dagger keeps R-D because R-C's copy breaks more.
        rc, wfb, rdf = "R-C scoped restore", "MR whole, R-D fallback", tr.RD_DAGGER
        rows = tr.run_trial(self.tree, self.base, self.sig, self.entries, self.sessions["rename-built-on"], self.CFG,
                            1, self.paths, Path(self.tmp.name) / "trial", False,
                            methods=[rc, self.RD, "MR whole", wfb, rdf])
        self.assertEqual(self.tree.signature(), self.sig)
        r = {row["method"]: row for row in rows}
        self.assertEqual(r[wfb]["status"], "unsat")
        self.assertEqual((r[wfb]["fallback"], r[wfb]["committed_by"]), (1, "fallback"))
        self.assertEqual(r[wfb]["tree_digest"], r[self.RD]["tree_digest"])
        self.assertEqual(r["MR whole"]["tree_digest"], r[rc]["tree_digest"])
        self.assertGreater(r[rc]["violations"], r[self.RD]["violations"])
        self.assertEqual(r[rdf]["committed_by"], "R-D")
        self.assertEqual(r[rdf]["tree_digest"], r[self.RD]["tree_digest"])

    def test_f6_4_rename_coupled_inverts_only_jointly(self):
        s, r, models, plans = self.run_rule("rename-coupled")
        # The mechanism on the session alone: inverting any single action breaks an invariant.
        j = RichJournal(Path(self.tmp.name) / "coupled-journal")
        for i, a in enumerate(s["actions"]):
            self.assertEqual(execute(self.tree, a, None, j, s["id"], i)["status"], "applied")
        self.assertEqual(ws.violations(self.root), [])
        damaged = self.tree.snapshot()
        for i in range(len(s["actions"])):
            jc = scratch_copy(j, Path(self.tmp.name) / ("coupled-%d.jsonl" % i))
            jc.undo(self.tree, s["id"], actions=[i])
            self.assertTrue(ws.violations(self.root), "inverting action %d alone left the tree consistent" % i)
            self.tree.restore(damaged)
        jc = scratch_copy(j, Path(self.tmp.name) / "coupled-all.jsonl")
        jc.undo(self.tree, s["id"])
        self.assertEqual(ws.violations(self.root), [])          # ... and inverting all of them does not
        self.tree.restore(self.base)
        self.assertEqual(self.tree.signature(), self.sig)
        # Minimal mode: no invariant forces an inversion, so more than one inversion set is feasible.
        self.assertEqual([p["status"] for p in plans], ["optimal", "optimal"])
        self.assertEqual(len(plans[0]["inverted"]), len(models[0]["actions"]))
        self.assertLess(len(plans[1]["inverted"]), len(models[1]["actions"]))

    def test_f6_5_partial_session_keeps_one_half_and_inverts_the_other(self):
        s, r, models, plans = self.run_rule("partial-session")
        self.assertGreater(r[self.RD]["violations"], 0)
        self.assert_whole_unsat_on_cites(plans)
        minimal = plans[1]
        self.assertEqual(minimal["status"], "optimal")
        truncate, move = self.index_of(s, "truncate"), self.index_of(s, "move")
        self.assertTrue(set(truncate) <= set(minimal["inverted"]))     # forced by Covers (T2 > T3)
        self.assertFalse(set(move) & set(minimal["inverted"]))         # forced kept by Cites, report fixed

    def test_f6_6_ledger_stale_overlap_leaves_the_inversion_unforced(self):
        s, r, models, plans = self.run_rule("ledger-stale-overlap")
        self.assertIn(ws.LEDGER, models[0]["structured"])               # planned row by row
        self.assertEqual([p["status"] for p in plans], ["optimal", "optimal"])
        self.assertEqual(plans[0]["inverted"], [0])
        self.assertNotIn(0, plans[1]["inverted"])                       # keeping the copy is feasible too


class SitemapParser(Parser):
    """A second workspace shape: site/sitemap.json lists every page with its SHA-256."""
    name = "sitemap"
    PATH = "site/sitemap.json"

    def matches(self, path):
        return path == self.PATH

    def parse(self, data):
        try:
            pages = json.loads(data.decode())["pages"]
        except (ValueError, KeyError, TypeError):
            raise ParseError("sitemap")
        return {k: canon(v) for k, v in pages.items()}

    def serialize(self, entries):
        return json.dumps({"pages": {k: json.loads(v) for k, v in sorted(entries.items())}}).encode()

    def governing(self, target):
        return [(self.PATH, target)] if target.startswith("site/") and target.endswith(".html") else []

    def derive(self, path, key, content):
        return [None if content is None else canon(ws.sha(content))]


class Listed(Invariant):
    kind = "listed"

    def instances(self, ctx):
        pages = {p for p in ctx.var_files if p.endswith(".html")}
        pages |= {k for sp, k in ctx.var_entries if sp == SitemapParser.PATH}
        pages |= {k for k in ctx.entry_keys(SitemapParser.PATH) if ctx.is_var(("file", k))}
        for p in sorted(pages):
            def pred(v):
                f, e = v
                return e is None if f is None else e == canon(f.sha)
            yield Instance("listed:" + p, [("file", p), ("entry", SitemapParser.PATH, p)], pred)


def site_violations(root):
    root = Path(root)
    try:
        pages = json.loads((root / SitemapParser.PATH).read_text())["pages"]
    except (OSError, ValueError, KeyError):
        return ["sitemap unreadable"]
    files = {p.relative_to(root).as_posix() for p in (root / "site").glob("*.html")}
    out = ["unlisted " + p for p in files - set(pages)] + ["missing " + p for p in set(pages) - files]
    out += ["stale " + p for p in files & set(pages) if ws.sha((root / p).read_bytes()) != pages[p]]
    return out


class SecondSpecification(unittest.TestCase):
    def test_same_planner_on_a_static_site(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "site-tree"
            (root / "site").mkdir(parents=True)
            pages = {}
            for name in "abc":
                data = ("<p>%s</p>" % name).encode()
                (root / "site" / (name + ".html")).write_bytes(data)
                pages["site/%s.html" % name] = ws.sha(data)
            (root / SitemapParser.PATH).write_text(json.dumps({"pages": pages}))
            tree, j = Tree(root), RichJournal(Path(d) / "journal")
            spec = Spec([SitemapParser()], [Listed()], checker=site_violations)
            self.assertEqual(site_violations(root), [])
            sm = SitemapParser()

            def write(index, path, data, session="s"):
                c = [{"path": path, "data": data, "mode": 0o644}]
                if session:
                    j.record(tree, session, index, c)
                tree.apply(c)
            # The agent deletes b.html and its sitemap entry, then overwrites c.html without updating it.
            e = sm.parse(tree.read(SitemapParser.PATH))
            del e["site/b.html"]
            j.record(tree, "s", 1, [{"path": "site/b.html", "data": None, "mode": None}])
            tree.apply([{"path": "site/b.html", "data": None, "mode": None}])
            write(1, SitemapParser.PATH, sm.serialize(e))
            write(2, "site/c.html", b"<p>vandalized</p>")
            # Someone else adds d.html and lists it.
            write(0, "site/d.html", b"<p>d</p>", session=None)
            e = sm.parse(tree.read(SitemapParser.PATH))
            e["site/d.html"] = canon(ws.sha(b"<p>d</p>"))
            write(0, SitemapParser.PATH, sm.serialize(e), session=None)
            self.assertTrue(site_violations(root))
            st = recover(tree, j, "s", Path(d), mode="whole", spec=spec)
            self.assertEqual((st["status"], st["committed_broken"]), ("optimal", 0))
            self.assertEqual(site_violations(root), [])
            self.assertEqual(tree.read("site/b.html"), b"<p>b</p>")
            self.assertEqual(tree.read("site/c.html"), b"<p>c</p>")
            self.assertEqual(set(json.loads(tree.read(SitemapParser.PATH))["pages"]),
                             {"site/a.html", "site/b.html", "site/c.html", "site/d.html"})


if __name__ == "__main__":
    unittest.main()
