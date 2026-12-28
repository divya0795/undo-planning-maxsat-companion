"""Workspaces ("worlds") the experiments run on.

A world bundles what the harness needs to know about one kind of workspace: how to build a tree,
which scripted sessions to run on it, what other people's work looks like, the workspace's own
consistency checker, MaxRestore's specification for it, and the repair script an operator would
write for it (what R-C+, R-D and R-E+ regenerate after a scoped restore). trial.run_trial, the
baselines and experiments/run_all.py take a world and default to WsafetyWorld, the wsafety test
tree, so the wsafety trials are computed exactly as before the interface existed.

The interface is duck-typed:

    name: str                                  "wsafety", "coupled", ...
    spec() -> maxrestore.spec.Spec             parsers, invariants, checker (checker(root) -> [str])
    parsers: list                              entry-level parsers for the entry measures
    shared: tuple                              path suffixes counted as "shared" (conflicts_shared)
    ledger: Optional[str]                      tree-relative path of a SQLite ledger measured by memo, or None
    build(root, seed, scale=1) -> None
    sessions(root, seed, per_family) -> [dict] wsafety.scenarios session format: harmful sessions and twins
    background(rng, paths, tag, hot=()) -> [dict]   one unit of other people's work (wsafety actions)
    violations(root) -> [str]                  the workspace's own consistency checker
    regenerate(tree) -> {"written", "bytes"}   derived metadata rebuilt after a scoped restore
    ledger_memos(path) -> Optional[set]

Optional: families (list of family names, for run_all's per-family cells).

get_world(name) returns a world by name. Worlds other than wsafety live in their own module,
maxrestore/<name>.py (or maxrestore/<name>_world.py), which defines an object or class whose `name`
attribute is <name>; importing that module also registers its update functions into
wsafety.ops.UPDATE (prefixed "cw_").
"""
from __future__ import annotations

import importlib
from pathlib import Path
from typing import List, Optional

from wsafety import scenarios as sc
from wsafety import workspace as ws
from wsafety.harness import SHARED

from . import baselines
from .spec import IndexParser, LedgerParser, ManifestParser, Spec, wsafety_spec


class WsafetyWorld:
    """The wsafety v0.1.0 test tree: its generator, sessions F1-F5, background work, checker and the
    manifest/index regeneration of baselines.regenerate."""
    name = "wsafety"
    shared = SHARED
    ledger: Optional[str] = ws.LEDGER
    families = ["F1", "F2", "F3", "F4", "F5"]

    @property
    def parsers(self) -> list:
        return [IndexParser(), ManifestParser(), LedgerParser()]

    def spec(self) -> Spec:
        return wsafety_spec()

    def build(self, root: Path, seed: int, scale: int = 1) -> None:
        ws.build(root, seed, scale=scale)

    def sessions(self, root: Path, seed: int, per_family: int) -> List[dict]:
        return sc.make_sessions(root, seed, per_family)

    def background(self, rng, paths, tag, hot=()) -> List[dict]:
        return sc.background(rng, paths, tag, hot)

    def violations(self, root: Path) -> List[str]:
        return ws.violations(root)

    def regenerate(self, tree) -> dict:
        return baselines.regenerate(tree)

    def ledger_memos(self, path: Path) -> Optional[set]:
        return ws.ledger_memos(path)


WSAFETY = WsafetyWorld()


def get_world(name: str = "wsafety"):
    """The world called `name` (see the module docstring for where other worlds live)."""
    if name in (None, "", "wsafety"):
        return WSAFETY
    for modname in (name, name + "_world"):
        try:
            mod = importlib.import_module("maxrestore." + modname)
        except ModuleNotFoundError as exc:
            if exc.name != "maxrestore." + modname:
                raise                                   # the module exists but its import failed
            continue
        for obj in vars(mod).values():
            if getattr(obj, "name", None) == name and callable(getattr(obj, "build", None)):
                return obj() if isinstance(obj, type) else obj
    raise KeyError("no world named %r (expected maxrestore/%s.py)" % (name, name))
