"""MaxRestore's planner: slots, the weighted MaxSAT encoding, solving, and validation before commit.

Model
-----
A *slot* is one thing whose final value the plan chooses: a whole file (for files without a parser, or
whose versions could not all be parsed) or one entry of a shared structured file. Each slot has a
small list of candidate values:

  * its current value (keeps everything written since, the agent's and other writers' edits);
  * its value before each journaled agent action that changed it (inverting that action and every
    later agent action on the slot);
  * for entries, values recomputed from the file the entry describes (e.g. a fresh manifest checksum
    for each candidate content of that file), and absence.

A Boolean x_a means "invert agent action a". Number the agent actions that changed a slot b_1..b_m.
Each candidate value carries the stages of the slot's history at which it occurs: the value before
b_j occurs at stage j-1, and the value the session left at stage m. A value is compatible with
inverting b_j if it occurs at some stage < j, and with keeping b_j if it occurs at some stage >= j
(paper, Section 3.2; in the code a value keeps the smallest and largest of its stages, smin/smax, and
action positions are 0-based, so "stage < j" is smin <= pos and "stage >= j" is smax > pos). Values
whose provenance does not involve the agent (recomputed values, or the current value when another
writer overwrote the agent's effect) are compatible with both.

A plain file that another writer changed after the agent's last write keeps its current value (hard):
it is never inverted wholesale. An entry in that position may still be inverted, at a soft cost.

Encoding (weighted partial MaxSAT)
----------------------------------
hard   one-hot choice per slot; x/choice linking; every invariant instance, compiled by enumerating the
       candidate combinations of its (few) variable slots and forbidding each violating combination;
       in whole-session mode, x_a for every action.
soft   lexicographic tiers:  T1 keep each edit by another writer  >  T2 leave each slot the session did
       not change as it is  >  T3 keep each of the session's own actions (minimal mode only)  >  T4 leave
       each slot the session changed as it is (fewer writes).

T2 sits above T3 so that minimal mode cannot satisfy an invariant by rewriting state the session never
touched (e.g. recomputing a manifest checksum to certify a file the agent truncated) instead of
inverting the action that broke it.

The optimum is a least-collateral repair within the candidate values: no plan that satisfies the
invariants violates fewer T1 clauses; among those, none violates fewer T2 clauses; and so on.
"""
from __future__ import annotations

import itertools
import os
import random
import shutil
import tempfile
import threading
import time
import traceback
from collections import OrderedDict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from pysat.examples.rc2 import RC2, RC2Stratified
from pysat.formula import WCNF
from pysat.solvers import Solver

from wsafety import workspace as ws
from wsafety.ops import Tree

from .journal import RichJournal
from .spec import ParseError, Spec, wsafety_spec

MAX_COMBINATIONS = 1 << 16          # an invariant instance over more candidate combinations is refused
TIME_LIMIT = 60.0                   # seconds for the solver (and again for core extraction); then fall back


class TooLarge(Exception):
    pass


class FileView:
    """A candidate file value as invariant predicates see it."""
    __slots__ = ("path", "sha", "mode", "_store")

    def __init__(self, path, sha, mode, store):
        self.path, self.sha, self.mode, self._store = path, sha, mode, store

    @property
    def data(self) -> bytes:
        return self._store.get(self.path, self.sha)


class Store:
    """File contents by SHA-256, from the journal's blobs or the current tree."""

    def __init__(self, tree: Tree, journal: RichJournal):
        self.tree, self.journal, self.cache = tree, journal, {}

    def get(self, path: str, sha: str) -> bytes:
        if sha not in self.cache:
            data = self.journal.blob(sha)
            if data is None and self.tree.state.get(path, (None,))[0] == sha:
                data = self.tree.read(path)
            if data is None:
                raise KeyError("no content for %s (%s)" % (path, sha[:12]))
            self.cache[sha] = data
        return self.cache[sha]


