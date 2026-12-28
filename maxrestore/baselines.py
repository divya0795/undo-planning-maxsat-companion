"""Recovery baselines that use the journal: scoped restore (wsafety's R-C), scoped restore followed by
regeneration of derived metadata (R-C+), scoped restore followed by an entry-by-entry merge of the
shared structured files and regeneration (R-D), and per-action verified undo (R-E, our implementation of
the idea of verified per-action inversion), and R-D-dagger (R-D committed through MaxRestore's shadow-check
commit rule against R-C).

Every function that regenerates or checks takes an optional `world` (maxrestore.world); without one it
uses the wsafety tree's regenerate() below and wsafety.workspace.violations, as before worlds existed."""
from __future__ import annotations

import json
from typing import Dict, Optional

from wsafety import workspace as ws
from wsafety.journal import Journal
from wsafety.ops import OpError, Tree

from .spec import ParseError


def _regen(world):
    return world.regenerate if world is not None else regenerate


def _check(world):
    return world.violations if world is not None else ws.violations


def undone_actions(journal: Journal, session: str) -> int:
    """Actions of the session whose every journal entry is now marked undone (undone in full)."""
    acts = {}
    for e in journal.entries:
        if e["session"] == session:
            acts[e["action"]] = acts.get(e["action"], True) and bool(e["undone"])
    return sum(acts.values())


def scoped_restore(tree: Tree, journal: Journal, session: str) -> Dict:
    """R-C: undo the whole session from the journal, newest change first; a file changed since is a
    conflict and is left alone (wsafety.journal.Journal.undo)."""
    actions = {e["action"] for e in journal.entries if e["session"] == session and not e["undone"]}
    r = journal.undo(tree, session)
    partial = {c["action"] for c in r["conflicts"]}
    return {"written": r["restored"], "bytes": r["bytes"], "conflicts": len(r["conflicts"]),
            "conflict_paths": [c["path"] for c in r["conflicts"]],
            "inverted": len(actions - partial)}          # actions undone in full (no record left as a conflict)


def regenerate(tree: Tree) -> Dict:
    """Rebuild derived metadata from the files as they are: every records manifest from its folder's
    data files, and the document index without entries whose document is missing. This is the repair
    script an operator would write for this tree; it encodes two of the invariants by hand."""
    changes = []
    folders = sorted({p.rsplit("/", 1)[0] for p in tree.state if p.startswith("records/") and p.count("/") == 3})
    for folder in folders:
        names = sorted(p.rsplit("/", 1)[1] for p in tree.state
                       if p.startswith(folder + "/") and p.endswith((".csv", ".jsonl")) and p.count("/") == 3)
        files = {n: ws.manifest_entry(n, tree.read(folder + "/" + n)) for n in names}
        data = ws.dump_json({"files": files}).encode()
        path = folder + "/MANIFEST.json"
        if tree.state.get(path, (None,))[0] != ws.sha(data):
            changes.append({"path": path, "data": data, "mode": 0o644})
    ipath = "docs/index.json"
    if ipath in tree.state:
        try:
            docs = json.loads(tree.read(ipath).decode())["documents"]
            kept = {k: v for k, v in docs.items() if k in tree.state}
            if kept != docs:
                changes.append({"path": ipath, "data": ws.dump_json({"documents": kept}).encode(),
                                "mode": tree.state[ipath][1]})
        except (ValueError, KeyError):
            pass
    tree.apply(changes)
    return {"written": len(changes), "bytes": sum(len(c["data"]) for c in changes)}


def scoped_regenerate(tree: Tree, journal: Journal, session: str, world=None) -> Dict:
    """R-C+: scoped restore, then regenerate derived metadata."""
    a = scoped_restore(tree, journal, session)
    b = _regen(world)(tree)
    return {"written": a["written"] + b["written"], "bytes": a["bytes"] + b["bytes"], "conflicts": a["conflicts"]}


def _blob(journal: Journal, tree: Tree, path: str, state) -> Optional[bytes]:
    if state is None:
        return None
    p = journal.folder / "blobs" / state[0]
    if p.exists():
        return p.read_bytes()
    if tree.state.get(path, (None,))[0] == state[0]:
        return tree.read(path)
    raise KeyError(path)


