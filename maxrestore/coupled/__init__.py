"""The second workspace ("coupled"): an operations workspace whose invariants couple variable entry
slots (review R1 C1.3). See experiments/COUPLED_WORKSPACE.md for the design, the session families and
the pre-registered expectations.

    from maxrestore.coupled import world
    w = world()                       # implements the World interface of maxrestore/world.py
    w.build(root, seed); sessions = w.sessions(root, seed, 20); spec = w.spec()

maxrestore.world.get_world("coupled") finds CoupledWorld here by its `name`. Importing this package
registers the workspace's update functions (cw_*) into wsafety.ops.UPDATE.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from . import ops  # noqa: F401  (registers the cw_* update functions)
from . import sessions as _sessions
from . import spec as _spec
from . import workspace as _ws


class CoupledWorld:
    """The operations workspace: catalog, per-region open orders, account limits and a derived
    storefront feed (coupled/workspace.py), families CW1-CW5 (coupled/sessions.py) and MaxRestore's
    specification of it (coupled/spec.py)."""
    name = "coupled"
    shared = _ws.STRUCTURED                    # every structured file is shared by many writers
    ledger: Optional[str] = None               # no SQLite ledger in this workspace
    families = list(_sessions.FAMILIES)

    @property
    def parsers(self) -> list:
        return _spec.parsers()

    def spec(self):
        return _spec.coupled_spec()

    def build(self, root: Path, seed: int, scale: int = 1) -> None:
        _ws.build(root, seed, scale=scale)

    def sessions(self, root: Path, seed: int, per_family: int) -> List[dict]:
        return _sessions.make_sessions(root, seed, per_family)

    def background(self, rng, paths, tag, hot=()) -> List[dict]:
        return _sessions.background(rng, paths, tag, hot)

    def violations(self, root: Path) -> List[str]:
        return _ws.violations(root)

    def regenerate(self, tree) -> dict:
        return _ws.regenerate(tree)

    def ledger_memos(self, path: Path) -> Optional[set]:
        return None

    def coupling(self, tree, journal, session: str) -> dict:
        """The coupling statistic of the damaged tree's whole-session model (spec.coupling; integration
        hook 3 of COUPLED_WORKSPACE.md), recorded once per trial by trial.run_trial as coupling_* columns.
        The Model is built with the specification's parsers named explicitly (its default, None, would
        plan every structured file as a whole file)."""
        from ..planner import Model
        spec = self.spec()
        m = Model(tree, journal, session, spec, parsers={p.name for p in spec.parsers})
        c = _spec.coupling(m)
        kinds = c.pop("open2_by_kind", {}) or {}
        c["open2_kinds"] = ";".join("%s %d" % kv for kv in sorted(kinds.items()))
        c["var_slots"] = sum(not s.fixed for s in m.slots)
        return c


def world() -> CoupledWorld:
    return CoupledWorld()