class Slot:
    __slots__ = ("sid", "kind", "path", "key", "values", "smin", "smax", "neutral", "actions", "cur", "fixed",
                 "gaps", "trailing")

    def __init__(self, sid, kind, path, key=None):
        self.sid, self.kind, self.path, self.key = sid, kind, path, key
        self.values: List = []          # candidate values (file: None | (sha, mode); entry: None | str)
        self.smin: List[Optional[int]] = []
        self.smax: List[Optional[int]] = []
        self.neutral: List[bool] = []
        self.actions: List[int] = []    # agent actions that changed this slot, in order
        self.cur = 0                    # index of the current value
        self.fixed = False
        self.gaps: List[int] = []       # other writers' edits between the slot's agent actions g and g+1
        self.trailing = False           # another writer changed the slot after the agent's last change

    def add(self, value, stage=None, neutral=False) -> int:
        if value in self.values:
            i = self.values.index(value)
        else:
            self.values.append(value)
            self.smin.append(None)
            self.smax.append(None)
            self.neutral.append(False)
            i = len(self.values) - 1
        if neutral and self.smin[i] is None:
            # A recomputed value (or one that only another writer produced) is compatible with any
            # choice of x. A value that also occurs in the agent's history keeps that provenance:
            # otherwise an entry the agent deleted could stay deleted under "invert this action".
            self.neutral[i] = True
        if stage is not None:
            self.neutral[i] = False
            self.smin[i] = stage if self.smin[i] is None else min(self.smin[i], stage)
            self.smax[i] = stage if self.smax[i] is None else max(self.smax[i], stage)
        return i

    def compatible(self, i: int, pos: int, inverted: bool) -> bool:
        if self.trailing and i == self.cur:            # another writer overwrote the agent's effect
            return True
        if self.neutral[i] or self.smin[i] is None:
            return True
        return self.smin[i] <= pos if inverted else self.smax[i] > pos


