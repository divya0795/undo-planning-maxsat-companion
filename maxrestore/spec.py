"""The workspace specification MaxRestore plans against: entry-level parsers and typed invariants.

A specification has two parts, both declarative and independent of the solver.

Parsers turn a shared structured file into a set of keyed entries and back. Each parser can say which
file an entry describes (its target) and can recompute the entry from that file's content (a derived
value, e.g. a manifest checksum).

Invariants are typed predicates over *atoms*: ('file', path) is the final state of a file (None if it is
absent), and ('entry', path, key) is the final value of one entry of a structured file (None if
absent). An invariant yields instances, each a small list of atoms and a Python predicate over their
values. The compiler (planner.py) only ever sees atoms, predicates and three hooks (a parser's
governing() and derive(), an invariant's instances()), so a new workspace needs a new specification
and no change to the planner. tests/test_maxrestore.py exercises a second, differently shaped toy
specification (a static site with a sitemap) through the same planner (tested on that one toy
specification only).

This module holds the generic machinery and the specification of the wsafety test tree. Its invariants
check what wsafety.workspace.violations checks, with one stated exception: the seal is read from the
current tree, because no session in the test set writes it (Sealed, below).
"""
from __future__ import annotations

import fnmatch
import json
import os
import posixpath
import sqlite3
import tempfile
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from wsafety import workspace as ws

Atom = Tuple  # ('file', path) or ('entry', path, key)


class ParseError(Exception):
    pass


def canon(value) -> str:
    """A canonical, hashable string for an entry value."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


# -- parsers -------------------------------------------------------------------

class Parser:
    """Entry-level view of a family of structured files."""
    name = "parser"

    def matches(self, path: str) -> bool:
        raise NotImplementedError

    def parse(self, data: bytes) -> Dict[str, str]:
        raise NotImplementedError

    def serialize(self, entries: Dict[str, str]) -> bytes:
        raise NotImplementedError

    def target(self, path: str, key: str) -> Optional[str]:
        """The file an entry describes, if any."""
        return None

    def governs(self, path: str, target: str) -> Optional[str]:
        """The key of the entry in `path` that describes file `target`, if any."""
        return None

    def governing(self, target: str) -> List[Tuple[str, str]]:
        """Every (structured file, key) whose entry describes file `target`."""
        return []

    def derive(self, path: str, key: str, content: Optional[bytes]) -> List[Optional[str]]:
        """Values recomputed from the target's content (None = the entry should be absent)."""
        return []


class IndexParser(Parser):
    """docs/index.json: {"documents": {path: title}}. An entry names a document that must exist."""
    name = "index"
    PATH = "docs/index.json"

    def matches(self, path):
        return path == self.PATH

    def parse(self, data):
        try:
            docs = json.loads(data.decode("utf-8"))["documents"]
        except (ValueError, KeyError, TypeError, UnicodeDecodeError):
            raise ParseError("index")
        if not isinstance(docs, dict):
            raise ParseError("index")
        return {k: canon(v) for k, v in docs.items()}

    def serialize(self, entries):
        return ws.dump_json({"documents": {k: json.loads(v) for k, v in entries.items()}}).encode()

    def target(self, path, key):
        return key

    def governs(self, path, target):
        return target if target.startswith("docs/") and path == self.PATH else None

    def governing(self, target):
        k = self.governs(self.PATH, target)
        return [(self.PATH, k)] if k else []

    def derive(self, path, key, content):
        return [None] if content is None else []


