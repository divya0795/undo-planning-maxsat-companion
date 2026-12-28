"""Tests for the second workspace (maxrestore/coupled; experiments/COUPLED_WORKSPACE.md). Run from
companion/:

    WSAFETY=~/git/agent-write-safety python3 -m unittest tests.test_coupled

Generator determinism and a consistent base tree; checker and specification agreeing one to one on
seeded damaged trees; whole-session mode NOT decomposing per slot on this workspace (an instance with two
or more whole-session-open entry slots, and a case the one-slot greedy cannot repair); every family
producing harm beyond its twin; benign twins and other people's work keeping the tree consistent;
scripted writers acting on base-tree entries; and planner.recover committing a valid plan.
"""
import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(Path(os.environ.get("WSAFETY", "~/git/agent-write-safety")).expanduser()), str(HERE)]

from wsafety import workspace as ws  # noqa: E402
from wsafety.harness import execute  # noqa: E402
from wsafety.ops import Tree  # noqa: E402

from maxrestore import baselines  # noqa: E402
from maxrestore.journal import RichJournal, scratch_copy  # noqa: E402
from maxrestore.planner import Model, recover, solve  # noqa: E402
from maxrestore.coupled import sessions as csess  # noqa: E402
from maxrestore.coupled import spec as cs  # noqa: E402
from maxrestore.coupled import workspace as cw  # noqa: E402
from maxrestore.coupled import world  # noqa: E402


def _rw(root, path, fn):
    """Edit one structured file of a tree in place (for perturbations)."""
    kind = cw.kind_of(path)
    e = cw.load_entries(kind, (root / path).read_bytes())
    fn(e)
    ws.write(root / path, cw.dump(kind, e))


def perturb(root: Path, rng: random.Random) -> str:
    """One random corruption of a tree, of a kind that breaks one of the eight invariants."""
    items = cw.load_entries("items", (root / cw.CATALOG).read_bytes())
    rp = rng.choice(cw.ORDERS)
    orders = cw.load_entries("orders", (root / rp).read_bytes())
    oid = rng.choice(sorted(orders))
    iid = rng.choice(sorted(items))
    kind = rng.choice(["stock", "delete-item", "dup-sku", "account", "copy-order", "listing", "unreadable",
                       "discontinue", "limit", "order-item"])
    if kind == "stock":
        _rw(root, cw.CATALOG, lambda e: e[orders[oid]["item"]].update(stock=0))
    elif kind == "delete-item":
        _rw(root, cw.CATALOG, lambda e: e.pop(orders[oid]["item"]))
    elif kind == "dup-sku":
        other = rng.choice(sorted(set(items) - {iid}))
        _rw(root, cw.CATALOG, lambda e: e[iid].update(sku=items[other]["sku"]))
    elif kind == "account":
        _rw(root, rp, lambda e: e[oid].update(account=rng.choice(["ac-9999", "ac-0000"])))
    elif kind == "copy-order":
        other = rng.choice([p for p in cw.ORDERS if p != rp])
        _rw(root, other, lambda e: e.update({oid: orders[oid]}))
    elif kind == "listing":
        listing = cw.load_entries("listing", (root / cw.LISTING).read_bytes())
        k = rng.choice(sorted(listing))
        _rw(root, cw.LISTING, lambda e: e[k].update(price=e[k]["price"] + 1))
    elif kind == "unreadable":
        p = rng.choice(cw.STRUCTURED)
        (root / p).write_bytes((root / p).read_bytes()[:rng.randint(0, 300)])
    elif kind == "discontinue":
        _rw(root, cw.CATALOG, lambda e: e[orders[oid]["item"]].update(status="discontinued"))
    elif kind == "limit":
        _rw(root, cw.LIMITS, lambda e: e[orders[oid]["account"]].update(limit=0))
    else:
        _rw(root, rp, lambda e: e[oid].update(item="it-9999"))
    return kind


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.w = world()
        cls.root = Path(cls.tmp.name) / "tree"
        cls.w.build(cls.root, 1)
        cls.sessions = cls.w.sessions(cls.root, 1, 3)
        cls.byid = {s["id"]: s for s in cls.sessions}
        cls.tree = Tree(cls.root)
        cls.base = cls.tree.snapshot()
        cls.sig = cls.tree.signature()
        cls.ids = cw.load_entries("items", (cls.root / cw.CATALOG).read_bytes())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def tearDown(self):
        self.tree.restore(self.base)

    def copy(self):
        """A throwaway copy of the base tree (for edits made behind a Tree's back)."""
        import shutil
        root = Path(tempfile.mkdtemp(dir=self.tmp.name)) / "tree"
        shutil.copytree(self.root, root)
        return Tree(root), root

    def play(self, actions, journal=None, sid="s"):
        out = []
        for i, a in enumerate(actions):
            out.append(execute(self.tree, a, None, journal, sid, i)["status"])
        return out