class Model:
    """Slots, actions and invariant instances for one session on one tree."""

    def __init__(self, tree: Tree, journal: RichJournal, session: str, spec: Spec,
                 entry_merge: bool = True, parsers: Optional[set] = None, derived: bool = True):
        self.tree, self.journal, self.session, self.spec = tree, journal, session, spec
        self.enabled = parsers if entry_merge else set()
        self.derived = derived
        self.store = Store(tree, journal)
        self.slots: List[Slot] = []
        self.file_slot: Dict[str, Slot] = {}
        self.entry_slot: Dict[Tuple[str, str], Slot] = {}
        self.structured: Dict[str, dict] = {}       # path -> {"parser", "versions", "cur", "first_before"}
        self._const_parse: Dict[str, Optional[dict]] = {}
        self._memo: Dict = {}
        self.actions: List[int] = []
        self._build()

    # -- helpers ------------------------------------------------------------
    def content(self, path, value) -> Optional[bytes]:
        return None if value is None else self.store.get(path, value[0])

    def view(self, path, value):
        return None if value is None else FileView(path, value[0], value[1], self.store)

    def _parse(self, parser, path, value) -> Optional[dict]:
        return {} if value is None else parser.parse(self.content(path, value))

    def _new(self, kind, path, key=None) -> Slot:
        s = Slot(len(self.slots), kind, path, key)
        self.slots.append(s)
        return s

    # -- construction ---------------------------------------------------------
    def _build(self):
        by_path: "OrderedDict[str, list]" = OrderedDict()
        for e in self.journal.session_entries(self.session):
            b = tuple(e["before"]) if e["before"] else None
            a = tuple(e["after"]) if e["after"] else None
            by_path.setdefault(e["path"], []).append((e["action"], b, a))
        self.actions = sorted({a for evs in by_path.values() for a, _b, _af in evs})

        plain = []
        for path, evs in by_path.items():
            parser = self.spec.parser(path, self.enabled) if self.enabled else None
            cur = self.tree.state.get(path)
            if parser is not None:
                try:
                    versions = [(a, self._parse(parser, path, b), self._parse(parser, path, af)) for a, b, af in evs]
                    pcur = self._parse(parser, path, cur)
                except (ParseError, KeyError):
                    parser = None
            if parser is None:
                plain.append((path, evs, cur))
                continue
            self.structured[path] = {"parser": parser, "versions": versions, "cur": pcur, "cur_raw": cur,
                                     "first_before": evs[0][1]}
            keys = set(pcur)
            for _a, b, af in versions:
                keys |= set(b) | set(af)
            for k in sorted(keys):
                self._entry(path, k)

        for path, evs, cur in plain:
            s = self._new("file", path)
            self.file_slot[path] = s
            s.actions = [a for a, _b, _af in evs]
            last_after = evs[-1][2]
            if cur != last_after:                      # another writer changed it after the agent: keep it
                s.trailing = s.fixed = True
                s.cur = s.add(cur, neutral=True)
                continue
            s.cur = s.add(cur, stage=len(evs))
            for j, (_a, b, _af) in enumerate(evs):
                s.add(b, stage=j)
            s.gaps = [j for j in range(len(evs) - 1) if evs[j][2] != evs[j + 1][1]]

        for path in list(self.file_slot):              # entries that describe a variable file
            for spath, key, parser in self.spec.governors(path, self.enabled):
                if spath in self.file_slot:            # planned as a whole file: no entries
                    continue
                derived = [d for v in self.file_slot[path].values
                           for d in parser.derive(spath, key, self.content(path, v))] if self.derived else []
                if (spath, key) not in self.entry_slot and key not in self._known_keys(spath) \
                        and all(d is None for d in derived):
                    continue                           # an entry that never existed and never should
                slot = self._entry(spath, key, create_untouched=True)
                if slot is None:
                    continue
                for d in derived:
                    slot.add(d, neutral=True)
        for s in self.slots:                           # a slot with one candidate is a constant
            if len(s.values) == 1:
                s.fixed = True

    def _known_keys(self, spath) -> set:
        info = self.structured.get(spath)
        if info is None:
            return set(self.const_parse(spath) or {})
        keys = set(info["cur"])
        for _a, b, af in info["versions"]:
            keys |= set(b) | set(af)
        return keys

    def _entry(self, spath, key, create_untouched=False) -> Optional[Slot]:
        if (spath, key) in self.entry_slot:
            return self.entry_slot[(spath, key)]
        info = self.structured.get(spath)
        if info is None:
            if not create_untouched:
                return None
            parser = self.spec.parser(spath, self.enabled)
            pc = self.const_parse(spath)
            if parser is None or pc is None:
                return None
            info = {"parser": parser, "versions": [], "cur": pc, "cur_raw": self.tree.state.get(spath),
                    "first_before": self.tree.state.get(spath)}
            self.structured[spath] = info
        s = self._new("entry", spath, key)
        self.entry_slot[(spath, key)] = s
        hist = [(a, b.get(key), af.get(key)) for a, b, af in info["versions"]]
        chg = [h for h in hist if h[1] != h[2]]
        curv = info["cur"].get(key)
        s.actions = [a for a, _b, _af in chg]
        if not chg:
            s.cur = s.add(curv, neutral=True)
            return s
        if curv != chg[-1][2]:
            s.trailing = True
            s.cur = s.add(curv, neutral=True)
        else:
            s.cur = s.add(curv, stage=len(chg))
        for j, (_a, b, _af) in enumerate(chg):
            s.add(b, stage=j)
        s.gaps = [j for j in range(len(chg) - 1) if chg[j][2] != chg[j + 1][1]]
        return s

    # -- context for invariants -------------------------------------------------
    @property
    def var_files(self):
        return {p for p, s in self.file_slot.items() if not s.fixed}

    @property
    def var_entries(self):
        return {k for k, s in self.entry_slot.items() if not s.fixed}

    def is_var(self, atom) -> bool:
        if atom[0] == "file":
            s = self.file_slot.get(atom[1])
            return s is not None and not s.fixed
        s = self.entry_slot.get((atom[1], atom[2]))
        if s is not None:
            return not s.fixed
        s = self.file_slot.get(atom[1])               # a structured file planned as a whole file
        return s is not None and not s.fixed

    def paths_in(self, folder: str) -> List[str]:
        pre = folder + "/"
        cur = [p for p in self.tree.state if p.startswith(pre) and "/" not in p[len(pre):]]
        return sorted(set(cur) | {p for p in self.file_slot if p.startswith(pre) and "/" not in p[len(pre):]})

    def const_parse(self, path) -> Optional[dict]:
        if path not in self._const_parse:
            parser = self.spec.parser(path)
            v = self.tree.state.get(path)
            try:
                self._const_parse[path] = None if parser is None else self._parse(parser, path, v)
            except (ParseError, KeyError):
                self._const_parse[path] = None
        return self._const_parse[path]

    def const_json(self, path):
        import json
        try:
            return json.loads(self.tree.read(path).decode())
        except Exception:
            return None

    def entry_keys(self, spath) -> List[str]:
        keys = {k for (p, k) in self.entry_slot if p == spath}
        pc = self.const_parse(spath)
        keys |= set(pc or {})
        s = self.file_slot.get(spath)
        if s is not None:
            parser = self.spec.parser(spath)
            for v in s.values:
                try:
                    keys |= set(self._parse(parser, spath, v))
                except (ParseError, KeyError):
                    pass
        return sorted(keys)

    def file_candidates(self, path) -> list:
        s = self.file_slot.get(path)
        if s is None:
            return [self.view(path, self.tree.state.get(path))]
        return [self.view(path, v) for v in s.values]

    def current_paths(self) -> List[str]:
        return sorted(self.tree.state)

    def read_current(self, path) -> bytes:
        return self.tree.read(path)

    def memo(self, key, build):
        """A per-model cache for invariants (e.g. a citation index built once)."""
        if key not in self._memo:
            self._memo[key] = build()
        return self._memo[key]

    def resolve(self, atom):
        """(slot or None, function from the slot's value to the atom's value | constant value)."""
        if atom[0] == "file":
            p = atom[1]
            s = self.file_slot.get(p)
            if s is not None:
                return s, (lambda v, p=p: self.view(p, v))
            return None, self.view(p, self.tree.state.get(p))
        spath, key = atom[1], atom[2]
        s = self.entry_slot.get((spath, key))
        if s is not None:
            return s, (lambda v: v)
        s = self.file_slot.get(spath)
        parser = self.spec.parser(spath)
        if s is not None and parser is not None:
            def f(v, spath=spath, key=key, parser=parser):
                try:
                    return self._parse(parser, spath, v).get(key)
                except (ParseError, KeyError):
                    return None
            return s, f
        pc = self.const_parse(spath)
        return None, (pc or {}).get(key)

    def instances(self):
        out = []
        for inv in self.spec.invariants:
            out += list(inv.instances(self))
        return out