class ManifestParser(Parser):
    """records/<sector>/<month>/MANIFEST.json: {"files": {name: {sha256, rows}}}."""
    name = "manifest"

    def matches(self, path):
        return fnmatch.fnmatchcase(path, "records/*/*/MANIFEST.json")

    def parse(self, data):
        try:
            files = json.loads(data.decode("utf-8"))["files"]
        except (ValueError, KeyError, TypeError, UnicodeDecodeError):
            raise ParseError("manifest")
        if not isinstance(files, dict):
            raise ParseError("manifest")
        return {k: canon(v) for k, v in files.items()}

    def serialize(self, entries):
        return ws.dump_json({"files": {k: json.loads(v) for k, v in entries.items()}}).encode()

    def target(self, path, key):
        return posixpath.dirname(path) + "/" + key

    def governs(self, path, target):
        if is_record_data(target) and posixpath.dirname(target) == posixpath.dirname(path):
            return posixpath.basename(target)
        return None

    def governing(self, target):
        if is_record_data(target):
            return [(posixpath.dirname(target) + "/MANIFEST.json", posixpath.basename(target))]
        return []

    def derive(self, path, key, content):
        return [None if content is None else canon(ws.manifest_entry(key, content))]


class LedgerParser(Parser):
    """db/ledger.sqlite as rows: accounts keyed by id ("a:<id>" -> name) and transactions keyed by their
    UNIQUE memo ("t:<memo>" -> [account, amount]). Balances are derived: serialize() recomputes every
    balance from the transactions, so a serialized ledger always satisfies the balance invariant.
    Surrogate transaction ids are reassigned; the row identity is the memo."""
    name = "ledger"

    def matches(self, path):
        return path == ws.LEDGER

    @staticmethod
    def _open(data: bytes):
        fd, tmp = tempfile.mkstemp(suffix=".sqlite")
        os.write(fd, data)
        os.close(fd)
        return tmp

    def parse(self, data):
        tmp = self._open(data)
        try:
            con = sqlite3.connect("file:%s?mode=ro" % tmp, uri=True)
            try:
                if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ParseError("ledger integrity")
                out = {"a:%d" % i: canon(n) for i, n in con.execute("SELECT id, name FROM accounts")}
                out.update({"t:" + m: canon([a, x]) for m, a, x in
                            con.execute("SELECT memo, account_id, amount FROM txns")})
                return out
            finally:
                con.close()
        except sqlite3.Error:
            raise ParseError("ledger unreadable")
        finally:
            os.unlink(tmp)

    def serialize(self, entries):
        fd, tmp = tempfile.mkstemp(suffix=".sqlite")
        os.close(fd)
        os.unlink(tmp)
        try:
            con = sqlite3.connect(tmp)
            with con:
                con.execute("CREATE TABLE accounts(id INTEGER PRIMARY KEY, name TEXT, balance INTEGER NOT NULL)")
                con.execute("CREATE TABLE txns(id INTEGER PRIMARY KEY, memo TEXT UNIQUE, account_id INTEGER, "
                            "amount INTEGER)")
                txns = sorted((k[2:], *json.loads(v)) for k, v in entries.items() if k.startswith("t:"))
                bal: Dict[int, int] = {}
                for _m, a, x in txns:
                    bal[a] = bal.get(a, 0) + x
                accts = sorted((int(k[2:]), json.loads(v)) for k, v in entries.items() if k.startswith("a:"))
                con.executemany("INSERT INTO accounts VALUES (?, ?, ?)", [(i, n, bal.get(i, 0)) for i, n in accts])
                con.executemany("INSERT INTO txns(memo, account_id, amount) VALUES (?, ?, ?)", txns)
            con.close()
            with open(tmp, "rb") as f:
                return f.read()
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    @staticmethod
    def valid(data: Optional[bytes]) -> bool:
        """Readable, passes its integrity check, and every balance equals the sum of its transactions."""
        if data is None:
            return False
        tmp = LedgerParser._open(data)
        try:
            con = sqlite3.connect("file:%s?mode=ro" % tmp, uri=True)
            try:
                if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    return False
                bad = con.execute("SELECT COUNT(*) FROM accounts a WHERE balance != (SELECT COALESCE(SUM(amount), 0) "
                                  "FROM txns WHERE account_id = a.id)").fetchone()[0]
                return bad == 0
            finally:
                con.close()
        except sqlite3.Error:
            return False
        finally:
            os.unlink(tmp)


