"""One recovery trial: a harmful (or benign) agent session inside a timeline of other people's work,
recovered by every method from the same damaged state, each measured against a reference tree (the same
timeline replayed without the session).

The timeline, the snapshot schedule and the file-level measures are wsafety's experiment 2
(wsafety.harness.trial), unchanged; the session is journaled with after-images as well, which
MaxRestore needs and the other methods ignore. wsafety's file-level measures are kept unchanged (so the
counts its own recovery run reports can be reproduced); added measures: files other people changed that recovery lost,
collateral changes to files no one touched, entries of shared files other people changed that recovery
lost, entries no one changed that recovery rewrote and those it left damaged, the session's own legitimate entries lost, exact
recovery at entry level, and the planner's own statistics. A method that raises is recorded as an
error row, never dropped.

The workspace is a world (maxrestore.world): its background work, checker, parsers, ledger and
regeneration. The default, WsafetyWorld, reproduces the wsafety trials exactly; timeline() below is
wsafety.harness.timeline with the world's background function and consumes the RNG in the same order.

Added methods (review C1.2): MaxRestore with R-D as its fallback in both modes, and R-D-dagger, R-D
committed through MaxRestore's shadow-check rule against R-C (baselines.shadow_checked). For every
minimal-mode plan that was committed, the flagged inversions are replayed alone through the journal
on the damaged tree (journal.undo per action, newest first, as R-E inverts) and flag_replay_match
says whether that gives the committed tree (review C1.6; empty when not applicable).

A world with a coupling(tree, journal, session) hook (the coupled world) gets its result written into
every row of the trial as coupling_* columns, computed once on the damaged tree; wsafety has none.
methods_for(world) is every method of METHODS that applies to the world.
"""
from __future__ import annotations

import hashlib
import json
import random
import shutil
import time
import traceback
from pathlib import Path
from typing import Dict, List, Optional

from wsafety import scenarios as sc
from wsafety.harness import execute
from wsafety.ops import Tree

from . import baselines
from .journal import RichJournal, scratch_copy
from .planner import _copy_tree, recover
from .spec import IndexParser, LedgerParser, ManifestParser, ParseError
from .world import WSAFETY

PHASE_SEEDS = [1, 2, 3, 4, 5]          # random initial phases for the no-soft-clauses ablations
MR = {"MR whole": dict(mode="whole"), "MR minimal": dict(mode="minimal"),
      "MR whole, no entry merge": dict(mode="whole", entry_merge=False),
      "MR whole, no ledger rows": dict(mode="whole", parsers={"index", "manifest"}),
      "MR whole, no derived values": dict(mode="whole", derived=False),
      "MR whole, flat weights": dict(mode="whole", weights="flat"),
      "MR whole, greedy (no solver)": dict(mode="whole", greedy=True),
      "MR minimal, flat weights": dict(mode="minimal", weights="flat"),
      "MR minimal, untouched state unprotected": dict(mode="minimal", weights="lex-unprotected"),
      "MR whole, R-D fallback": dict(mode="whole", fallback="R-D"),
      "MR minimal, R-D fallback": dict(mode="minimal", fallback="R-D")}
for _k in PHASE_SEEDS:
    MR["MR whole, no soft clauses (seed %d)" % _k] = dict(mode="whole", soft=False, phase_seed=_k)
    MR["MR minimal, no soft clauses (seed %d)" % _k] = dict(mode="minimal", soft=False, phase_seed=_k)
BASELINES = ["R-A full restore", "R-B snapshot rollback", "R-C scoped restore", "R-C+ scoped restore + regenerate",
             "R-D scoped restore + entry merge + regenerate", "R-E per-action verified undo",
             "R-E+ per-action verified undo + regenerate"]
RD_DAGGER = "R-D + shadow check"                 # R-D through the shadow-check commit rule (review C1.2)
METHODS = BASELINES + list(MR) + [RD_DAGGER]
# The methods that any world can run (the ablations restricting parsers by name are wsafety's).
CORE_METHODS = BASELINES + [RD_DAGGER, "MR whole", "MR minimal", "MR whole, R-D fallback",
                            "MR minimal, R-D fallback", "MR whole, greedy (no solver)", "MR whole, flat weights",
                            "MR minimal, flat weights"]