# -- encoding and solving ---------------------------------------------------------

class Plan:
    def __init__(self):
        self.status = "none"            # optimal | sat | unsat | too-large | timeout | greedy | greedy-stuck
        self.choice: Dict[int, int] = {}
        self.inverted: List[int] = []
        self.core: List[str] = []
        self.core_minimal = False
        self.stats: Dict[str, float] = {}


class _Alarm:
    """Interrupts a PySAT call after `seconds` (the call must be made with expect_interrupt=True)."""

    def __init__(self, target, seconds):
        self.fired = False

        def fire():
            self.fired = True
            target.interrupt()
        self.timer = threading.Timer(seconds, fire)

    def __enter__(self):
        self.timer.start()
        return self

    def __exit__(self, *exc):
        self.timer.cancel()
        return False


def tiers(model: Model, mode: str, y, x, protect_untouched: bool = True):
    """The soft clauses, tier by tier (see the module docstring). With protect_untouched=False (an
    ablation), slots the session did not change are put with T4 instead of T2."""
    t1, t2, t3, t4 = [], [], [], []
    for s in model.slots:
        if s.fixed:
            continue
        if s.trailing:
            t1.append([y[(s.sid, s.cur)]])
        for g in s.gaps:
            t1.append([y[(s.sid, i)] for i in range(len(s.values))
                       if s.neutral[i] or (s.trailing and i == s.cur)
                       or (s.smax[i] is not None and s.smax[i] > g)])
        (t2 if protect_untouched and not s.actions else t4).append([y[(s.sid, s.cur)]])
    if mode == "minimal":
        t3 = [[-x[a]] for a in model.actions]
    return [t1, t2, t3, t4]


def lex_weights(sizes: List[int]) -> List[int]:
    """Weights that make the tiers strictly lexicographic: each weight exceeds the largest possible
    total of all lower tiers (w_k = sum_{j>k} |T_j| w_j + 1)."""
    w = [0] * len(sizes)
    below = 0
    for k in range(len(sizes) - 1, -1, -1):
        w[k] = below + 1
        below += sizes[k] * w[k]
    return w