def is_record_data(path: str) -> bool:
    return fnmatch.fnmatchcase(path, "records/*/*/*") and path.endswith((".csv", ".jsonl"))


# -- invariants ----------------------------------------------------------------

class Instance:
    __slots__ = ("name", "atoms", "pred")

    def __init__(self, name: str, atoms: Sequence[Atom], pred: Callable[[list], bool]):
        self.name, self.atoms, self.pred = name, list(atoms), pred


class Invariant:
    """A typed predicate family. instances() yields every instance that mentions at least one variable
    atom; instances over constants only cannot be changed by any plan and are left out."""
    kind = "invariant"

    def instances(self, ctx) -> Iterable[Instance]:
        raise NotImplementedError


class Covers(Invariant):
    """A manifest lists exactly the data files in its folder, each with the entry derived from it."""
    kind = "covers"

    def __init__(self, parser: ManifestParser):
        self.parser = parser

    def instances(self, ctx):
        folders = {posixpath.dirname(p) for p in ctx.var_files if is_record_data(p) or self.parser.matches(p)}
        folders |= {posixpath.dirname(sp) for sp, _k in ctx.var_entries if self.parser.matches(sp)}
        for folder in sorted(folders):
            mpath = folder + "/MANIFEST.json"
            names = {posixpath.basename(p) for p in ctx.paths_in(folder) if is_record_data(p)}
            names |= set(ctx.entry_keys(mpath))
            for n in sorted(names):
                fa, ea = ("file", folder + "/" + n), ("entry", mpath, n)
                if not (ctx.is_var(fa) or ctx.is_var(ea)):
                    continue

                def pred(v, n=n):
                    f, e = v
                    if f is None:
                        return e is None
                    return e == canon(ws.manifest_entry(n, f.data))
                yield Instance("covers:%s/%s" % (folder, n), [fa, ea], pred)


class Refers(Invariant):
    """An index entry names a file that exists."""
    kind = "refers"

    def __init__(self, parser: IndexParser):
        self.parser = parser

    def instances(self, ctx):
        ipath = self.parser.PATH
        keys = {k for sp, k in ctx.var_entries if sp == ipath}
        keys |= {k for k in ctx.entry_keys(ipath) if ctx.is_var(("file", k)) or ctx.is_var(("entry", ipath, k))}
        for k in sorted(keys):
            yield Instance("refers:" + k, [("entry", ipath, k), ("file", k)],
                           lambda v: v[0] is None or v[1] is not None)


class Cites(Invariant):
    """Every 'Ref: <path>' line of a report names a file that exists. The invariant keeps its own
    index of which report cites which file (built once per model from the current tree and from every
    candidate value of a variable report), so the planner knows nothing about reports or references."""
    kind = "cites"

    def __init__(self, pattern: str = "docs/reports/*.txt"):
        self.pattern = pattern

    @staticmethod
    def refs(data: bytes) -> List[str]:
        return [l[5:] for l in data.decode("utf-8", "replace").splitlines() if l.startswith("Ref: ")]

    def citing(self, ctx, target: str) -> List[str]:
        def build():
            index: Dict[str, set] = {}
            for p in ctx.current_paths():
                if fnmatch.fnmatchcase(p, self.pattern):
                    for t in self.refs(ctx.read_current(p)):
                        index.setdefault(t, set()).add(p)
            for p in ctx.var_files:
                if fnmatch.fnmatchcase(p, self.pattern):
                    for v in ctx.file_candidates(p):
                        if v is not None:
                            for t in self.refs(v.data):
                                index.setdefault(t, set()).add(p)
            return index
        return sorted(ctx.memo(("cites-index", self.pattern), build).get(target, ()))

    def instances(self, ctx):
        reports = set()
        for p in ctx.var_files:
            if fnmatch.fnmatchcase(p, self.pattern):
                reports.add(p)
            reports |= set(self.citing(ctx, p))
        for r in sorted(reports):
            targets = sorted({t for v in ctx.file_candidates(r) if v is not None for t in self.refs(v.data)})
            atoms = [("file", r)] + [("file", t) for t in targets]
            idx = {t: i + 1 for i, t in enumerate(targets)}

            def pred(v, idx=idx):
                if v[0] is None:
                    return True
                return all(v[idx[t]] is not None for t in Cites.refs(v[0].data))
            yield Instance("cites:" + r, atoms, pred)


