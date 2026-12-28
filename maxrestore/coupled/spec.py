"""MaxRestore's specification of the second workspace: four entry-level parsers and eight invariant
families, plugged into the planner unchanged (maxrestore.planner sees only atoms and predicates).

Unlike the wsafety specification, these families relate VARIABLE ENTRY SLOTS to each other once the
file slots are fixed:

  family          atoms of one instance                                         coupling
  order-item      an order entry + the catalog entries it can name               foreign key (2+ entry slots)
  order-account   an order entry + the account entries it can name               foreign key (2+ entry slots)
  stock           a catalog entry + every order entry that can name the item     sum over entries
  credit          an account entry + every order entry that can name it          sum over entries
  sku-unique      two catalog entries whose candidate SKUs can collide           uniqueness of a field
  order-unique    the entries of one order id in every region file               uniqueness across files
  listing         a feed entry + its catalog entry                               derived entry
  readable        a structured file planned as a whole file                      one file slot

Each family is written to check exactly what the checker (workspace.violations) checks; instance
names equal the checker's message identifiers. Known exceptions: none. The one shared piece of code is
the file format (workspace.load_entries: which bytes are a well-formed file of each kind); every
invariant is written twice, once here over atoms and once in the checker over a tree.

Completeness (review C1.4): each family returns, for every assignment of the candidate space, every
instance that assignment could violate. An instance is skipped only when all its atoms are constants
(a plan cannot change it). The indexes below are built from every candidate value of every entry.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

from ..spec import Instance, Invariant, ParseError, Parser, Spec, canon
from . import workspace as cw


@lru_cache(maxsize=1 << 16)
def _v(s: Optional[str]):
    """An entry value (a canonical JSON string) as a dict. Cached: do not mutate the result."""
    return None if s is None else json.loads(s)


class EntryParser(Parser):
    """One kind of structured file of the workspace, entry by entry."""

    def __init__(self, name: str, kind: str, paths):
        self.name, self.kind, self.paths = name, kind, tuple(paths)

    def matches(self, path):
        return path in self.paths

    def parse(self, data):
        e = cw.load_entries(self.kind, data)
        if e is None:
            raise ParseError(self.name)
        return {k: canon(v) for k, v in e.items()}

    def serialize(self, entries):
        return cw.dump(self.kind, {k: json.loads(v) for k, v in entries.items()})


def parsers() -> List[EntryParser]:
    return [EntryParser("catalog", "items", [cw.CATALOG]), EntryParser("limits", "accounts", [cw.LIMITS]),
            EntryParser("listing", "listing", [cw.LISTING]), EntryParser("orders", "orders", cw.ORDERS)]


# -- candidate values, independent of how a file is planned --------------------------------------------

def values(ctx, spath: str, key: str) -> list:
    """Every candidate value of the entry (spath, key): its slot's values if it is an entry slot, each
    parse of a whole-file slot's candidates, or its constant value. (A Model has no public accessor for
    an entry's candidates; the all-variable context of spec_violations provides entry_values.)"""
    f = getattr(ctx, "entry_values", None)
    if f is not None:
        return f(spath, key)
    s = ctx.entry_slot.get((spath, key))
    if s is not None:
        return list(s.values)
    fs = ctx.file_slot.get(spath)
    if fs is not None:
        parser = ctx.spec.parser(spath)
        out = []
        for v in fs.values:
            try:
                x = ctx._parse(parser, spath, v).get(key)
            except (ParseError, KeyError):
                x = None
            if x not in out:
                out.append(x)
        return out
    return [(ctx.const_parse(spath) or {}).get(key)]


def _var(ctx, spath, key) -> bool:
    return ctx.is_var(("entry", spath, key))


def _orders_index(ctx) -> Dict[str, Dict[str, list]]:
    """item -> [(region file, order)], account -> [...], over every candidate value of every order."""
    def build():
        idx = {"item": {}, "account": {}}
        for rp in cw.ORDERS:
            for oid in ctx.entry_keys(rp):
                for v in values(ctx, rp, oid):
                    o = _v(v)
                    if o is not None:
                        for f in ("item", "account"):
                            idx[f].setdefault(o[f], set()).add((rp, oid))
        return {f: {k: sorted(s) for k, s in d.items()} for f, d in idx.items()}
    return ctx.memo(("cw-orders-index",), build)


def _var_orders(ctx) -> List[tuple]:
    return [(rp, oid) for rp in cw.ORDERS for oid in ctx.entry_keys(rp) if _var(ctx, rp, oid)]


# -- invariant families ----------------------------------------------------------------------------------