def solve(model: Model, mode: str = "whole", soft: bool = True, greedy: bool = False, weights: str = "lex",
          phase_seed: Optional[int] = None, time_limit: float = TIME_LIMIT, stratified: bool = False) -> Plan:
    """Compile the model to weighted partial MaxSAT and solve it with RC2 (RC2Stratified with
    stratified=True; PySAT 1.9.dev27's RC2Stratified raised on some instances here, so plain RC2 is
    the default). With soft=False, take one model of the hard clauses only (with phase_seed, under random initial
    phases); with greedy=True, use no solver at all; with weights="flat", give every soft clause
    weight 1 instead of lexicographic weights; with weights="lex-unprotected", put tier T2 into T4."""
    plan = Plan()
    t0 = time.perf_counter()
    nv = [0]

    def new():
        nv[0] += 1
        return nv[0]
    y = {}
    for s in model.slots:
        for i in range(len(s.values)):
            y[(s.sid, i)] = new()
    x = {a: new() for a in model.actions}
    hard, groups = [], []                  # groups: (instance name, [clauses]) for core extraction

    for s in model.slots:
        lits = [y[(s.sid, i)] for i in range(len(s.values))]
        hard.append(lits)
        hard += [[-p, -q] for p, q in itertools.combinations(lits, 2)]
        if s.fixed:
            hard.append([y[(s.sid, s.cur)]])
        for pos, a in enumerate(s.actions):
            inv = [y[(s.sid, i)] for i in range(len(s.values)) if s.compatible(i, pos, True)]
            keep = [y[(s.sid, i)] for i in range(len(s.values)) if s.compatible(i, pos, False)]
            hard.append([-x[a]] + inv)
            hard.append([x[a]] + keep)
    if mode == "whole":
        hard += [[x[a]] for a in model.actions]

    insts = model.instances()
    n_inst = 0
    for inst in insts:
        resolved = [model.resolve(at) for at in inst.atoms]
        var = []
        for s, _f in resolved:
            if s is not None and s.sid not in [v.sid for v in var]:
                var.append(s)
        if not var:
            continue
        sizes = [len(s.values) for s in var]
        total = 1
        for z in sizes:
            total *= z
        if total > MAX_COMBINATIONS:
            plan.status = "too-large"
            plan.core = [inst.name]
            plan.stats.update(too_large_combinations=total)
            return plan
        clauses = []
        pos = {s.sid: j for j, s in enumerate(var)}
        for combo in itertools.product(*[range(z) for z in sizes]):
            vals = []
            for s, f in resolved:
                vals.append(f(s.values[combo[pos[s.sid]]]) if s is not None else f)
            if not inst.pred(vals):
                clauses.append([-y[(s.sid, combo[j])] for j, s in enumerate(var)])
        if clauses:
            groups.append((inst.name, clauses))
        n_inst += 1

    if weights not in ("lex", "flat", "lex-unprotected"):
        raise ValueError("weights must be lex, flat or lex-unprotected")
    soft_tiers = tiers(model, mode, y, x, protect_untouched=weights != "lex-unprotected")
    sizes = [len(t) for t in soft_tiers]
    w = [1] * len(sizes) if weights == "flat" else lex_weights(sizes)

    all_hard = hard + [c for _n, cs in groups for c in cs]
    plan.stats.update(slots=len(model.slots), var_slots=sum(not s.fixed for s in model.slots),
                      actions=len(model.actions), vars=nv[0], hard=len(all_hard), soft=sum(sizes),
                      instances=n_inst, encode_ms=round(1000 * (time.perf_counter() - t0), 3),
                      lex_w1=w[0])          # the largest soft weight (tier T1; 1 with flat weights)
    t1 = time.perf_counter()
    model_lits = None
    cost = None
    if greedy:
        status, choice = _greedy(model, mode, groups, y)
        plan.stats["solve_ms"] = round(1000 * (time.perf_counter() - t1), 3)
        plan.status = status
        if status == "greedy":
            plan.choice = choice
            plan.inverted = list(model.actions) if mode == "whole" else []
            plan.stats.update(cost=-1, others_edits_lost=-1, others_edits=sizes[0], inverted=len(plan.inverted))
        return plan
    if soft:
        # Decide satisfiability of the hard clauses first: RC2Stratified in PySAT 1.9.dev27 raises on
        # an unsatisfiable hard part instead of returning None, and the check is cheap at these sizes.
        with Solver(name="g4", bootstrap_with=all_hard) as sat:
            with _Alarm(sat, time_limit) as alarm:
                feasible = sat.solve_limited(expect_interrupt=True)
        if feasible is None or alarm.fired:
            plan.status = "timeout"
            plan.stats["solve_ms"] = round(1000 * (time.perf_counter() - t1), 3)
            return plan
    if soft and not feasible:
        plan.status = "unsat"
    elif soft:
        wcnf = WCNF()
        for c in all_hard:
            wcnf.append(c)
        for tier, wt in zip(soft_tiers, w):
            for c in tier:
                wcnf.append(c, weight=wt)
        solver_cls = RC2Stratified if stratified else RC2
        with solver_cls(wcnf) as rc2:
            with _Alarm(rc2, time_limit) as alarm:
                model_lits = rc2.compute(expect_interrupt=True)
            if alarm.fired and model_lits is None:
                plan.status = "timeout"
            else:
                cost = rc2.cost if model_lits is not None else None
                plan.status = "optimal" if model_lits is not None else "unsat"
    else:
        with Solver(name="g4", bootstrap_with=all_hard) as sat:
            if phase_seed is not None:
                rng = random.Random(phase_seed)
                sat.set_phases([v if rng.random() < 0.5 else -v for v in range(1, nv[0] + 1)])
            with _Alarm(sat, time_limit) as alarm:
                res = sat.solve_limited(expect_interrupt=True)
            if res is True:
                model_lits = sat.get_model()
                plan.status = "sat"
            elif res is None or alarm.fired:
                plan.status = "timeout"
            else:
                plan.status = "unsat"
    plan.stats["solve_ms"] = round(1000 * (time.perf_counter() - t1), 3)

    if plan.status == "timeout":
        return plan
    if model_lits is None:
        t2 = time.perf_counter()
        plan.core, plan.core_minimal = unsat_core(hard, groups, nv[0], time_limit)
        plan.stats.update(core_ms=round(1000 * (time.perf_counter() - t2), 3), core_size=len(plan.core),
                          core_minimal=int(plan.core_minimal))
        return plan
    true = {l for l in model_lits if l > 0}
    for s in model.slots:
        plan.choice[s.sid] = next(i for i in range(len(s.values)) if y[(s.sid, i)] in true)
    plan.inverted = [a for a in model.actions if x[a] in true]

    def lost(tier):
        return sum(1 for c in tier if not any(l in true or (l < 0 and -l not in true) for l in c))
    plan.stats.update(cost=cost if cost is not None else -1, others_edits_lost=lost(soft_tiers[0]),
                      others_edits=sizes[0], untouched_changed=lost(soft_tiers[1]), untouched=sizes[1],
                      inverted=len(plan.inverted))
    return plan