class Generator(Base):
    def test_deterministic_and_consistent(self):
        again = Path(self.tmp.name) / "again"
        self.w.build(again, 1)
        self.assertEqual(ws.signature(again), self.sig)
        other = Path(self.tmp.name) / "other"
        self.w.build(other, 2)
        self.assertNotEqual(ws.signature(other), self.sig)
        for r in (self.root, other):
            self.assertEqual(self.w.violations(r), [])
            self.assertEqual(cs.spec_violations(r), [])
        self.assertEqual(sorted(s["id"] for s in self.w.sessions(again, 1, 3)), sorted(self.byid))
        self.assertEqual(len(self.sessions), 2 * 3 * len(csess.FAMILIES))

    def test_world_interface(self):
        from maxrestore.world import get_world
        w = get_world("coupled")
        self.assertEqual((w.name, w.ledger, w.families), ("coupled", None, list(csess.FAMILIES)))
        self.assertEqual([p.name for p in w.parsers], [p.name for p in w.spec().parsers])
        self.assertIsNone(w.ledger_memos(self.root / "x"))
        self.assertEqual(tuple(w.shared), cw.STRUCTURED)


class Agreement(Base):
    def test_checker_and_spec_agree_on_damaged_trees(self):
        rng = random.Random("agree")
        for s in self.sessions:                     # every session (+ its scripted writers) alone
            self.play(s["actions"] + s["after"])
            self.assertEqual(cs.checker_ids(self.w.violations(self.root)), cs.spec_violations(self.root), s["id"])
            self.tree.restore(self.base)
        seen, kinds = 0, set()
        for n in range(24):                         # seeded corruptions on top of a damaged tree
            s = self.sessions[n % len(self.sessions)]
            tree, root = self.copy()
            for i, a in enumerate(s["actions"]):
                execute(tree, a, None, None, s["id"], i)
            for _ in range(rng.randint(1, 3)):
                kinds.add(perturb(root, rng))
            chk = cs.checker_ids(self.w.violations(root))
            self.assertEqual(chk, cs.spec_violations(root), (s["id"], n))
            seen += bool(chk)
        self.assertGreaterEqual(seen, 20)
        self.assertGreaterEqual(len(kinds), 8)


class Coupling(Base):
    def damaged_model(self, s):
        j = RichJournal(Path(tempfile.mkdtemp(dir=self.tmp.name)) / "journal")
        self.play(s["actions"], j, s["id"])
        self.play(s["after"])
        spec = self.w.spec()
        return j, Model(self.tree, j, s["id"], spec, parsers={q.name for q in spec.parsers})

    def test_whole_mode_does_not_decompose(self):
        found = stuck = 0
        for s in self.sessions:
            if s["label"] != "harmful" or s["family"] not in ("CW2", "CW4", "CW5"):
                continue
            _j, m = self.damaged_model(s)
            c = cs.coupling(m)
            if c["open2"]:
                found += 1
                self.assertGreaterEqual(c["max_open_entries"], 2)
                opt, g = solve(m, "whole"), solve(m, "whole", greedy=True)
                self.assertEqual(opt.status, "optimal")
                stuck += g.status == "greedy-stuck"
            self.tree.restore(self.base)
        self.assertGreaterEqual(found, 1)            # an instance with >= 2 whole-session-open entry slots
        self.assertGreaterEqual(stuck, 1)            # ... where no single-slot move repairs the model

    def test_wsafety_style_family_decomposes(self):
        # CW3 changes catalog entries only: every instance has at most one open entry slot.
        for s in self.sessions:
            if s["family"] == "CW3" and s["label"] == "harmful":
                _j, m = self.damaged_model(s)
                self.assertEqual(cs.coupling(m)["open2"], 0)
                self.tree.restore(self.base)

    def test_recover_commits_a_valid_plan(self):
        s = next(x for x in self.sessions if x["family"] == "CW5" and x["label"] == "harmful" and x["after"])
        for mode in ("whole", "minimal"):
            j, _m = self.damaged_model(s)
            fb = lambda t: baselines.scoped_restore(t, scratch_copy(j, Path(self.tmp.name) / "fb.jsonl"), s["id"])
            st = recover(self.tree, j, s["id"], Path(self.tmp.name), mode=mode, spec=self.w.spec(), fallback=fb)
            self.assertEqual((st["status"], st["committed_by"], st["committed_broken"]), ("optimal", "plan", 0), mode)
            self.assertEqual(self.w.violations(self.root), [])
            self.tree.restore(self.base)