class OrderRef(Invariant):
    """An open order names an entry of `target` (catalog or limits) that exists and is `ok`."""

    def __init__(self, kind: str, field: str, target: str, ok):
        self.kind, self.field, self.target, self.ok = kind, field, target, ok

    def instances(self, ctx):
        idx = _orders_index(ctx)[self.field]
        todo = set(_var_orders(ctx))
        for tid in ctx.entry_keys(self.target):
            if _var(ctx, self.target, tid):
                todo |= set(idx.get(tid, ()))
        for rp, oid in sorted(todo):
            targets = sorted({_v(v)[self.field] for v in values(ctx, rp, oid) if v is not None})
            atoms = [("entry", rp, oid)] + [("entry", self.target, t) for t in targets]
            pos = {t: i + 1 for i, t in enumerate(targets)}

            def pred(v, pos=pos, field=self.field, ok=self.ok):
                o = _v(v[0])
                if o is None:
                    return True
                t = _v(v[pos[o[field]]])
                return t is not None and ok(t)
            yield Instance("%s:%s:%s" % (self.kind, rp, oid), atoms, pred)


class Capacity(Invariant):
    """The open orders naming an entry of `target` total no more than its capacity: stock (sum of qty)
    for an item, credit limit (sum of qty x unit) for an account."""

    def __init__(self, kind: str, field: str, target: str, cap: str, amount):
        self.kind, self.field, self.target, self.cap, self.amount = kind, field, target, cap, amount

    def instances(self, ctx):
        idx = _orders_index(ctx)[self.field]
        todo = {t for t in ctx.entry_keys(self.target) if _var(ctx, self.target, t)}
        for rp, oid in _var_orders(ctx):
            todo |= {_v(v)[self.field] for v in values(ctx, rp, oid) if v is not None}
        for tid in sorted(todo):
            orders = idx.get(tid, [])
            atoms = [("entry", self.target, tid)] + [("entry", rp, oid) for rp, oid in orders]

            def pred(v, tid=tid, field=self.field, cap=self.cap, amount=self.amount):
                t = _v(v[0])
                if t is None:
                    return True
                total = 0
                for x in v[1:]:
                    o = _v(x)
                    if o is not None and o[field] == tid:
                        total += amount(o)
                return total <= t[cap]
            yield Instance("%s:%s" % (self.kind, tid), atoms, pred)


class SkuUnique(Invariant):
    """No two catalog items share a SKU (one instance per pair that some candidates make collide)."""
    kind = "sku-unique"

    def instances(self, ctx):
        def build():
            idx = {}
            for iid in ctx.entry_keys(cw.CATALOG):
                for v in values(ctx, cw.CATALOG, iid):
                    if v is not None:
                        idx.setdefault(_v(v)["sku"], set()).add(iid)
            return idx
        idx = ctx.memo(("cw-sku-index",), build)
        pairs = set()
        for a in ctx.entry_keys(cw.CATALOG):
            if not _var(ctx, cw.CATALOG, a):
                continue
            for v in values(ctx, cw.CATALOG, a):
                if v is not None:
                    pairs |= {tuple(sorted((a, b))) for b in idx.get(_v(v)["sku"], ()) if b != a}
        for a, b in sorted(pairs):
            def pred(v):
                x, y = _v(v[0]), _v(v[1])
                return x is None or y is None or x["sku"] != y["sku"]
            yield Instance("sku-unique:%s|%s" % (a, b), [("entry", cw.CATALOG, a), ("entry", cw.CATALOG, b)], pred)


class OrderUnique(Invariant):
    """An order id is open in at most one region file."""
    kind = "order-unique"

    def instances(self, ctx):
        where: Dict[str, List[str]] = {}
        for rp in cw.ORDERS:
            for oid in ctx.entry_keys(rp):
                if any(v is not None for v in values(ctx, rp, oid)):
                    where.setdefault(oid, []).append(rp)
        for oid in sorted(where):
            rps = where[oid]
            if len(rps) > 1 and any(_var(ctx, rp, oid) for rp in rps):
                yield Instance("order-unique:" + oid, [("entry", rp, oid) for rp in rps],
                               lambda v: sum(x is not None for x in v) <= 1)


class Listed(Invariant):
    """The feed entry of an item is the one derived from its catalog entry (absent if not active)."""
    kind = "listing"

    def instances(self, ctx):
        keys = set(ctx.entry_keys(cw.CATALOG)) | set(ctx.entry_keys(cw.LISTING))
        for iid in sorted(keys):
            if not (_var(ctx, cw.CATALOG, iid) or _var(ctx, cw.LISTING, iid)):
                continue

            def pred(v):
                want = cw.listing_entry(_v(v[1]))
                return _v(v[0]) == want
            yield Instance("listing:" + iid, [("entry", cw.LISTING, iid), ("entry", cw.CATALOG, iid)], pred)