def entry_merge(tree: Tree, journal: Journal, session: str, paths, parsers) -> Dict:
    """For each shared structured file in `paths`, invert the session's own changes entry by entry,
    reading them action by action from the after-image journal (each action's before- and after-image),
    so that another writer's edit made between two of the session's actions is never taken for the
    session's. An entry the session changed and that still holds the value the session's last change
    gave it is set back to its value before the session's first change, or, if another writer changed
    it between two of the session's changes, to that writer's value. An entry someone changed after the
    session's last change is kept, and so is every entry the session did not change. No invariants are
    consulted."""
    changes, merged = [], 0
    for path in paths:
        parser = next((q for q in parsers if q.matches(path)), None)
        evs = [e for e in journal.entries if e["session"] == session and e["path"] == path]
        if parser is None or not evs:
            continue
        try:
            steps = [(parser.parse(_blob(journal, tree, path, e["before"])) if e["before"] else {},
                      parser.parse(_blob(journal, tree, path, e["after"])) if e["after"] else {}) for e in evs]
            cur = parser.parse(tree.read(path)) if path in tree.state else {}
        except (ParseError, KeyError, OpError):
            continue
        restore, last = {}, {}                       # per key: value to put back; the session's last value
        for b, a in steps:
            for k in set(b) | set(a):
                if b.get(k) == a.get(k):
                    continue
                if k not in restore:
                    restore[k] = b.get(k)
                elif b.get(k) != last[k]:            # another writer changed it between two session changes
                    restore[k] = b.get(k)
                last[k] = a.get(k)
        out = dict(cur)
        for k, v in restore.items():
            if cur.get(k) == last[k] and v != last[k]:
                if v is None:
                    out.pop(k, None)
                else:
                    out[k] = v
        if out != cur:
            mode = tree.state[path][1] if path in tree.state else 0o644
            changes.append({"path": path, "data": parser.serialize(out), "mode": mode})
            merged += 1
            for e in evs:
                e["undone"] = True
    tree.apply(changes)
    return {"written": len(changes), "bytes": sum(len(c["data"]) for c in changes), "merged": merged}


def scoped_merge_regenerate(tree: Tree, journal: Journal, session: str, parsers, world=None) -> Dict:
    """R-D: scoped restore; then entry_merge on every structured file scoped restore left as a
    conflict; then regenerate derived metadata. This is what an operator script could do with an
    after-image journal and no reasoning about invariants."""
    a = scoped_restore(tree, journal, session)
    b = entry_merge(tree, journal, session, a["conflict_paths"], parsers)
    c = _regen(world)(tree)
    return {"written": a["written"] + b["written"] + c["written"], "bytes": a["bytes"] + b["bytes"] + c["bytes"],
            "conflicts": a["conflicts"], "merged": b["merged"]}


def per_action_verified(tree: Tree, journal: Journal, session: str, regen: bool = False, world=None) -> Dict:
    """R-E, per-action verified undo (our implementation of the idea of verified per-action inversion):
    invert the session's actions one at a time, newest first; each inversion is checked against its
    before-image digests (by the journal) and against the tree's invariants, and is rolled back if it
    leaves more invariants broken than before it. There is no joint optimization and no merge inside a
    file. With regen=True (R-E+), derived metadata is regenerated after each tentative inversion and
    before the count, so a manifest or index entry that the inversion left stale does not by itself
    cause the rollback."""
    actions = sorted({e["action"] for e in journal.entries if e["session"] == session and not e["undone"]},
                     reverse=True)
    written = nbytes = kept = 0
    check, regenerate_ = _check(world), _regen(world)
    before = len(check(tree.root))
    for a in actions:
        snap = tree.snapshot()
        r = journal.undo(tree, session, actions=[a])
        g = regenerate_(tree) if regen else {"written": 0, "bytes": 0}
        after = len(check(tree.root))
        if after > before:
            tree.restore(snap)
            for e in journal.entries:
                if e["session"] == session and e["action"] == a:
                    e["undone"] = False
            kept += 1
            continue
        before = after
        written += r["restored"] + g["written"]
        nbytes += r["bytes"] + g["bytes"]
    return {"written": written, "bytes": nbytes, "kept_actions": kept}


def shadow_checked(tree: Tree, primary, fallback, check, copy_tree) -> Dict:
    """R-D-dagger: the commit rule of MaxRestore (Observation 3.4) around a method that is not a
    planner. `primary(t)` (R-D) runs on a copy of the tree; if that copy passes the checker, R-D is
    run on the tree itself. Otherwise `fallback(t)` (R-C) runs on another copy, and the tree gets R-C
    only if R-C's copy has strictly fewer checker violations; else R-D. Each callable must start from
    the same journal state on every call (a fresh journal copy), so a run on the tree reproduces the
    run on its copy. `copy_tree(tree)` returns (Tree, root) of a real copy."""
    import shutil
    copy, root = copy_tree(tree)
    try:
        primary(copy)
        rd_bad = len(check(root))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    rc_bad = None
    if rd_bad:
        copy, root = copy_tree(tree)
        try:
            fallback(copy)
            rc_bad = len(check(root))
        finally:
            shutil.rmtree(root, ignore_errors=True)
    use_fallback = rc_bad is not None and rc_bad < rd_bad
    st = dict((fallback if use_fallback else primary)(tree))
    st.update(committed_by="R-C" if use_fallback else "R-D", shadow_violations=rd_bad,
              shadow_rejected=int(bool(rd_bad)), fallback=int(use_fallback),
              fallback_violations=-1 if rc_bad is None else rc_bad)
    return st