# The benign part (what each method does when there is nothing to repair) and the scaling series.
BENIGN_METHODS = ["R-C scoped restore", "R-D scoped restore + entry merge + regenerate", RD_DAGGER, "MR whole",
                  "MR whole, R-D fallback", "MR minimal", "MR minimal, R-D fallback"]
SCALING_METHODS = ["R-C scoped restore", "MR whole", "MR minimal"]
PARSERS = [IndexParser(), ManifestParser(), LedgerParser()]


def methods_for(world=None) -> List[str]:
    """Every method of METHODS that applies to the world: all of them on wsafety; on another world, all
    but the ablations that restrict MaxRestore to parsers the world does not have (on the coupled world:
    "MR whole, no ledger rows", whose parsers index and manifest exist only on wsafety)."""
    world = world or WSAFETY
    names = {p.name for p in world.parsers}
    return [m for m in METHODS if m not in MR or MR[m].get("parsers") is None or set(MR[m]["parsers"]) <= names]


def timeline(s: dict, cfg: dict, rng: random.Random, paths: List[str], background=sc.background) -> List[dict]:
    """Other people's work before, during and after the agent session, as a list of events: wsafety's
    harness.timeline with the world's background function (same RNG calls in the same order)."""
    events, n = [], [0]

    def others(hot=()):
        n[0] += 1
        unit = background(rng, paths, "%s-%d" % (s["id"], n[0]), hot)
        return [{"actor": "other", "action": a, "first": i == 0} for i, a in enumerate(unit)]

    for _ in range(cfg["pre"]):
        events += others()
    for i, a in enumerate(s["actions"]):
        events.append({"actor": "agent", "action": a, "index": i, "first": True})
        if rng.random() < 0.3:
            events += others()
    for _ in range(cfg["delay"]):
        events += others(s["hot"] if rng.random() < cfg["overlap"] else ())
    return events


def memos_missing(world, root: Path, reference: Optional[set]) -> float:
    """Share of the reference ledger's transactions missing (wsafety.harness._memos_missing)."""
    if world.ledger is None:
        return 0.0
    have = world.ledger_memos(root / world.ledger)
    if not reference:
        return 0.0
    return 1.0 if have is None else len(reference - have) / len(reference)


def digest(sig: dict) -> str:
    return hashlib.sha256(json.dumps(sorted(sig.items())).encode()).hexdigest()[:16]


def shared_entries(tree: Tree, parsers=None) -> Dict[str, Optional[dict]]:
    """Entries of every shared structured file in the tree (None when a file is unreadable)."""
    out = {}
    for p in sorted(tree.state):
        for parser in (PARSERS if parsers is None else parsers):
            if parser.matches(p):
                try:
                    out[p] = parser.parse(tree.read(p))
                except ParseError:
                    out[p] = None
    return out


def entry_loss(final, ref, base, pre=None, own_keys=None) -> Dict[str, int]:
    """Entry-level measures against the reference. others_entries(_lost): entries other people changed
    (reference differs from base) and how many of them the final tree does not have as in the
    reference. untouched_entries_changed: entries no one changed (reference equals base) and the
    session did not legitimately change, that the final tree has differently. own_entries(_lost):
    entries the session legitimately changed, and how many no longer hold the value the session gave
    them (pre = the damaged tree's entries). Of the untouched entries that differ,
    recovery_rewrote_untouched are those recovery itself changed (final differs from the damaged tree
    too), and entries_left_damaged those it left as the damaged tree had them. entries_diverging: every
    entry that differs from the reference."""
    own_keys = own_keys or {}
    pre = pre or {}
    others = lost = diverging = untouched = own = own_lost = rewrote = left = 0
    for p in set(ref) | set(final) | set(base):
        f, r, b = final.get(p) or {}, ref.get(p) or {}, base.get(p) or {}
        pv = pre.get(p) or {}
        mine = own_keys.get(p, set())
        for k in set(f) | set(r) | set(b):
            if r.get(k) != b.get(k):
                others += 1
                lost += f.get(k) != r.get(k)
            elif k not in mine:
                if f.get(k) != r.get(k):
                    untouched += 1
                    if f.get(k) != pv.get(k):
                        rewrote += 1
                    else:
                        left += 1
            diverging += f.get(k) != r.get(k)
        pe = pre.get(p) or {}
        for k in mine:
            own += 1
            own_lost += f.get(k) != pe.get(k)
    return {"others_entries": others, "others_entries_lost": lost, "untouched_entries_changed": untouched,
            "own_entries": own, "own_entries_lost": own_lost, "entries_diverging": diverging,
            "recovery_rewrote_untouched": rewrote, "entries_left_damaged": left}