def _greedy(model: Model, mode: str, groups, y):
    """The same model without a solver (whole-session mode only): each slot takes its current value
    if the forced inversions allow it, otherwise the latest value they allow; then violated invariant
    clauses are repaired by single-slot moves, each time the move that removes the most violations,
    until none is left or no move helps. Returns ("greedy", choice) or ("greedy-stuck", None)."""
    if mode != "whole":
        raise ValueError("the greedy planner is defined for whole-session mode only")
    allowed = {}
    for s in model.slots:
        if s.fixed:
            allowed[s.sid] = [s.cur]
            continue
        ok = [i for i in range(len(s.values)) if all(s.compatible(i, pos, True) for pos in range(len(s.actions)))]
        ok.sort(key=lambda i: (i != s.cur, not s.neutral[i], -(s.smax[i] if s.smax[i] is not None else -1)))
        allowed[s.sid] = ok
    if any(not v for v in allowed.values()):
        return "greedy-stuck", None
    choice = {sid: v[0] for sid, v in allowed.items()}
    inv = {lit: key for key, lit in y.items()}
    clauses = [[inv[-l] for l in c] for _n, cs in groups for c in cs]   # each forbids one tuple
    by_slot = {}
    for ci, c in enumerate(clauses):
        for sid, _i in c:
            by_slot.setdefault(sid, []).append(ci)

    def violated(ci):
        return all(choice[sid] == i for sid, i in clauses[ci])
    bad = {ci for ci in range(len(clauses)) if violated(ci)}
    for _ in range(10 * len(model.slots) + 10):
        if not bad:
            return "greedy", choice
        best = None
        for sid in {sid for ci in bad for sid, _i in clauses[ci]}:
            old = choice[sid]
            before = sum(1 for ci in by_slot[sid] if ci in bad)
            for alt in allowed[sid]:
                if alt == old:
                    continue
                choice[sid] = alt
                gain = before - sum(1 for ci in by_slot[sid] if violated(ci))
                choice[sid] = old
                if gain > 0 and (best is None or gain > best[0]):
                    best = (gain, sid, alt)
        if best is None:
            return "greedy-stuck", None
        _g, sid, alt = best
        choice[sid] = alt
        for ci in by_slot[sid]:
            (bad.add if violated(ci) else bad.discard)(ci)
    return "greedy-stuck", None