class Readable(Invariant):
    """A structured file planned as a whole file (its versions could not all be parsed, or entry merge
    is off) must end up present and well formed. A file planned entry by entry is serialized by its
    parser, so it is well formed by construction."""
    kind = "readable"

    def instances(self, ctx):
        for p in cw.STRUCTURED:
            if p in ctx.var_files:
                kind = cw.kind_of(p)
                yield Instance("readable:" + p, [("file", p)],
                               lambda v, kind=kind: v[0] is not None and cw.load_entries(kind, v[0].data) is not None)


def invariants() -> List[Invariant]:
    return [OrderRef("order-item", "item", cw.CATALOG, lambda t: t["status"] == "active"),
            OrderRef("order-account", "account", cw.LIMITS, lambda t: t["status"] == "open"),
            Capacity("stock", "item", cw.CATALOG, "stock", lambda o: o["qty"]),
            Capacity("credit", "account", cw.LIMITS, "limit", lambda o: o["qty"] * o["unit"]),
            SkuUnique(), OrderUnique(), Listed(), Readable()]


def coupled_spec() -> Spec:
    return Spec(parsers(), invariants(), checker=cw.violations)


# -- checking the specification against the checker -----------------------------------------------------

class _View:
    __slots__ = ("data", "sha")

    def __init__(self, data: bytes):
        from wsafety import workspace as ws
        self.data, self.sha = data, ws.sha(data)


class AllVariable:
    """A context in which every entry and every unparsable structured file of a tree is a variable with
    one candidate (its current value), so every family yields every instance of the tree."""

    def __init__(self, spec: Spec, root: Path):
        self.root = Path(root)
        self.parsed: Dict[str, Optional[dict]] = {}
        self.raw: Dict[str, Optional[bytes]] = {}
        for p in cw.STRUCTURED:
            try:
                data = (self.root / p).read_bytes()
            except OSError:
                data = None
            self.raw[p] = data
            try:
                self.parsed[p] = None if data is None else spec.parser(p).parse(data)
            except ParseError:
                self.parsed[p] = None
        self.var_files = {p for p in cw.STRUCTURED if self.parsed[p] is None}
        self.var_entries = {(p, k) for p, e in self.parsed.items() for k in (e or {})}
        self._memo = {}

    def is_var(self, atom) -> bool:
        return True

    def entry_keys(self, spath):
        return sorted(self.parsed.get(spath) or {})

    def entry_values(self, spath, key):
        return [(self.parsed.get(spath) or {}).get(key)]

    def memo(self, key, build):
        if key not in self._memo:
            self._memo[key] = build()
        return self._memo[key]

    def value(self, atom):
        if atom[0] == "file":
            data = self.raw.get(atom[1])
            return None if data is None else _View(data)
        return (self.parsed.get(atom[1]) or {}).get(atom[2])


def spec_violations(root: Path, spec: Optional[Spec] = None) -> List[str]:
    """Names of the specification's instances that the tree at `root` violates (to compare with the
    identifiers of workspace.violations)."""
    spec = spec or coupled_spec()
    ctx = AllVariable(spec, root)
    out = []
    for inv in spec.invariants:
        for inst in inv.instances(ctx):
            if not inst.pred([ctx.value(a) for a in inst.atoms]):
                out.append(inst.name)
    return sorted(out)


def checker_ids(messages: List[str]) -> List[str]:
    return sorted(m.split(" ", 1)[0] for m in messages)


# -- how strongly a model's instances couple slots ------------------------------------------------------

def whole_open(slot) -> List[int]:
    """The candidates of a slot that whole-session mode admits (compatible with inverting every one of
    its actions; the planner's greedy uses the same set)."""
    if slot.fixed:
        return [slot.cur]
    return [i for i in range(len(slot.values)) if all(slot.compatible(i, p, True) for p in range(len(slot.actions)))]


def coupling(model) -> dict:
    """For one planner Model: how many instances there are, and how many mention at least two variable
    ENTRY slots (non-fixed), and at least two entry slots with two or more candidates whole-session mode
    admits (the property under which whole-session planning does not decompose per slot)."""
    n = var2 = open2 = 0
    max_var = max_open = 0
    kinds_open2: Dict[str, int] = {}
    for inst in model.instances():
        slots = {}
        for at in inst.atoms:
            s, _f = model.resolve(at)
            if s is not None and not s.fixed:
                slots[s.sid] = s
        if not slots:
            continue
        n += 1
        ent = [s for s in slots.values() if s.kind == "entry"]
        opn = [s for s in ent if len(whole_open(s)) >= 2]
        max_var, max_open = max(max_var, len(ent)), max(max_open, len(opn))
        var2 += len(ent) >= 2
        if len(opn) >= 2:
            open2 += 1
            k = inst.name.split(":", 1)[0]
            kinds_open2[k] = kinds_open2.get(k, 0) + 1
    return {"instances": n, "var2": var2, "open2": open2, "max_var_entries": max_var,
            "max_open_entries": max_open, "open2_by_kind": kinds_open2}