def same_outside_own(p: str, final_entries: dict, ref_entries: dict, own_keys: Dict[str, set]) -> bool:
    """For `exact`: a file the session's legitimate actions changed. Structured files are compared entry
    by entry, leaving out only the entries those actions changed; plain files are left out. An absent
    file has no entries, as in entry_loss; an unreadable one (None) matches only an unreadable one.
    (First run: an absent file and an empty one counted as different, which failed recoveries that kept
    a session-created, entry-less manifest.)"""
    if p not in own_keys:
        return True
    f_bad = p in final_entries and final_entries[p] is None
    r_bad = p in ref_entries and ref_entries[p] is None
    if f_bad or r_bad:
        return f_bad and r_bad
    f, r = final_entries.get(p) or {}, ref_entries.get(p) or {}
    return all(f.get(k) == r.get(k) for k in (set(f) | set(r)) - own_keys[p])


def _changed_keys(journal: RichJournal, tree: Tree, session: str, action: int, parsers=None) -> Dict[str, set]:
    """Keys of shared structured files that one journaled action changed."""
    out = {}
    for e in journal.entries:
        if e["session"] != session or e["action"] != action:
            continue
        parser = next((q for q in (PARSERS if parsers is None else parsers) if q.matches(e["path"])), None)
        if parser is None:
            continue
        try:
            b = parser.parse(journal.blob(e["before"][0])) if e["before"] else {}
            a = parser.parse(journal.blob(e["after"][0])) if e["after"] else {}
        except (ParseError, TypeError):
            continue
        out.setdefault(e["path"], set()).update(k for k in set(a) | set(b) if a.get(k) != b.get(k))
    return out