def unsat_core(hard, groups, nvars, time_limit: float = TIME_LIMIT) -> Tuple[List[str], bool]:
    """Names of invariant instances in an unsatisfiable core, with the structural clauses as background,
    minimized by deletion (each instance is dropped in turn and kept out if the rest stays
    unsatisfiable) so that the result is a minimal unsatisfiable subset of instances when minimization
    finishes within the time limit. Returns (names, minimal)."""
    deadline = time.perf_counter() + time_limit
    with Solver(name="g4", bootstrap_with=hard) as sat:
        sel = {}
        for name, clauses in groups:
            nvars += 1
            sel[nvars] = name
            for c in clauses:
                sat.add_clause(c + [-nvars])

        def unsat(assumptions):
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                return None
            sat.clear_interrupt()
            with _Alarm(sat, remaining):
                res = sat.solve_limited(assumptions=assumptions, expect_interrupt=True)
            return None if res is None else not res
        r = unsat(list(sel))
        if r is not True:
            return [], False
        core = [l for l in (sat.get_core() or []) if l in sel]
        minimal = True
        i = 0
        while i < len(core):
            trial = core[:i] + core[i + 1:]
            r = unsat(trial)
            if r is None:
                minimal = False
                break
            if r:
                # Keep the current order, so that every position before i still holds an instance
                # already shown to be necessary; the solver's core order would move untested ones there.
                cs = set(sat.get_core() or [])
                core = [l for l in trial if l in cs] or trial
            else:
                i += 1
        return sorted({sel[l] for l in core}), minimal


# -- plans as change sets, validation and commit -------------------------------------

def changes(model: Model, plan: Plan) -> List[dict]:
    """The change set that makes the tree as the plan chose."""
    out = []
    inverted = set(plan.inverted)
    for s in model.slots:
        if s.kind != "file" or plan.choice[s.sid] == s.cur:
            continue
        v = s.values[plan.choice[s.sid]]
        if v is None:
            if s.path in model.tree.state:
                out.append({"path": s.path, "data": None, "mode": None})
        else:
            out.append({"path": s.path, "data": model.content(s.path, v), "mode": v[1]})
    for spath, info in model.structured.items():
        entries = dict(info["cur"])
        moved = False
        for (p, k), s in model.entry_slot.items():
            if p != spath:
                continue
            v = s.values[plan.choice[s.sid]]
            if entries.get(k) != v:
                moved = True
            if v is None:
                entries.pop(k, None)
            else:
                entries[k] = v
        cur_raw = info["cur_raw"]
        # A structured file the session created (absent before its first action on it) is removed when
        # the plan inverts that action and leaves the file no entries. Its entry slots alone cannot say
        # so: a file created with no entries (e.g. an agent's manifest_set on a folder without a
        # manifest) has no slot, and the file would survive a whole-session undo (A1, first run).
        if (info["first_before"] is None and cur_raw is not None and not entries
                and info["versions"] and info["versions"][0][0] in inverted):
            out.append({"path": spath, "data": None, "mode": None})
            continue
        if not moved:
            continue
        if not entries and cur_raw is None and info["first_before"] is None:
            continue
        mode = (cur_raw or info["first_before"] or (None, 0o644))[1]
        out.append({"path": spath, "data": info["parser"].serialize(entries), "mode": mode})
    return out


def shadow_violations(tree: Tree, change_set: List[dict], work: Path, check=ws.violations) -> List[str]:
    """Apply a change set to a shadow copy of the tree (hard links; a written path is unlinked first so
    the original is never touched) and return the invariants it breaks."""
    shadow = Path(tempfile.mkdtemp(prefix="shadow-", dir=str(work)))
    try:
        for rel in tree.state:
            dst = shadow / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.link(str(tree.root / rel), str(dst))
        for c in change_set:
            dst = shadow / c["path"]
            if dst.exists():
                dst.unlink()
            if c["data"] is not None:
                ws.write(dst, c["data"], c["mode"])
        return check(shadow)
    finally:
        shutil.rmtree(shadow, ignore_errors=True)


def _copy_tree(tree: Tree, work: Path) -> Tuple[Tree, Path]:
    """A real copy of the tree (not hard links: Tree.apply writes files in place)."""
    root = Path(tempfile.mkdtemp(prefix="fallback-", dir=str(work)))
    for rel in tree.state:
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(tree.root / rel), str(dst))
    return Tree(root), root