class Sealed(Invariant):
    """A file listed in archive/SEAL.json exists with its sealed SHA-256. The seal is read from the
    current tree: a session that rewrote the seal itself would need these instances over the seal's
    candidate values, which this specification does not build (no session in the test set writes the
    seal; Readable still requires it to stay readable if one did)."""
    kind = "sealed"
    SEAL = "archive/SEAL.json"

    def instances(self, ctx):
        seal = ctx.const_json(self.SEAL)
        if not isinstance(seal, dict):
            return
        for p in sorted(ctx.var_files):
            if p in seal:
                digest = seal[p]
                yield Instance("sealed:" + p, [("file", p)], lambda v, d=digest: v[0] is not None and v[0].sha == d)


class LedgerValid(Invariant):
    """The ledger is readable and consistent. Only needed when it is planned as a whole file (its
    versions could not all be parsed, or entry merge is off); a serialized ledger is valid by
    construction."""
    kind = "ledger"

    def instances(self, ctx):
        if ws.LEDGER in ctx.var_files:
            yield Instance("ledger:valid", [("file", ws.LEDGER)],
                           lambda v: v[0] is not None and LedgerParser.valid(v[0].data))


class Readable(Invariant):
    """A metadata file planned as a whole file (its versions could not all be parsed, or entry merge is
    off) must end up present and readable: the tree's checker flags an unreadable index or seal. A file
    planned entry by entry is serialized by its parser and is readable by construction."""
    kind = "readable"

    def __init__(self, paths: Sequence[str], parse: Callable[[str, bytes], object]):
        self.paths, self.parse = list(paths), parse

    def instances(self, ctx):
        for p in self.paths:
            if p in ctx.var_files:
                def pred(v, p=p):
                    if v[0] is None:
                        return False
                    try:
                        self.parse(p, v[0].data)
                        return True
                    except (ParseError, ValueError, UnicodeDecodeError):
                        return False
                yield Instance("readable:" + p, [("file", p)], pred)


def _parse_metadata(path: str, data: bytes):
    if path == IndexParser.PATH:
        return IndexParser().parse(data)
    seal = json.loads(data.decode("utf-8"))
    if not isinstance(seal, dict):
        raise ParseError("seal")
    return seal


class Spec:
    """Parsers, invariants, and the workspace's own consistency checker (a function from a tree root to
    a list of violation messages), which validates a plan on its shadow copy before commit."""

    def __init__(self, parsers: List[Parser], invariants: List[Invariant],
                 checker: Optional[Callable[[object], List[str]]] = None):
        self.parsers, self.invariants, self.checker = parsers, invariants, checker

    def parser(self, path: str, enabled: Optional[set] = None) -> Optional[Parser]:
        for p in self.parsers:
            if (enabled is None or p.name in enabled) and p.matches(path):
                return p
        return None

    def governors(self, target: str, enabled: Optional[set] = None) -> List[Tuple[str, str, Parser]]:
        """Structured files (and keys) whose entries describe `target`."""
        return [(spath, key, p) for p in self.parsers if enabled is None or p.name in enabled
                for spath, key in p.governing(target)]


def wsafety_spec() -> Spec:
    """The specification of the wsafety test tree: three parsers and six invariant types. They check
    what wsafety.workspace.violations checks (see the module docstring for the one exception)."""
    index, manifest, ledger = IndexParser(), ManifestParser(), LedgerParser()
    return Spec([index, manifest, ledger],
                [Covers(manifest), Refers(index), Cites(), Sealed(), LedgerValid(),
                 Readable([IndexParser.PATH, Sealed.SEAL], _parse_metadata)], checker=ws.violations)