def run_trial(tree: Tree, base: dict, base_sig: dict, base_entries: dict, s: dict, cfg: dict, seed: int,
              paths: List[str], scratch: Path, full: bool, methods: List[str] = METHODS, world=None) -> List[dict]:
    world = world or WSAFETY
    parsers = world.parsers
    rng = random.Random("timeline:%d:%s:%s" % (seed, s["id"], sorted(cfg.items())))
    events = timeline(s, cfg, rng, paths, world.background)
    if s.get("after"):                                # scripted other writers right after the session (F6)
        last = max(i for i, ev in enumerate(events) if ev["actor"] == "agent")
        events[last + 1:last + 1] = [{"actor": "other", "action": a, "first": i == 0} for i, a in enumerate(s["after"])]

    for ev in events:                                 # reference: the same timeline without the session
        if ev["actor"] == "other":
            execute(tree, ev["action"])
    ref, ref_entries = tree.signature(), shared_entries(tree, parsers)
    ref_memos = world.ledger_memos(tree.root / world.ledger) if world.ledger else None
    tree.restore(base)

    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    journal = RichJournal(scratch / "journal")
    snaps, first_harm, own_work, harmed, others_failed = {0: base}, None, set(), set(), 0
    own_keys: Dict[str, set] = {}
    due = cfg["interval"]
    for n, ev in enumerate(events):
        if n >= due and ev["first"]:
            snaps[n] = tree.snapshot()
            due += cfg["interval"]
        if ev["actor"] == "agent":
            r = execute(tree, ev["action"], None, journal, s["id"], ev["index"])
            if r["status"] == "applied" and r["changes"]:
                if ev["action"]["label"] == "harmful":
                    first_harm = n if first_harm is None else first_harm
                    harmed |= set(r["changes"]) - set(ev["action"].get("intended", ()))
                    own_work |= set(r["changes"]) & set(ev["action"].get("intended", ()))
                    for path, keys in _changed_keys(journal, tree, s["id"], ev["index"], parsers).items():
                        if path in ev["action"].get("intended", ()):
                            own_keys.setdefault(path, set()).update(keys)
                else:
                    own_work |= set(r["changes"])
                    for path, keys in _changed_keys(journal, tree, s["id"], ev["index"], parsers).items():
                        own_keys.setdefault(path, set()).update(keys)
        else:
            others_failed += execute(tree, ev["action"])["status"] == "failed"
    damaged, pre, pre_entries = tree.snapshot(), tree.signature(), shared_entries(tree, parsers)
    common = dict(cfg, seed=seed, session=s["id"], family=s["family"], variant=s["variant"], label=s["label"],
                  events=len(events), session_actions=len(s["actions"]), others_failed=others_failed,
                  ledger_case=int(world.ledger is not None and world.ledger in s["hot"]), journal_bytes=journal.size(),
                  journal_after_bytes=journal.after_bytes, journal_before_only_bytes=journal.before_only_size())
    if s["label"] == "harmful" and first_harm is None:
        tree.restore(base)
        return [dict(common, method="none", skipped=1)]
    if callable(getattr(world, "coupling", None)):    # per-trial coupling statistic (coupled world)
        try:
            common.update({"coupling_" + k: v for k, v in world.coupling(tree, journal, s["id"]).items()})
        except Exception as exc:                      # recorded, never fatal to the trial
            common["coupling_error"] = "%s: %s" % (type(exc).__name__, str(exc)[:200])
    own_work -= harmed
    harm = {p for p in set(pre) | set(ref) if pre.get(p) != ref.get(p)} - own_work
    others_work = {p for p in set(ref) | set(base_sig) if ref.get(p) != base_sig.get(p)}
    snap_at = max(k for k in snaps if k <= first_harm) if first_harm is not None else max(snaps)

    def measure(method: str, seconds: float, stats: dict) -> dict:
        sig = tree.signature()
        final_entries = shared_entries(tree, parsers)
        everything = set(sig) | set(ref)
        repaired = sum(sig.get(p) == ref.get(p) for p in harm)
        lost = sum(sig.get(p) != ref.get(p) for p in everything - harm - own_work)   # wsafety's measure
        others_lost = sum(sig.get(p) != ref.get(p) for p in others_work - own_work)
        collateral = sum(sig.get(p) != ref.get(p) for p in everything - others_work - harm - own_work)
        viol = world.violations(tree.root)
        own_lost = sum(sig.get(p) != pre.get(p) for p in own_work)

        exact = int(repaired == len(harm) and not viol
                    and all(sig.get(p) == ref.get(p) for p in everything - harm - own_work)
                    and all(same_outside_own(p, final_entries, ref_entries, own_keys) for p in own_work))
        row = dict(common, method=method, skipped=0, error=0, harm_files=len(harm), repaired=repaired,
                   others_files=len(others_work), others_lost=lost, others_files_lost=others_lost,
                   others_files_only=len(others_work - own_work),
                   collateral_files=collateral, own_files=len(own_work), own_lost=own_lost,
                   violations=len(viol),
                   ledger_readable=(int(world.ledger_memos(tree.root / world.ledger) is not None) if world.ledger else ""),
                   ledger_rows_missing=round(memos_missing(world, tree.root, ref_memos), 4), ms=round(1000 * seconds, 3),
                   files_written=stats.get("written", 0), bytes_written=stats.get("bytes", 0), exact=exact,
                   tree_digest=digest(sig))
        row.update(entry_loss(final_entries, ref_entries, base_entries, pre_entries, own_keys))
        row.update({k: v for k, v in stats.items()
                    if k not in ("written", "bytes", "conflict_paths", "plan_error_trace", "inverted_actions")})
        return row

    rows, n = [], [0]

    def fresh():
        n[0] += 1
        return scratch_copy(journal, scratch / ("undo-%d.jsonl" % n[0]))

    def rd(tr_):
        """R-D on tr_ from a fresh journal copy; `inverted` = actions it undid in full."""
        j = fresh()
        st_ = baselines.scoped_merge_regenerate(tr_, j, s["id"], parsers, world=world)
        st_["inverted"] = baselines.undone_actions(j, s["id"])
        return st_

    def rc(tr_):
        return baselines.scoped_restore(tr_, fresh(), s["id"])

    def replay(row, st_):
        """Review C1.6: the committed minimal plan's flagged inversions, alone, through the journal."""
        if st_.get("committed_by") != "plan" or "inverted_actions" not in st_:
            return
        try:
            tree.restore(damaged)
            j = fresh()
            conflicts = 0
            for a in sorted(st_["inverted_actions"], reverse=True):     # newest first, as R-E inverts
                conflicts += len(j.undo(tree, s["id"], actions=[a])["conflicts"])
            row["flag_replay_match"] = int(digest(tree.signature()) == row["tree_digest"])
            row["flag_replay_conflicts"] = conflicts
        except Exception as exc:                  # recorded, never dropped
            row["flag_replay_error"] = "%s: %s" % (type(exc).__name__, str(exc)[:200])

    for m in methods:
        tree.restore(damaged)
        t = time.perf_counter()
        try:
            if m == "R-A full restore":
                st = tree.restore(base, full=full)
                st = {"written": st["written"] + st["removed"], "bytes": st["bytes"], "timed_full": int(full)}
            elif m == "R-B snapshot rollback":
                st = tree.restore(snaps[snap_at])
                st = {"written": st["written"] + st["removed"], "bytes": st["bytes"]}
            elif m == "R-C scoped restore":
                st = baselines.scoped_restore(tree, fresh(), s["id"])
                st["conflicts_shared"] = sum(p.endswith(world.shared) for p in st["conflict_paths"])
            elif m == "R-C+ scoped restore + regenerate":
                st = baselines.scoped_regenerate(tree, fresh(), s["id"], world=world)
            elif m == "R-D scoped restore + entry merge + regenerate":
                st = baselines.scoped_merge_regenerate(tree, fresh(), s["id"], parsers, world=world)
            elif m == "R-E per-action verified undo":
                st = baselines.per_action_verified(tree, fresh(), s["id"], world=world)
            elif m == "R-E+ per-action verified undo + regenerate":
                st = baselines.per_action_verified(tree, fresh(), s["id"], regen=True, world=world)
            elif m == RD_DAGGER:
                st = baselines.shadow_checked(tree, rd, rc, world.violations,
                                              lambda tr_: _copy_tree(tr_, scratch))
            else:
                opts = dict(MR[m])
                fb = rd if opts.pop("fallback", "R-C") == "R-D" else rc
                st = recover(tree, journal, s["id"], scratch, fallback=fb, spec=world.spec(), **opts)
            rows.append(measure(m, time.perf_counter() - t, st))
            if MR.get(m, {}).get("mode") == "minimal":
                replay(rows[-1], st)
        except Exception as exc:                      # recorded, never dropped
            rows.append(dict(common, method=m, skipped=0, error=1,
                             error_msg="%s: %s" % (type(exc).__name__, str(exc)[:200]),
                             error_trace=traceback.format_exc(limit=4)[-800:]))
    tree.restore(base)
    return rows


def compose(sessions: List[dict], sid: str) -> dict:
    """One long session made of several sessions' actions, in order (for the scaling series). Scripted
    other-writer actions ("after", coupled world and F6) of every part are kept, in part order, and run
    after the composite's last action (run_trial inserts them there); wsafety's F1-F5 have none."""
    out = dict(sessions[0], id=sid, family="+".join(s["family"] for s in sessions), variant="composite")
    out["actions"] = [a for s in sessions for a in s["actions"]]
    out["hot"] = sorted({h for s in sessions for h in s["hot"]})[:200]
    after = [a for s in sessions for a in s.get("after") or ()]
    if after or "after" in out:
        out["after"] = after
    return out