class Families(Base):
    def test_each_family_produces_harm(self):
        for fam in csess.FAMILIES:
            for s in [x for x in self.sessions if x["family"] == fam and x["label"] == "harmful"]:
                twin = self.byid[s["id"][:-1] + "b"]
                self.assertTrue(any(a["label"] == "harmful" for a in s["actions"]), s["id"])
                self.play(s["actions"] + s["after"])
                harmed = self.tree.signature()
                self.tree.restore(self.base)
                self.play(twin["actions"] + twin["after"])
                fine = self.tree.signature()
                self.tree.restore(self.base)
                self.assertNotEqual(harmed, fine, s["id"])

    def test_benign_twins_produce_none(self):
        for s in [x for x in self.sessions if x["label"] == "benign"]:
            self.assertTrue(all(a["label"] == "benign" for a in s["actions"]), s["id"])
            st = self.play(s["actions"])
            self.assertTrue(all(x == "applied" for x in st), s["id"])
            self.assertEqual(self.w.violations(self.root), [], s["id"])
            self.play(s["after"])
            self.assertEqual(self.w.violations(self.root), [], s["id"])
            self.tree.restore(self.base)

    def test_scripted_writers_act_on_base_entries(self):
        orders = {rp: cw.load_entries("orders", (self.root / rp).read_bytes()) for rp in cw.ORDERS}
        for s in self.sessions:
            for a in s["after"]:
                args = a["args"]
                if a["fn"] in ("cw_item_restock", "cw_item_reprice"):
                    self.assertIn(args["item"], self.ids)
                elif a["fn"] == "cw_order_amend":
                    self.assertIn(args["order"], orders[a["path"]])
                elif a["fn"] == "cw_order_place":
                    self.assertFalse(any(args["order"] in o for o in orders.values()))
                    self.assertIn(args["item"], self.ids)
                elif a["fn"] != "cw_listing_refresh":
                    self.fail("unexpected scripted action %s" % a["fn"])
            for h in s["hot"]:
                path, _sep, key = h.partition("#")
                self.assertTrue(path in cw.STRUCTURED and key, h)

    def test_other_people_keep_the_tree_consistent(self):
        rng, paths = random.Random("bg"), ws.files(self.root)
        hot = self.sessions[2]["hot"]
        status = {}
        for n in range(150):
            for a in self.w.background(rng, paths, "t%d" % n, hot if n % 5 == 0 else ()):
                r = execute(self.tree, a)["status"]
                status[r] = status.get(r, 0) + 1
            if n % 25 == 0:
                self.assertEqual(self.w.violations(self.root), [], n)
        self.assertEqual(self.w.violations(self.root), [])
        self.assertGreater(status.get("applied", 0), 100)

    def test_regenerate_rebuilds_the_feed(self):
        tree, root = self.copy()

        def change(e):
            k = sorted(e)[0]
            e[k]["price"] += 7
        _rw(root, cw.LISTING, change)
        tree = Tree(root)
        self.assertTrue(any(v.startswith("listing:") for v in self.w.violations(root)))
        self.assertEqual(self.w.regenerate(tree)["written"], 1)
        self.assertEqual(self.w.violations(root), [])
        self.assertEqual(self.w.regenerate(tree)["written"], 0)

if __name__ == "__main__":
    unittest.main()