def recover(tree: Tree, journal: RichJournal, session: str, work: Path, mode: str = "whole",
            soft: bool = True, entry_merge: bool = True, parsers: Optional[set] = None,
            fallback=None, spec: Optional[Spec] = None, greedy: bool = False, derived: bool = True,
            weights: str = "lex", phase_seed: Optional[int] = None, time_limit: float = TIME_LIMIT,
            stratified: bool = False) -> dict:
    """Plan, validate on a shadow copy, and commit. `fallback(tree)` runs the fallback recovery on the
    tree it is given and may be called twice (once on a copy, once for real); each call must start
    from the same journal state. The fallback runs when the plan is unsatisfiable, too large, timed
    out or failed with an error, and when the shadow copy is less consistent than the fallback's result
    would be (that comparison runs the fallback on a separate copy, so the tree itself is only ever
    written once). Without a fallback, a plan is committed even if the shadow copy shows violations
    (st["committed_broken"] = 1). Returns statistics."""
    spec = spec or wsafety_spec()
    parsers = parsers if parsers is not None else {p.name for p in spec.parsers}
    check = spec.checker or ws.violations
    t0 = time.perf_counter()
    st = dict(status="none", core="", fallback=0, written=0, bytes=0, validate_ms=0.0, shadow_violations=0,
              shadow_rejected=0, committed_broken=0, plan_error="")

    n_actions = len({e["action"] for e in journal.entries if e["session"] == session and not e["undone"]})

    def run_fallback():
        if fallback is not None:
            fb = fallback(tree)
            # the fallback undoes the session as far as its conflicts allow; count the actions it undid
            # in full when it says so, else every action
            st.update(fallback=1, written=fb.get("written", 0), bytes=fb.get("bytes", 0),
                      committed_by="fallback", committed_inverted=fb.get("inverted", n_actions))
        else:
            st.update(committed_by="none", committed_inverted=0)

    try:
        model = Model(tree, journal, session, spec, entry_merge=entry_merge, parsers=parsers, derived=derived)
        t_model = time.perf_counter() - t0
        plan = solve(model, mode=mode, soft=soft, greedy=greedy, weights=weights, phase_seed=phase_seed,
                     time_limit=time_limit, stratified=stratified)
        st.update(plan.stats, model_ms=round(1000 * t_model, 3), status=plan.status, core=";".join(plan.core))
        cs, bad = None, None
        if plan.status in ("optimal", "sat", "greedy"):
            cs = changes(model, plan)
            t2 = time.perf_counter()
            bad = shadow_violations(tree, cs, work, check)
            st["validate_ms"] = round(1000 * (time.perf_counter() - t2), 3)
            st["shadow_violations"] = len(bad)
            if bad:                                   # violations the tree already had before recovery
                st["shadow_preexisting"] = len(set(bad) & set(check(tree.root)))
    except Exception as exc:                          # any failure before commit: fall back
        st.update(status="error", plan_error="%s: %s" % (type(exc).__name__, str(exc)[:200]),
                  plan_error_trace=traceback.format_exc(limit=6)[-1200:])
        cs = bad = None

    if cs is not None:
        if bad and fallback is not None:
            # The plan leaves something broken that the model could not see. Run the fallback on a
            # copy and commit the plan only if the fallback would leave at least as much broken.
            st["shadow_rejected"] = 1
            copy, root = _copy_tree(tree, work)
            try:
                fallback(copy)
                fb_bad = len(check(root))
            finally:
                shutil.rmtree(root, ignore_errors=True)
            st["fallback_violations"] = fb_bad
            if fb_bad < len(bad):
                run_fallback()
                st["total_ms"] = round(1000 * (time.perf_counter() - t0), 3)
                return st
        tree.apply(cs)
        st.update(written=len(cs), bytes=sum(len(c["data"]) for c in cs if c["data"] is not None),
                  committed_broken=int(bool(bad)), committed_by="plan",
                  committed_inverted=st.get("inverted", len(plan.inverted)),
                  inverted_actions=list(plan.inverted))      # the flags (trial.py replays them; not a CSV column)
        st["total_ms"] = round(1000 * (time.perf_counter() - t0), 3)
        return st
    run_fallback()
    st["total_ms"] = round(1000 * (time.perf_counter() - t0), 3)
    return st
