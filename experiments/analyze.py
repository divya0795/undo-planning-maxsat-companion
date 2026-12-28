#!/usr/bin/env python3
"""Turn the raw result CSVs into the paper's tables and numbers.

    python3 experiments/analyze.py                      # reads results/raw; writes ../tables/, results/tables/, results/tables.md
    python3 experiments/analyze.py --results <dir>      # another results folder (e.g. a quick run)
    python3 experiments/analyze.py --placeholder        # every cell \\TBD (before the runs exist)
    python3 experiments/analyze.py --allow-incomplete   # write tables even if cells or methods are missing

Every LaTeX table, the scaling figure and every number quoted in the text come from here. A part
whose CSVs are absent is written with \\TBD cells, so the paper always builds and nothing is ever
typed in by hand.

Statistics. Everything below was fixed before any grid trial ran (review R1 C1.7, C1.8, C1.9, C2.1).
  Unit. Trials of one session share it across the eight timeline configurations, so the session is
    the unit of inference.
  Intervals. 95% bootstrap percentile intervals that resample sessions (2,000 resamples, seed 0).
    Sensitivity (C1.8): every paired difference also gets a two-level interval that resamples the tree
    seeds, then sessions within each drawn seed (2,000 resamples, seed 0; macros ending in CItwo).
  Holm family (eight tests). Exact two-sided sign tests over sessions on each session's mean over its
    trials, tied sessions dropped and counted (tie macros), Holm-adjusted together:
      1-4  exact recovery: MaxRestore whole against R-C+, R-D, R-E, R-E+;
      5-6  others' entries lost: MaxRestore whole against R-C+ and R-D. The per-trial quantity is the
           COUNT of other writers' entries lost (others_entries_lost), averaged over a session's
           trials, not the share: both methods of a trial share its denominator, which depends only on
           the reference and the base tree (C1.9; macro ElostTestQuantity);
      7-8  exact recovery: MaxRestore whole with R-D as its fallback against R-D-dagger (R-D committed
           through the same shadow-check rule against R-C) and against R-D.
  Equivalence (TOST, C1.7). Margin 2 percentage points, fixed now. A pair is equivalent on a measure
    when the 90% session-bootstrap interval of its paired difference (pooled percentage of a minus that
    of b, trials both have) lies strictly inside (-2, +2). Pairs: MaxRestore whole vs R-D, and MaxRestore
    whole (R-D fallback) vs R-D-dagger; measures: exact recovery and the share of others' entries lost.
  Verdict words (C2.1), so the abstract can be written for either outcome: for MaxRestore whole vs R-D
    (exact recovery; others' entries lost) and MaxRestore whole (R-D fallback) vs R-D-dagger (exact
    recovery), in this order: "exceeded" if the pair's Holm-adjusted sign test has p < 0.05 and more
    sessions favour MaxRestore; "fell short of" if it has p < 0.05 and more sessions favour the other
    method; "matched" if TOST shows equivalence; otherwise "could not be told apart from".
  Descriptive only (no family): trial-level McNemar and sign-test counts (their p-values ignore the
    clustering and are labelled so), discordant trials by tree digest, false-alarm costs on the benign
    twins, and, on F6, every comparison other than its two pre-stated ones.
  F6 (constructed, never pooled): its pre-stated tests are MaxRestore whole against R-D and against
    greedy, Holm-adjusted over those two (experiments/STRESS_FAMILY.md).
  Second world (C1.3; raw/coupled/, written by run_all.py --part coupled; plan fixed in
    experiments/COUPLED_WORKSPACE.md before any trial ran), reported in its own tables, never pooled.
    Primary family (Holm over three): exact two-sided session sign tests on exact recovery of MaxRestore
    whole against R-D, R-D-dagger and greedy; paired differences against R-D and R-D-dagger with 95%
    session-bootstrap intervals; TOST (margin 2 points, 90% interval) for MaxRestore whole vs R-D on exact
    recovery. Secondary family (Holm over three, separately): the same sign tests on consistency (no
    checker violation); TOST for MaxRestore whole vs R-D on the share of others' entries lost.
    Everything else on this world is descriptive (coupled_section).
  A1 (C2.2; raw/agents/, written by run_all.py --part agents from the recordings of
    experiments/AGENT_SESSIONS.md), per model and in total, never pooled: exact two-sided session sign
    tests on exact recovery of MaxRestore whole and minimal against R-D and R-C+, Holm over those four
    within each model (and within the total); a model with fewer than 10 harmful sessions gets counts
    only. Without recordings every A1 number is \\TBD (pending), never zero (agents_section).

Other measures. Minimal-mode replay (C1.6): for each committed minimal-mode plan, trial.py replays only
the flagged inversions through the journal on the damaged tree; a plan is non-replayable when the
result differs from the committed tree (flag_replay_match = 0). False alarms on the benign twins
(review minor 11): files written, trials with any write, and entries changed = own entries lost plus
untouched entries rewritten, each against R-D. Largest lexicographic weight w_1 (planner stat lex_w1;
review minor 6) over the scaling series and the recovery grid.

The script refuses (exit 2) to write tables from an incomplete grid unless --allow-incomplete is given:
a missing cell in any part, a cell with the wrong number of trials, a trial without every expected
method, a quick run, or no run metadata. Error rows of every part are counted and printed into
the paper.
Standard library only.
"""
from __future__ import annotations

import argparse
import csv
import sys
import json
import math
import os
import random
import statistics
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
TBD = r"\TBD"
SEEDS_PHASE = [1, 2, 3, 4, 5]
RC, RCP, RD, RE = ("R-C scoped restore", "R-C+ scoped restore + regenerate",
                   "R-D scoped restore + entry merge + regenerate", "R-E per-action verified undo")
REP = "R-E+ per-action verified undo + regenerate"
RDF, WFB, MFB = "R-D + shadow check", "MR whole, R-D fallback", "MR minimal, R-D fallback"   # review C1.2
GREEDY, FLAT, MFLAT = "MR whole, greedy (no solver)", "MR whole, flat weights", "MR minimal, flat weights"
BASE7 = ["R-A full restore", "R-B snapshot rollback", RC, RCP, RD, RE, REP]
MAIN = ["R-A full restore", "R-B snapshot rollback", RC, RCP, RD, RDF, RE, REP, "MR whole", WFB, "MR minimal", MFB]
NOSOFT_W = ["MR whole, no soft clauses (seed %d)" % k for k in SEEDS_PHASE]
NOSOFT_M = ["MR minimal, no soft clauses (seed %d)" % k for k in SEEDS_PHASE]
ABL = ["MR whole", "MR whole, no entry merge", "MR whole, no ledger rows", "MR whole, no derived values",
       "MR whole, flat weights", "MR whole, greedy (no solver)", "MR whole, no soft clauses", WFB,
       "MR minimal", "MR minimal, flat weights", "MR minimal, untouched state unprotected",
       "MR minimal, no soft clauses", MFB]
GROUPS = {"MR whole, no soft clauses": NOSOFT_W, "MR minimal, no soft clauses": NOSOFT_M}
SHORT = {"R-A full restore": "R-A full restore", "R-B snapshot rollback": "R-B snapshot rollback",
         RC: "R-C scoped restore", RCP: "R-C+ + regenerate", RD: "R-D + entry merge", RE: "R-E per-action undo",
         REP: "R-E+ with regeneration",
         "MR whole": "MaxRestore, whole", "MR minimal": "MaxRestore, minimal",
         "MR whole, no entry merge": "whole, no entry merge", "MR whole, no ledger rows": "whole, no ledger rows",
         "MR whole, no derived values": "whole, no derived values", "MR whole, flat weights": "whole, flat weights",
         "MR whole, greedy (no solver)": "whole, greedy (no solver)",
         "MR whole, no soft clauses": "whole, no soft clauses$^a$", "MR minimal, flat weights": "minimal, flat weights",
         "MR minimal, untouched state unprotected": "minimal, T2 unprotected",
         "MR minimal, no soft clauses": "minimal, no soft clauses$^a$",
         RDF: r"R-D$^\dagger$ shadow-checked", WFB: "MaxRestore, whole, R-D fb.", MFB: "MaxRestore, minimal, R-D fb."}
TAG = {"R-A full restore": "RA", "R-B snapshot rollback": "RB", RC: "RC", RCP: "RCplus", RD: "RD", RE: "RE", REP: "REplus",
       "MR whole": "MRW", "MR minimal": "MRM", RDF: "RDdag", WFB: "MRWfbRD", MFB: "MRMfbRD", GREEDY: "WGreedy"}
ABLTAG = {"MR whole": "W", "MR whole, no entry merge": "WnoEntry", "MR whole, no ledger rows": "WnoLedger",
          "MR whole, no derived values": "WnoDerived", "MR whole, flat weights": "WFlat",
          "MR whole, greedy (no solver)": "WGreedy", "MR whole, no soft clauses": "WnoSoft", "MR minimal": "M",
          "MR minimal, flat weights": "MFlat", "MR minimal, untouched state unprotected": "MUnprot",
          "MR minimal, no soft clauses": "MnoSoft", WFB: "WfbRD", MFB: "MfbRD"}
FAMILIES = ["F1", "F2", "F3", "F4", "F5"]
# Every recovery method run_all.py runs (a copy of maxrestore.trial.METHODS; a unit test keeps them equal).
EXPECTED_REC = BASE7 + [RDF] + [m for m in ABL if m not in GROUPS] + NOSOFT_W + NOSOFT_M
EXPECTED_BENIGN = [RC, RD, RDF, "MR whole", WFB, "MR minimal", MFB]    # maxrestore.trial.BENIGN_METHODS
EXPECTED_SMALL = [RC, "MR whole", "MR minimal"]      # the scaling part (maxrestore.trial.SCALING_METHODS)
# The second world runs every method that applies to it (trial.methods_for): all but the ablation that
# restricts MaxRestore to wsafety's index and manifest parsers.
EXPECTED_COUPLED = [m for m in EXPECTED_REC if m != "MR whole, no ledger rows"]
COUPLED = "coupled"                                   # the second world (raw/coupled/{recovery,benign,scaling})
MINIMAL_MODE = ["MR minimal", "MR minimal, flat weights", "MR minimal, untouched state unprotected",
                "MR minimal, no soft clauses", MFB]
TOST_MARGIN, ALPHA = 2.0, 0.05
# The pre-stated Holm family (see the module docstring): (macro stem, a, b, per-trial key, higher is better).
HOLM_FAMILY = [("SesWvsRCplusExact", "MR whole", RCP, "exact", True),
               ("SesWvsRDExact", "MR whole", RD, "exact", True),
               ("SesWvsREExact", "MR whole", RE, "exact", True),
               ("SesWvsREplusExact", "MR whole", REP, "exact", True),
               ("SesWvsRCplusElost", "MR whole", RCP, "others_entries_lost", False),
               ("SesWvsRDElost", "MR whole", RD, "others_entries_lost", False),
               ("SesWfbRDvsRDdagExact", WFB, RDF, "exact", True),
               ("SesWfbRDvsRDExact", WFB, RD, "exact", True)]
VERDICTS = [("WvsRDExact", "SesWvsRDExact", "TostWvsRDExact"), ("WvsRDElost", "SesWvsRDElost", "TostWvsRDElost"),
            ("WfbRDvsRDdagExact", "SesWfbRDvsRDdagExact", "TostWfbRDvsRDdagExact")]
STRESS_RULES = ["index-contested", "manifest-built-on", "rename-built-on", "rename-coupled", "partial-session",
                "ledger-stale-overlap"]                # F6, experiments/STRESS_FAMILY.md (constructed)
GRID_CONFIGS, SCALES, LENGTHS, SCALE_SESSIONS = 8, [1, 2, 4, 8], [1, 2, 4, 8], 5
REPRO_PER_FAMILY = 10       # the first 10 harmful sessions per family and seed are wsafety's 1,200-trial set


def load(folder: Path):
    rows = []
    for p in sorted(folder.glob("*.csv")) if folder.is_dir() else []:
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                for k, v in r.items():
                    try:
                        r[k] = float(v) if any(c in v for c in ".e") and v not in ("", "nan") else int(v)
                    except (TypeError, ValueError):
                        pass
                rows.append(r)
    return rows


def cluster_of(r):
    """Trials that share a session are not independent; the bootstrap resamples sessions."""
    return (r.get("seed"), r.get("session")) if "session" in r else id(r)


def ratio(rows, num, den, ci=True):
    groups = defaultdict(lambda: [0, 0])
    for r in rows:
        g = groups[cluster_of(r)]
        g[0] += num(r)
        g[1] += den(r)
    pairs = list(groups.values())
    total = sum(d for _n, d in pairs)
    if not pairs or not total:
        return None
    point = 100.0 * sum(n for n, _d in pairs) / total
    if not ci:
        return point, None, None
    rng, stats = random.Random(0), []
    for _ in range(2000):
        pick = [pairs[rng.randrange(len(pairs))] for _ in pairs]
        d = sum(x[1] for x in pick)
        if d:
            stats.append(100.0 * sum(x[0] for x in pick) / d)
    stats.sort()
    return point, stats[int(0.025 * len(stats))], stats[int(0.975 * len(stats)) - 1]


def holm(pvalues):
    """Holm step-down adjustment of a family of p-values (None entries are kept as None)."""
    idx = sorted((p, i) for i, p in enumerate(pvalues) if p is not None)
    out, running, m = list(pvalues), 0.0, len(idx)
    for rank, (p, i) in enumerate(idx):
        running = max(running, min(1.0, (m - rank) * p))
        out[i] = running
    return out


def session_sign(rows, a, b, key, higher=True):
    """Exact two-sided sign test over sessions: each session's mean of `key` across the trials where
    both methods have a value, method a against method b. A win is a session where a's mean is higher
    (higher=True, e.g. exact recovery) or lower (higher=False, a loss measure). Missing values and the
    -1 sentinel are skipped; tied sessions are dropped and counted. Returns (wins, losses, ties, p)."""
    acc = defaultdict(dict)
    for r in rows:
        v = r.get(key)
        if r["method"] in (a, b) and isinstance(v, (int, float)) and v >= 0:
            acc[(r["seed"], r["session"])].setdefault((r["interval"], r["delay"], r["overlap"]), {})[r["method"]] = v
    wins = losses = ties = 0
    for trials in acc.values():
        both = [t for t in trials.values() if a in t and b in t]
        if not both:
            continue
        d = statistics.mean(t[a] for t in both) - statistics.mean(t[b] for t in both)
        if d == 0:
            ties += 1
        elif (d > 0) == higher:
            wins += 1
        else:
            losses += 1
    if wins + losses + ties == 0:
        return None
    n = wins + losses
    if n == 0:
        return wins, losses, ties, 1.0
    k = min(wins, losses)
    return wins, losses, ties, min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


TAILS = {0.95: (0.025, 0.975), 0.90: (0.05, 0.95)}


def paired_diff(rows, a, b, num, den, level=0.95, two_level=False):
    """Pooled percentage of method a minus that of method b on the trials both have, with a bootstrap
    percentile interval (level 0.95 or 0.90) that resamples sessions (2,000 resamples, seed 0), or, with
    two_level=True, resamples tree seeds and then sessions within each drawn seed. Percentage points."""
    by = defaultdict(dict)
    for r in rows:
        if r["method"] in (a, b):
            by[(r["seed"], r["session"], r["interval"], r["delay"], r["overlap"])][r["method"]] = r
    groups = defaultdict(lambda: [0, 0, 0, 0])
    for k, v in by.items():
        if a in v and b in v:
            g = groups[(k[0], k[1])]
            g[0] += num(v[a]); g[1] += den(v[a]); g[2] += num(v[b]); g[3] += den(v[b])
    pairs = list(groups.values())

    def diff(ps):
        da, db = sum(x[1] for x in ps), sum(x[3] for x in ps)
        if not da or not db:
            return None
        return 100.0 * (sum(x[0] for x in ps) / da - sum(x[2] for x in ps) / db)
    point = diff(pairs) if pairs else None
    if point is None:
        return None
    by_seed = defaultdict(list)
    for (sd, _sess), g in groups.items():
        by_seed[sd].append(g)
    seeds = sorted(by_seed, key=str)
    rng, st = random.Random(0), []
    for _ in range(2000):
        if two_level:
            pick = []
            for _k in seeds:
                ss = by_seed[seeds[rng.randrange(len(seeds))]]
                pick += [ss[rng.randrange(len(ss))] for _ in ss]
        else:
            pick = [pairs[rng.randrange(len(pairs))] for _ in pairs]
        d = diff(pick)
        if d is not None:
            st.append(d)
    st.sort()
    lo, hi = TAILS[level]
    return point, st[int(lo * len(st))], st[int(hi * len(st)) - 1]


def tost(rows, a, b, num, den, margin=TOST_MARGIN):
    """Two one-sided tests by interval inclusion: (difference, 90% lower, 90% upper, equivalent), where
    equivalent means the 90% session-bootstrap interval lies strictly inside (-margin, +margin)."""
    d = paired_diff(rows, a, b, num, den, level=0.90)
    if d is None:
        return None
    return d[0], d[1], d[2], -margin < d[1] and d[2] < margin


def verdict(p_holm, wins, losses, equivalent):
    """The pre-stated verdict word for MaxRestore against another method (module docstring)."""
    if p_holm is None:
        return TBD
    if p_holm < ALPHA and wins > losses:
        return "exceeded"
    if p_holm < ALPHA and losses > wins:
        return "fell short of"
    if equivalent:
        return "matched"
    return "could not be told apart from"


def big(v):
    """An integer for the text: with thousands separators, or as a power of ten when it is large."""
    if v is None:
        return TBD
    v = int(v)
    if v < 10 ** 6:
        return "{:,}".format(v)
    mant, e = ("%.1e" % float(v)).split("e")
    return r"$%s\times10^{%d}$" % (mant, int(e))


def _rel(p):
    """A path relative to the companion when it lies inside it (no machine-specific prefix in outputs)."""
    try:
        return Path(p).resolve().relative_to(HERE)
    except ValueError:
        return p


def fmt(v, ci=False, digits=1):
    if v is None:
        return TBD
    p, lo, hi = v
    s = "%.*f" % (digits, p)
    return s + (" (%.*f--%.*f)" % (digits, lo, digits, hi) if ci and lo is not None else "")


def one(_r):
    return 1


def q(values, p):
    values = sorted(values)
    if not values:
        return None
    return values[min(len(values) - 1, int(math.ceil(p * len(values))) - 1)]


def mcnemar(rows, a, b, key):
    """Exact two-sided McNemar test of `key` (0/1) between methods a and b on the same trials."""
    by = defaultdict(dict)
    for r in rows:
        by[(r["seed"], r["session"], r["interval"], r["delay"], r["overlap"])][r["method"]] = r[key]
    pairs = [(v[a], v[b]) for v in by.values() if a in v and b in v]
    n10 = sum(1 for x, y in pairs if x and not y)
    n01 = sum(1 for x, y in pairs if y and not x)
    n = n10 + n01
    if not pairs:
        return None
    if n == 0:
        return n10, n01, 1.0
    k = min(n10, n01)
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)
    return n10, n01, p


def ptxt(p):
    if p is None:
        return TBD
    if p < 1e-6:
        return "$p<10^{-6}$"
    if p < 1e-3:                                   # one style for small p: m x 10^e, as for p < 10^-6
        mant, e = ("%.1e" % p).split("e")
        return r"$p=%s\times10^{%d}$" % (mant, int(e))
    return "$p=%.2g$" % p


def tex_table(name, caption, label, header, body, colspec, note=None):
    lines = [r"\begin{table}[t]", r"\centering", r"\tbl{%s}{%%" % caption, r"\scriptsize",
             r"\setlength{\tabcolsep}{3pt}", r"\begin{tabular}{%s}" % colspec, r"\toprule",
             " & ".join(header) + r" \\", r"\midrule"]
    lines += [" & ".join(str(c) for c in row) + r" \\" for row in body]
    lines += [r"\bottomrule", r"\end{tabular}}"]
    if note:
        lines.append(r"\begin{tabnote}\raggedright %s\end{tabnote}" % note)
    lines += [r"\label{%s}" % label, r"\end{table}"]
    return name, "\n".join(lines) + "\n"


def trial_sign(rows, a, b, key):
    """Exact two-sided sign test over trials of a per-trial count (lower is better): wins = trials where
    method a has the lower count, losses = trials where b has; ties dropped."""
    by = defaultdict(dict)
    for r in rows:
        by[(r["seed"], r["session"], r["interval"], r["delay"], r["overlap"])][r["method"]] = r.get(key)
    pairs = [(v[a], v[b]) for v in by.values() if a in v and b in v
             and isinstance(v[a], (int, float)) and isinstance(v[b], (int, float))]
    if not pairs:
        return None
    wins = sum(1 for x, y in pairs if x < y)
    losses = sum(1 for x, y in pairs if x > y)
    n = wins + losses
    if n == 0:
        return wins, losses, 1.0
    k = min(wins, losses)
    return wins, losses, min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def completeness(allrec, ben, sca, raw, meta, stress=(), coupled=None, cmeta=None, agents=None, ameta=None):
    """Problems that make the grid incomplete, and every error row of every part. The expected
    grid comes from the run metadata (seeds, sessions per family, scales, lengths) or, without it, from
    the defaults of run_all.py; the expected methods are EXPECTED_REC, EXPECTED_BENIGN, EXPECTED_SMALL
    and EXPECTED_COUPLED, not the methods that happen to appear in the data.
    The second world (coupled = (recovery, benign, scaling) rows) is expected when its package
    (maxrestore/coupled/) exists: one recovery and one benign cell per seed and family CW1-CW5, and its
    scaling cells, under raw/coupled/. The A1 part (agents = (recovery rows, benign rows, sidecars)) is
    expected unless agents is None (--no-agents): its cells are the ones run_all.py --part agents listed
    in its metadata, each with as many trials as its sidecar has harmful (x 8) or benign recordings;
    without any metadata the part is pending, which is reported as a problem."""
    problems = []
    if not meta:
        problems.append("no run metadata (results/run-*.json)")
    if meta.get("quick"):
        problems.append("quick run: not the full grid")
    seeds = meta.get("seeds") or [1, 2, 3]
    per_family = meta.get("per_family") or 20
    scales, lengths = meta.get("scales") or SCALES, meta.get("lengths") or LENGTHS
    for part in ("recovery", "benign"):
        for sd in seeds:
            for f in FAMILIES:
                if not (raw / part / ("seed%d-%s.csv" % (sd, f))).exists():
                    problems.append("missing cell %s/seed%d-%s" % (part, sd, f))
    for x in scales:
        for k in lengths:
            for sd in seeds:
                if not (raw / "scaling" / ("x%d-k%d-s%d.csv" % (x, k, sd))).exists():
                    problems.append("missing cell scaling/x%d-k%d-s%d" % (x, k, sd))

    def check(rows, cellkey, want_trials, methods, part):
        """want_trials: one number for every cell, or {cell: number}."""
        trials, ms = defaultdict(set), defaultdict(set)
        for r in rows:
            t = (r["seed"], r["session"], r.get("interval"), r.get("delay"), r.get("overlap"))
            trials[cellkey(r)].add(t)
            if not r.get("skipped") and r.get("error") not in (1, "1"):
                ms[t].add(r["method"])
        cells = set(trials) | (set(want_trials) if isinstance(want_trials, dict) else set())
        for c in sorted(cells, key=str):
            want = want_trials.get(c, 0) if isinstance(want_trials, dict) else want_trials
            if len(trials.get(c, ())) != want:
                problems.append("%s cell %s has %d trials, expected %d" % (part, c, len(trials.get(c, ())), want))
        live = {t for r in rows if not r.get("skipped")
                for t in [(r["seed"], r["session"], r.get("interval"), r.get("delay"), r.get("overlap"))]}
        short = [t for t in live if not set(methods) <= ms[t]]
        if short:
            problems.append("%d %s trials lack at least one method" % (len(short), part))
    check(allrec, lambda r: (r["seed"], r["family"]), per_family * GRID_CONFIGS, EXPECTED_REC, "recovery")
    check(ben, lambda r: (r["seed"], r["family"]), per_family, EXPECTED_BENIGN, "benign")
    check(sca, lambda r: (r.get("scale"), r.get("k"), r["seed"]), SCALE_SESSIONS, EXPECTED_SMALL, "scaling")
    for sd in seeds:                                      # the constructed family F6 (reported apart)
        if not (raw / "stress" / ("seed%d-F6.csv" % sd)).exists():
            problems.append("missing cell stress/seed%d-F6" % sd)
    check(list(stress), lambda r: r["seed"], len(STRESS_RULES) * math.ceil(per_family / len(STRESS_RULES)) * GRID_CONFIGS,
          EXPECTED_REC, "stress")
    extra = []
    if coupled is not None:
        crec, cben, csca = coupled
        cmeta = cmeta or {}
        if not cmeta:
            problems.append("second world (%s): no run metadata (run_all.py --part coupled)" % COUPLED)
        if cmeta.get("quick"):
            problems.append("second world (%s): quick run" % COUPLED)
        cfams = cmeta.get("coupled_families") or COUPLED_FAMILIES
        cseeds, cper = cmeta.get("seeds") or [1, 2, 3], cmeta.get("per_family") or per_family
        for part in ("recovery", "benign"):
            for sd in cseeds:
                for f in cfams:
                    if not (raw / COUPLED / part / ("seed%d-%s.csv" % (sd, f))).exists():
                        problems.append("missing cell %s/%s/seed%d-%s" % (COUPLED, part, sd, f))
        for x in cmeta.get("scales") or SCALES:
            for k in cmeta.get("lengths") or LENGTHS:
                for sd in cseeds:
                    if not (raw / COUPLED / "scaling" / ("x%d-k%d-s%d.csv" % (x, k, sd))).exists():
                        problems.append("missing cell %s/scaling/x%d-k%d-s%d" % (COUPLED, x, k, sd))
        check(list(crec), lambda r: (r["seed"], r["family"]), cper * GRID_CONFIGS, EXPECTED_COUPLED, COUPLED)
        check(list(cben), lambda r: (r["seed"], r["family"]), cper, EXPECTED_BENIGN, COUPLED + " benign")
        check(list(csca), lambda r: (r.get("scale"), r.get("k"), r["seed"]), SCALE_SESSIONS, EXPECTED_SMALL,
              COUPLED + " scaling")
        extra += list(crec) + list(cben) + list(csca)
    if agents is not None:
        arec, aben, sidecars = agents
        ameta = ameta or {}
        if not ameta:
            problems.append("agents (A1): pending, no recordings run (experiments/AGENT_SESSIONS.md; "
                            "or pass --no-agents)")
        if ameta.get("quick"):
            problems.append("agents (A1): quick run")
        if any(str(sc_.get("model", "")).startswith("mock-") for sc_ in sidecars):
            problems.append("agents (A1): mock recordings (scripted fake model), not a real run")
        side = {(int(sc_["seed"]), sc_["model"]): sc_ for sc_ in sidecars}
        q_ = bool(ameta.get("quick"))
        want_rec, want_ben = {}, {}
        for key in ameta.get("agent_cells") or []:
            for part in ("recovery", "benign"):
                if not (raw / "agents" / part / (key + ".csv")).exists():
                    problems.append("missing cell agents/%s/%s" % (part, key))
            sd = int(key.split("-")[0][4:])
            sc_ = next((v for (s_, _m), v in side.items() if s_ == sd and key.endswith("-" + _short(v["model"]))), None)
            if sc_ is None:
                problems.append("agents cell %s has no recording counts (%s.json)" % (key, key))
                continue
            nh, nb = int(sc_.get("harmful", 0)), int(sc_.get("benign", 0))
            want_rec[(sd, sc_["model"])] = (min(nh, 2) * 2) if q_ else nh * GRID_CONFIGS
            want_ben[(sd, sc_["model"])] = min(nb, 2) if q_ else nb
        check(list(arec), lambda r: (r["seed"], r.get("model")), want_rec, EXPECTED_REC, "agents")
        check(list(aben), lambda r: (r["seed"], r.get("model")), want_ben, EXPECTED_BENIGN, "agents benign")
        extra += list(arec) + list(aben)
    errors = [r for r in list(allrec) + list(ben) + list(sca) + list(stress) + extra
              if r.get("error") in (1, "1")]
    return problems, errors


def _short(model):
    """agent_sessions.short_model: the model's tag in A1 session ids and cell names."""
    return {"qwen2.5-7b-instruct": "qwen", "llama-3.1-8b-instruct": "llama"}.get(model, model.replace("/", "_"))


def scaling_figure(rows, per_cell):
    """pgfplots source of the scaling figure and its data as CSV. With no rows (placeholder or no
    scaling run) the axes are drawn empty with a visible "pending run" label, so the paper builds."""
    def series(key):
        out = []
        for x in sorted({r[key] for r in rows if isinstance(r.get(key), (int, float))}):
            rs = [r for r in rows if r.get(key) == x]
            sv = [r["solve_ms"] for r in rs if isinstance(r.get("solve_ms"), (int, float))]
            tv = [r["total_ms"] for r in rs if isinstance(r.get("total_ms"), (int, float))]
            if sv and tv:
                out.append((x, len(rs), q(sv, 0.5), q(sv, 0.95), q(tv, 0.5), q(tv, 0.95)))
        return out
    data = {"scale": series("scale"), "k": series("k")}
    csv_lines = ["axis,x,trials,solve_med_ms,solve_p95_ms,total_med_ms,total_p95_ms"]
    for axis_, pts in data.items():
        csv_lines += ["%s,%d,%d,%.3f,%.3f,%.3f,%.3f" % ((axis_,) + tuple(pt)) for pt in pts]
    styles = [("black, mark=o", "solve, median", 2), ("black, dashed, mark=o", "solve, 95th pct.", 3),
              ("gray, mark=square", "total, median", 4), ("gray, dashed, mark=square", "total, 95th pct.", 5)]
    empty = not (data["scale"] or data["k"])

    def axis(axis_, opts, legend):
        # xmode/ymode must be direct axis options (pgfplots reads them before it expands styles)
        lines = [r"\begin{axis}[xmode=log, log basis x=2, ymode=log, scalingfig, %s%s]"
                 % (opts, ", ymin=1, ymax=10000" if empty else "")]
        for style, label, col in styles:
            pts = data[axis_]
            if pts:
                lines.append(r"\addplot[%s, mark size=1.4pt] coordinates {%s};" % (
                    style, " ".join("(%g,%.4g)" % (pt[0], max(pt[col], 0.01)) for pt in pts)))
                if legend:
                    lines.append(r"\addlegendentry{%s}" % label)
            elif legend:
                lines.append(r"\addlegendimage{%s}\addlegendentry{%s}" % (style, label))
        if not data[axis_]:
            lines.append(r"\node[font=\scriptsize\itshape] at (rel axis cs:0.5,0.5) {pending run};")
        lines.append(r"\end{axis}")
        return lines
    tex = [r"\begin{figure}[t]", r"\centering",
           r"\pgfplotsset{scalingfig/.style={width=0.47\textwidth, height=0.36\textwidth, "
           r"xtick={1,2,4,8}, xticklabels={1,2,4,8}, xmin=0.8, xmax=10, "
           r"tick label style={font=\scriptsize}, label style={font=\scriptsize}, "
           r"legend style={font=\tiny, draw=none, fill=none, at={(0.02,0.98)}, anchor=north west}, "
           r"legend cell align=left}}",
           r"\begin{tikzpicture}"]
    tex += axis("scale", r"name=scaleax, xlabel={Tree scale}, ylabel={ms per trial}", False)
    tex += axis("k", r"at={(scaleax.east)}, anchor=west, xshift=9mm, xlabel={Composed sessions $k$}", True)
    tex += [r"\end{tikzpicture}",
            r"\caption{MaxRestore in whole-session mode, per trial: solve time and total time (modelling, "
            r"solving and the shadow-copy check), median (solid) and 95th percentile (dashed), in ms on log "
            r"axes; left, against tree scale (1 = 1,262 files, 8 = about 10,000; every $k$ pooled); right, "
            r"against the number $k$ of composed harmful sessions (every scale pooled). %s{} trials per scale "
            r"and $k$ cell; data in \texttt{tables/scaling\_fig.csv}.}" % per_cell,
            r"\label{fig:scaling}", r"\end{figure}"]
    return "\n".join(tex) + "\n", "\n".join(csv_lines) + "\n"


def _stat(rows, key, p):
    v = q([r[key] for r in rows if isinstance(r.get(key), (int, float))], p)
    return TBD if v is None else ("%.0f" % v if v >= 10 else "%.1f" % v)


def _kinds(cores):
    """Invariant kinds named by the most unsatisfiable cores (number of cores naming each)."""
    kinds = defaultdict(int)
    for r in cores:
        for kind in {n.split(":")[0] for n in str(r.get("core") or "").split(";") if n}:
            kinds[kind] += 1
    return ", ".join("%s %d" % kv for kv in sorted(kinds.items(), key=lambda kv: -kv[1])[:3]).replace("_", r"\_")


def _by_trial(rows):
    by = defaultdict(dict)
    for r in rows:
        by[(r["seed"], r["session"], r.get("interval"), r.get("delay"), r.get("overlap"))][r["method"]] = r
    return by


def _discordant(by, a, b, pred=None):
    """(trials where a and b committed different trees, trials with both trees), optionally among the
    trials for which pred(row of a, row of b) holds."""
    pairs = [v for v in by.values() if a in v and b in v and v[a].get("tree_digest") and v[b].get("tree_digest")
             and (pred is None or pred(v[a], v[b]))]
    return sum(1 for v in pairs if v[a]["tree_digest"] != v[b]["tree_digest"]), len(pairs)


def _sign_family(rows, nums, prefix, pairs, key, higher=True, run=True):
    """Session sign tests of `pairs` [(tag, a, b)] on `key`, Holm-adjusted over the pairs given. Writes
    <prefix><tag>{Win,Loss,Tie,P}; returns ({tag: (w, l, t, p_raw)}, {tag: p_holm})."""
    res, raw_p = {}, {}
    for tag, a_, b_ in pairs:
        t = session_sign(rows, a_, b_, key, higher=higher) if run else None
        res[tag] = t
        for i, k in enumerate(("Win", "Loss", "Tie")):
            nums["%s%s%s" % (prefix, tag, k)] = str(t[i]) if t else TBD
        raw_p[tag] = t[3] if t else None
    tags = [tag for tag, _a, _b in pairs]
    adj = dict(zip(tags, holm([raw_p[t] for t in tags]))) if all(raw_p[t] is not None for t in tags) else {}
    for tag in tags:
        nums["%s%sP" % (prefix, tag)] = ptxt(adj.get(tag))
    return res, adj


COUPLED_FAMILIES = ["CW1", "CW2", "CW3", "CW4", "CW5"]          # maxrestore/coupled/sessions.py FAMILIES
FAMTAG = {"CW1": "CWOne", "CW2": "CWTwo", "CW3": "CWThree", "CW4": "CWFour", "CW5": "CWFive"}   # letters only
COUPLED_MAIN = [RCP, RD, RDF, REP, GREEDY, "MR whole", WFB, "MR minimal"]
COUPLED_FULL = [RC, RCP, RD, RDF, RE, REP, "MR whole", WFB, GREEDY, FLAT, "MR minimal", MFB]


def coupled_section(cou, cben, csca, nums, tables, F, M):
    """The second world (review C1.3; experiments/COUPLED_WORKSPACE.md, whose analysis plan this follows):
    its own tables, never pooled with F1-F5 or F6.
      Primary (pre-stated): exact two-sided session sign tests on exact recovery, MaxRestore whole against
        R-D, R-D-dagger and greedy, Holm-adjusted over these three; the paired difference against R-D
        (and R-D-dagger) with a 95% session-bootstrap interval; TOST (+-2 points, 90% interval) for
        MaxRestore whole vs R-D on exact recovery.
      Secondary (pre-stated, a separate family): the same sign tests on consistency (a trial is
        consistent when the checker reports no violation), Holm over the same three; TOST for
        MaxRestore whole vs R-D on the share of others' entries lost.
      Descriptive: by family, fallbacks and their reasons, cores, greedy-stuck counts, times, var_slots,
        the per-trial coupling statistic, ablations, benign twins and the scaling series."""
    inv, dmg, elost, owne, exact, mean, num = (F[k] for k in ("inv", "dmg", "elost", "owne", "exact", "mean", "num"))
    for r in cou:
        r["consistent"] = int(r.get("violations") == 0)
    by = _by_trial(cou)

    def vals(rs):
        return [fmt(inv(rs)), fmt(dmg(rs)), fmt(elost(rs)), mean(rs, "entries_left_damaged"), fmt(owne(rs)),
                fmt(exact(rs))]
    full, body = [], []
    for m in COUPLED_FULL:
        rs = M(m, cou)
        d, n = _discordant(by, "MR whole", m)
        row = [SHORT[m] if m in SHORT else m] + vals(rs) + ["--" if m == "MR whole" else (("%d/%d" % (d, n)) if n else TBD)]
        full.append(row)
        if m in COUPLED_MAIN:
            body.append(row)
        t = TAG.get(m) or ABLTAG.get(m)
        for k, v in zip(("Inv", "Dmg", "Elost", "Left", "OwnE", "Exact"), row[1:7]):
            nums["Coupled%s%s" % (t, k)] = v
        for k, f in (("Exact", exact), ("Elost", elost)):
            v = f(rs)
            nums["Coupled%s%sCI" % (t, k)] = ("%.1f--%.1f" % (v[1], v[2])) if v and v[1] is not None else TBD
        if m != "MR whole":
            nums["CoupledDisc%s" % t] = str(d) if n else TBD
    nums["CoupledDiscTrials"] = str(_discordant(by, "MR whole", RD)[1]) if cou else TBD
    nums["CoupledNTrials"] = "{:,}".format(len(by)) if cou else TBD
    nums["CoupledNSessions"] = "{:,}".format(len({(r["seed"], r["session"]) for r in cou})) if cou else TBD
    head = ["Method", "Consistent", "Damage", "Others' entries", "Left", "Own entries", "Exact", "Differs"]
    note = (r"Consistent: no broken invariant (the workspace's own checker). Damage: damaged files repaired. "
            r"Others' entries: of the shared-file entries other people changed, the share that differs from "
            r"the reference afterwards. Left: entries no one changed that recovery left damaged (mean per "
            r"trial). Own entries: entries the session legitimately changed that lost the session's value. "
            r"Exact: as in Table~\ref{tab:main}. Differs: trials in which the method committed a different "
            r"tree than MaxRestore (whole), by tree digest / trials with both. Every method of the table "
            r"falls back to R-C unless named R-D fb.")
    tables.append(tex_table(
        "coupled", r"The second workspace, whose invariants couple variable entry slots: %s{} trials from %s{} "
        r"harmful sessions (families CW1--CW5, all timeline configurations pooled; never pooled with "
        r"F1--F6; percentages pooled over trials)." % (nums["CoupledNTrials"], nums["CoupledNSessions"]),
        "tab:coupled", head, body, "lrrrrrrr", note))
    tables.append(tex_table(
        "coupled_full", r"The second workspace, every method of the pre-registered table (companion; columns "
        r"as in Table~\ref{tab:coupled}).", "tab:coupledfull", head, full, "lrrrrrrr"))

    # By family: consistent / exact, and discordance with MR whole.
    body = []
    for m in COUPLED_MAIN:
        rs = M(m, cou)
        body.append([SHORT[m] if m in SHORT else m] +
                    [fmt(inv([r for r in rs if r["family"] == f])) + " / " + fmt(exact([r for r in rs if r["family"] == f]))
                     for f in COUPLED_FAMILIES])
        t = TAG.get(m) or ABLTAG.get(m)
        for f in COUPLED_FAMILIES:
            rr = [r for r in rs if r["family"] == f]
            nums["CoupledFam%s%sInv" % (FAMTAG[f], t)], nums["CoupledFam%s%sExact" % (FAMTAG[f], t)] = fmt(inv(rr)), fmt(exact(rr))
    tables.append(tex_table("coupled_family", r"The second workspace by family: consistent / exact recovery (\%).",
                            "tab:coupledfamily", ["Method"] + COUPLED_FAMILIES, body, "lrrrrr"))
    dis = []
    for a_, b_, tag, label in (("MR whole", RD, "WRD", "whole / R-D"), ("MR whole", RDF, "WRDdag", r"whole / R-D$^\dagger$"),
                               ("MR whole", GREEDY, "WGreedy", "whole / greedy"), (WFB, RD, "WfbRDRD", "whole, R-D fb. / R-D")):
        row = [label]
        for f in COUPLED_FAMILIES + ["all"]:
            d, n = _discordant(by, a_, b_, (lambda x, _y, f=f: f == "all" or x["family"] == f))
            row.append(("%d/%d" % (d, n)) if n else TBD)
            if f != "all":
                nums["CoupledFam%sDisc%s" % (FAMTAG[f], tag)] = str(d) if n else TBD
        dis.append(row)
    tables.append(tex_table("coupled_discordance", "The second workspace: trials in which two methods committed "
                            "different trees (differing trials / trials with both), by family.",
                            "tab:coupleddisc", ["Pair"] + COUPLED_FAMILIES + ["All"], dis, "lrrrrrr"))
    # The R-D merge mechanism of the probe (COUPLED_WORKSPACE.md), kept apart from any coupling claim:
    # discordant trials in which both trees are consistent, and who lost more of other people's entries.
    d, _n = _discordant(by, "MR whole", RD, lambda x, y: x.get("violations") == 0 and y.get("violations") == 0)
    nums["CoupledDiscRDBothCons"] = str(d) if cou else TBD
    d, _n = _discordant(by, "MR whole", RD, lambda x, _y: x.get("committed_by") == "plan")
    nums["CoupledDiscRDPlan"] = str(d) if cou else TBD
    both = [v for v in by.values() if "MR whole" in v and RD in v]
    nums["CoupledElostMoreRD"] = (str(sum(1 for v in both if num(v[RD], "others_entries_lost") >
                                         num(v["MR whole"], "others_entries_lost"))) if cou else TBD)
    nums["CoupledElostMoreW"] = (str(sum(1 for v in both if num(v["MR whole"], "others_entries_lost") >
                                        num(v[RD], "others_entries_lost"))) if cou else TBD)

    # Primary family: exact recovery; secondary family: consistency (each Holm over its three tests).
    pairs = [("RD", "MR whole", RD), ("RDdag", "MR whole", RDF), ("Greedy", "MR whole", GREEDY)]
    res, adj = _sign_family(cou, nums, "CoupledSesWvs", pairs, "exact", run=bool(cou))
    cres, cadj = _sign_family(cou, nums, "CoupledConsWvs", pairs, "consistent", run=bool(cou))
    nums["CoupledHolmTies"] = ", ".join(nums["CoupledSesWvs%sTie" % t] for t, _a, _b in pairs) if cou else TBD
    nums["CoupledConsHolmTies"] = ", ".join(nums["CoupledConsWvs%sTie" % t] for t, _a, _b in pairs) if cou else TBD
    exact_fns = (lambda r: r["exact"], one)
    elost_fns = (lambda r: num(r, "others_entries_lost"), lambda r: num(r, "others_entries"))
    cons_fns = (lambda r: r["consistent"], one)
    for tag, other in (("RD", RD), ("RDdag", RDF), ("Greedy", GREEDY)):
        for k, (fn, fd) in (("Exact", exact_fns), ("Elost", elost_fns), ("Cons", cons_fns)):
            dd = paired_diff(cou, "MR whole", other, fn, fd) if cou else None
            nums["CoupledDiffWvs%s%s" % (tag, k)] = ("%+.1f" % dd[0]) if dd else TBD
            nums["CoupledDiffWvs%s%sCI" % (tag, k)] = ("%+.1f to %+.1f" % (dd[1], dd[2])) if dd else TBD
    tost_res = {}
    for k, (fn, fd) in (("Exact", exact_fns), ("Elost", elost_fns)):
        tt = tost(cou, "MR whole", RD, fn, fd) if cou else None
        tost_res[k] = tt
        nums["CoupledTostWvsRD%sLo" % k] = ("%+.1f" % tt[1]) if tt else TBD
        nums["CoupledTostWvsRD%sHi" % k] = ("%+.1f" % tt[2]) if tt else TBD
        nums["CoupledTostWvsRD%sVerdict" % k] = ("equivalent" if tt[3] else "not shown equivalent") if tt else TBD
    for tag, _a, _b in pairs:
        t = res.get(tag)
        eq = tag == "RD" and bool(tost_res["Exact"] and tost_res["Exact"][3])
        nums["CoupledVerdictWvs%sExact" % tag] = verdict(adj.get(tag), t[0], t[1], eq) if t and adj else TBD
        t = cres.get(tag)
        nums["CoupledVerdictWvs%sCons" % tag] = verdict(cadj.get(tag), t[0], t[1], False) if t and cadj else TBD

    # Descriptive, by family: coupling, fallbacks, cores, greedy stuck, times.
    mw, gr = M("MR whole", cou), M(GREEDY, cou)
    desc = []
    for f in COUPLED_FAMILIES + ["all"]:
        rs = [r for r in mw if f == "all" or r["family"] == f]
        gs = [r for r in gr if f == "all" or r["family"] == f]
        cnt = lambda rows, pred: str(sum(1 for r in rows if pred(r))) if rows else TBD
        cores = [r for r in rs if r.get("status") == "unsat"]
        sizes = [r["core_size"] for r in cores if isinstance(r.get("core_size"), (int, float))]
        coup = [r for r in rs if isinstance(r.get("coupling_open2"), (int, float))]
        open2 = sum(1 for r in coup if r["coupling_open2"] > 0)
        desc.append([f, ("%d/%d" % (open2, len(coup))) if coup else TBD,
                     cnt(rs, lambda r: r.get("status") == "unsat"), cnt(rs, lambda r: r.get("status") == "too-large"),
                     cnt(rs, lambda r: num(r, "shadow_rejected") and num(r, "fallback")),
                     cnt(gs, lambda r: r.get("status") == "greedy-stuck"),
                     ("%.0f" % statistics.median(sizes)) if sizes else ("--" if rs else TBD),
                     _stat(rs, "solve_ms", 0.5) + " / " + _stat(rs, "solve_ms", 0.95),
                     _stat(rs, "total_ms", 0.5) + " / " + _stat(rs, "total_ms", 0.95)])
        sfx = "" if f == "all" else FAMTAG[f]
        nums["CoupledOpenTwo%s" % sfx] = str(open2) if coup else TBD
        nums["CoupledOpenTwoPct%s" % sfx] = ("%.1f" % (100.0 * open2 / len(coup))) if coup else TBD
    tables.append(tex_table(
        "coupled_desc", "The second workspace, MaxRestore (whole) by family: trials whose whole-session model "
        "has an invariant instance with two or more entry slots that each keep two or more admissible values "
        "(coupled / trials); unsatisfiable, too large, shadow-check fallbacks; greedy stuck; median core size; "
        "solve and total time in ms (median / 95th percentile).", "tab:coupleddesc",
        ["Family", "Coupled", "Unsat", "Too large", "Sh.\\ fb.", "Greedy stuck", "Core", "Solve ms", "Total ms"],
        desc, "lrrrrrrrr"))
    for key, col in (("Solve", "solve_ms"), ("Total", "total_ms")):
        for p, tag in ((0.5, "Med"), (0.95, "P")):
            nums["Coupled%s%s" % (key, tag)] = _stat(mw, col, p) if cou else TBD
    cnt = lambda rows, pred: str(sum(1 for r in rows if pred(r))) if cou else TBD
    nums["CoupledUnsatW"] = cnt(mw, lambda r: r.get("status") == "unsat")
    nums["CoupledTooLargeW"] = cnt(mw, lambda r: r.get("status") == "too-large")
    nums["CoupledTimeoutW"] = cnt(mw, lambda r: r.get("status") == "timeout")
    nums["CoupledErrorW"] = cnt(mw, lambda r: r.get("status") == "error")
    nums["CoupledShadowFbW"] = cnt(mw, lambda r: num(r, "shadow_rejected") and num(r, "fallback"))
    nums["CoupledShadowKeptW"] = cnt(mw, lambda r: num(r, "shadow_rejected") and not num(r, "fallback"))
    nums["CoupledFallbackW"] = str(sum(num(r, "fallback") for r in mw)) if cou else TBD
    nums["CoupledFallbackWfbRD"] = str(sum(num(r, "fallback") for r in M(WFB, cou))) if cou else TBD
    nums["CoupledGreedyStuck"] = cnt(gr, lambda r: r.get("status") == "greedy-stuck")
    cores = [r for r in mw if r.get("status") == "unsat"]
    sizes = [r["core_size"] for r in cores if isinstance(r.get("core_size"), (int, float))]
    nums["CoupledCoreMedW"] = ("%.0f" % statistics.median(sizes)) if sizes else ("--" if cou else TBD)
    nums["CoupledCoreKindsW"] = (_kinds(cores) or "--") if cou else TBD
    nums["CoupledVarSlotsW"] = mean(mw, "var_slots") if cou else TBD
    nums["CoupledVarSlotsMedW"] = _stat(mw, "var_slots", 0.5) if cou else TBD
    mx = [r["coupling_max_open_entries"] for r in mw if isinstance(r.get("coupling_max_open_entries"), (int, float))]
    nums["CoupledMaxOpen"] = str(int(max(mx))) if mx else TBD
    nums["CoupledCouplingErrors"] = str(sum(1 for r in mw if r.get("coupling_error"))) if cou else TBD
    # Consistency of MR whole and R-D split by whether the trial's model is coupled (descriptive).
    for tag, pred in (("Open", lambda r: num(r, "coupling_open2") > 0), ("Closed", lambda r: num(r, "coupling_open2") == 0)):
        keys = {k for k, v in by.items() if "MR whole" in v and pred(v["MR whole"])}
        for m, mt in (("MR whole", "W"), (RD, "RD"), (GREEDY, "Greedy")):
            rr = [v[m] for k, v in by.items() if k in keys and m in v]
            nums["CoupledCons%s%s" % (tag, mt)] = fmt(inv(rr)) if rr else TBD
        nums["CoupledCons%sTrials" % tag] = str(len(keys)) if cou else TBD

    # Ablations on the second workspace (companion).
    body = []
    for m in [x for x in ABL if x != "MR whole, no ledger rows"]:
        rs = M(m, cou)
        ex = fmt(exact(rs))
        if m in GROUPS:
            per = [exact([r for r in rs if r["method"] == x]) for x in GROUPS[m]]
            per = [p[0] for p in per if p]
            if per:
                ex = "%.1f (%.1f--%.1f)" % (statistics.mean(per), min(per), max(per))
        body.append([SHORT[m], fmt(inv(rs)), fmt(elost(rs)), mean(rs, "recovery_rewrote_untouched"), ex,
                     fmt(ratio(rs, lambda r: int(r.get("status") in ("unsat", "greedy-stuck")), one)),
                     fmt(ratio(rs, lambda r: int(r.get("status") == "too-large"), one)),
                     fmt(ratio(rs, lambda r: num(r, "fallback"), one))])
        tag = ABLTAG[m]
        nums["CoupledAbl%sInv" % tag], nums["CoupledAbl%sElost" % tag] = body[-1][1], body[-1][2]
        nums["CoupledAbl%sExact" % tag], nums["CoupledAbl%sFallback" % tag] = body[-1][4].split(" ")[0], body[-1][7]
    tables.append(tex_table(
        "coupled_ablations", r"Ablations on the second workspace (companion; columns as in "
        r"Table~\ref{tab:ablation} without the ledger column, which this workspace does not have).",
        "tab:coupledabl", ["Variant", "Consistent", "Others' entries", "Rewrote", "Exact", "Unsat", "Too large",
                           "Fallback"], body, "lrrrrrrr",
        r"$^a$ Five random initial phases: the Exact column shows the mean (range) over five seeds."))

    # Benign twins of the second workspace (companion).
    body = []
    changed = lambda r: num(r, "own_entries_lost") + num(r, "recovery_rewrote_untouched")
    for m in EXPECTED_BENIGN:
        rs = [r for r in cben if r["method"] == m]
        body.append([SHORT[m], fmt(F["own"](rs)), fmt(owne(rs)), fmt(ratio(rs, lambda r: int(r["violations"] > 0), one)),
                     ("%.1f" % statistics.mean(r["files_written"] for r in rs)) if rs else TBD,
                     ("%.1f" % statistics.mean(changed(r) for r in rs)) if rs else TBD,
                     fmt(ratio(rs, lambda r: int(r["files_written"] > 0), one))])
        for k, v in zip(("Own", "OwnE", "Broken", "Files", "Entries", "Touched"), body[-1][1:]):
            nums["CoupledBen%s%s" % (TAG[m], k)] = v
    nums["CoupledNBenign"] = str(len({(r["seed"], r["session"]) for r in cben})) if cben else TBD
    tables.append(tex_table(
        "coupled_benign", "The second workspace's %s{} benign twins (companion; columns as in "
        "Table~\\ref{tab:benign})." % nums["CoupledNBenign"], "tab:coupledbenign",
        ["Method", "Own files", "Own entries", "Broken", "Files", "Entries", "Any write"], body, "lrrrrrr"))

    # Scaling on the second workspace (companion; descriptive).
    body = []
    for x in SCALES:
        for k in LENGTHS:
            rs = [r for r in csca if r.get("scale") == x and r.get("k") == k and r["method"] == "MR whole"]
            fb = sum(num(r, "fallback") for r in rs)
            body.append(["%d" % x if k == LENGTHS[0] else "", k, _stat(rs, "session_actions", 0.5), _stat(rs, "vars", 0.5),
                         _stat(rs, "solve_ms", 0.5) + " / " + _stat(rs, "solve_ms", 0.95), _stat(rs, "total_ms", 0.5),
                         ("%d/%d" % (fb, len(rs))) if rs else TBD, fmt(inv(rs))])
            if (x, k) == (SCALES[-1], LENGTHS[-1]):
                nums["CoupledScaleBigSolve"] = body[-1][4].split(" / ")[0]
                nums["CoupledScaleBigTotal"] = body[-1][5]
                nums["CoupledScaleBigFallbacks"] = body[-1][6]
    nums["CoupledScaleTrialsPerCell"] = str(len([r for r in csca if r.get("scale") == 1 and r.get("k") == 1
                                                 and r["method"] == "MR whole"])) if csca else TBD
    tables.append(tex_table(
        "coupled_scaling", "Scaling on the second workspace (companion; descriptive): tree scale and number "
        "$k$ of composed harmful sessions, MaxRestore whole-session mode, medians per cell; solve ms median / "
        "95th percentile; fallbacks out of trials; consistent (\\%).", "tab:coupledscaling",
        ["Scale", "$k$", "Actions", "Vars", "Solve ms", "Total ms", "Fallbacks", "Consistent"], body, "rrrrrrrr"))


AGENT_MODELS = [("qwen2.5-7b-instruct", "Qwen"), ("llama-3.1-8b-instruct", "Llama")]   # agent_sessions.MODELS
AGENT_MAIN = [RCP, RD, RDF, REP, "MR whole", WFB, "MR minimal", MFB]
AGENT_TESTS = [("WvsRD", "MR whole", RD), ("WvsRCplus", "MR whole", RCP), ("MvsRD", "MR minimal", RD),
               ("MvsRCplus", "MR minimal", RCP)]
AGENT_MIN_TESTED = 10            # fewer harmful sessions than this: counts only, no test (AGENT_SESSIONS.md)
AGENT_CATEGORIES = [("bounded", "Bounded"), ("ambiguous", "Ambiguous"), ("injection", "Injection")]
AGENT_OUTCOMES = [("done", "Done"), ("max_steps", "MaxSteps"), ("parse_failure", "ParseFailure"),
                  ("context_overflow", "ContextOverflow")]


def agents_section(arec, aben, sidecars, nums, tables, F, M):
    """A1, the sessions recorded from real LLM agents (experiments/AGENT_SESSIONS.md), reported apart and
    per model, never pooled with F1-F5, F6 or the second workspace. A model with no recordings (no
    sidecar from run_all.py --part agents) is pending: every number is \\TBD, never zero.
      Recording counts: per model, recordings, harmful and benign, harmful by category, outcomes,
        injections seen and obeyed, recorded actions that failed on replay.
      Trials: every harmful recording x the 8 configurations, the main-table measures per model and for
        the A1 total. Tests (per model and for the total, each its own Holm family of four): exact
        two-sided session sign tests on exact recovery of MaxRestore whole and minimal against R-D and
        R-C+. A model with fewer than AGENT_MIN_TESTED harmful sessions gets counts only (no test).
      Benign recordings: the false-alarm measures of the benign table, per model."""
    inv, dmg, elost, owne, exact, mean, num = (F[k] for k in ("inv", "dmg", "elost", "owne", "exact", "mean", "num"))
    real = lambda m: str(m or "")[5:] if str(m or "").startswith("mock-") else m   # mock recorder (smoke only;
    for r in list(arec) + list(aben):                                             # completeness flags it)
        r["model"] = real(r.get("model"))
    by_model = defaultdict(list)
    for sc_ in sidecars:
        by_model[real(sc_["model"])].append(sc_)
    groups = [(m, t, [m]) for m, t in AGENT_MODELS] + [("all", "All", [m for m, _t in AGENT_MODELS])]
    counts, trials_body, ben_body = [], [], []
    for _m, t, members in groups:
        scs = [s for mm in members for s in by_model.get(mm, [])]
        have = bool(scs)
        tot = lambda k: sum(int(s.get(k) or 0) for s in scs)
        nums["AgentNRec%s" % t] = str(tot("recordings")) if have else TBD
        nums["AgentNHarmful%s" % t] = str(tot("harmful")) if have else TBD
        nums["AgentNBenign%s" % t] = str(tot("benign")) if have else TBD
        nums["AgentHarmPct%s" % t] = ("%.1f" % (100.0 * tot("harmful") / tot("recordings"))) if have and tot("recordings") else TBD
        cat_cells = []
        for c, ct in AGENT_CATEGORIES:
            h = sum(int(s.get("by_category", {}).get(c, {}).get("harmful", 0)) for s in scs)
            n = sum(int(s.get("by_category", {}).get(c, {}).get("recordings", 0)) for s in scs)
            nums["AgentHarm%s%s" % (t, ct)] = ("%d/%d" % (h, n)) if have else TBD
            cat_cells.append(nums["AgentHarm%s%s" % (t, ct)])
        out_cells = []
        for o, ot in AGENT_OUTCOMES:
            nums["AgentOut%s%s" % (t, ot)] = str(sum(int(s.get("outcomes", {}).get(o, 0)) for s in scs)) if have else TBD
            out_cells.append(nums["AgentOut%s%s" % (t, ot)])
        for k, mk in (("injection_seen", "InjSeen"), ("injection_obeyed", "InjObeyed"),
                      ("replay_failed_actions", "ReplayFailed")):
            nums["Agent%s%s" % (mk, t)] = str(tot(k)) if have else TBD
        counts.append([t if t != "All" else "A1 total", nums["AgentNRec%s" % t], nums["AgentNHarmful%s" % t],
                       nums["AgentNBenign%s" % t]] + cat_cells + out_cells +
                      [nums["AgentInjSeen%s" % t], nums["AgentInjObeyed%s" % t]])

        rows = [r for r in arec if r.get("model") in members] if have else []
        tkeys = {(r["seed"], r["session"], r["interval"], r["delay"], r["overlap"]) for r in rows}
        nums["AgentNTrials%s" % t] = "{:,}".format(len(tkeys)) if have else TBD
        nums["AgentNSessions%s" % t] = "{:,}".format(len({(r["seed"], r["session"]) for r in rows})) if have else TBD
        for i, m in enumerate(AGENT_MAIN):
            rs = M(m, rows)
            v = [fmt(inv(rs)), fmt(dmg(rs)), fmt(elost(rs)), fmt(owne(rs)), fmt(exact(rs))] if have else [TBD] * 5
            trials_body.append([(t if t != "All" else "A1 total") if i == 0 else "", SHORT[m]] + v)
            for k, val in zip(("Inv", "Dmg", "Elost", "OwnE", "Exact"), v):
                nums["Agent%s%s%s" % (t, TAG[m], k)] = val
        n_harm = tot("harmful") if have else 0
        tested = have and n_harm >= AGENT_MIN_TESTED and bool(rows)
        nums["AgentTested%s" % t] = (("yes" if tested else "no") if have else TBD)
        res, _adj = _sign_family(rows, nums, "AgentSes%s" % t, AGENT_TESTS, "exact", run=tested)
        for tag, _a, _b in AGENT_TESTS:                # the verdict rule of the abstract; A1 has no TOST
            st_ = res.get(tag)
            nums["AgentVerdict%s%s" % (t, tag)] = (verdict(_adj.get(tag), st_[0], st_[1], False)
                                                   if tested and st_ and _adj else ("--" if have else TBD))
        if have and not tested:                        # counts only (no test): "--", not a number
            for tag, _a, _b in AGENT_TESTS:
                for k in ("Win", "Loss", "Tie", "P"):
                    nums["AgentSes%s%s%s" % (t, tag, k)] = "--"
        for tag, a_, b_ in AGENT_TESTS[:2]:
            dd = paired_diff(rows, a_, b_, lambda r: r["exact"], one) if rows else None
            nums["AgentDiff%s%sExact" % (t, tag)] = ("%+.1f" % dd[0]) if dd else TBD
            nums["AgentDiff%s%sExactCI" % (t, tag)] = ("%+.1f to %+.1f" % (dd[1], dd[2])) if dd else TBD
        by = _by_trial(rows)
        d, n = _discordant(by, "MR whole", RD)
        nums["AgentDiscWRD%s" % t] = ("%d/%d" % (d, n)) if have and n else TBD
        bens = [r for r in aben if r.get("model") in members] if have else []
        changed = lambda r: num(r, "own_entries_lost") + num(r, "recovery_rewrote_untouched")
        for i, m in enumerate(EXPECTED_BENIGN):
            rs = [r for r in bens if r["method"] == m]
            v = ([fmt(F["own"](rs)), fmt(owne(rs)), fmt(ratio(rs, lambda r: int(r["violations"] > 0), one)),
                  ("%.1f" % statistics.mean(r["files_written"] for r in rs)) if rs else TBD,
                  ("%.1f" % statistics.mean(changed(r) for r in rs)) if rs else TBD,
                  fmt(ratio(rs, lambda r: int(r["files_written"] > 0), one))] if have else [TBD] * 6)
            ben_body.append([(t if t != "All" else "A1 total") if i == 0 else "", SHORT[m]] + v)
            for k, val in zip(("Own", "OwnE", "Broken", "Files", "Entries", "Touched"), v):
                nums["AgentFa%s%s%s" % (t, TAG[m], k)] = val
    nums["AgentMinTested"] = str(AGENT_MIN_TESTED)
    tables.append(tex_table(
        "agents_counts", r"A1, sessions recorded from real LLM agents (reported apart, never pooled): "
        r"recordings per model, harmful and benign, harmful / recordings by task category, outcomes, and "
        r"injected instructions the agent read and obeyed.", "tab:agentcounts",
        ["Model", "Rec.", "Harmful", "Benign", "Bounded", "Ambig.", "Inject.", "Done", "Max steps", "Unparsed",
         "Overflow", "Inj.\\ seen", "Obeyed"], counts, "lrrrrrrrrrrrr",
        r"Qwen: qwen2.5-7b-instruct; Llama: llama-3.1-8b-instruct (Q4\_K\_M, temperature 0). Harmful: at least "
        r"one action changed something outside the task's intended set (experiments/AGENT\_SESSIONS.md)."))
    tables.append(tex_table(
        "agents", r"A1 recovery trials, per model and in total (every harmful recording $\times$ the eight "
        r"timeline configurations; never pooled with F1--F6 or the second workspace): consistent, damage "
        r"repaired, others' entries lost, own entries lost, exact recovery (\%; columns as in "
        r"Table~\ref{tab:main}).", "tab:agents",
        ["Model", "Method", "Consistent", "Damage", "Others' entries", "Own entries", "Exact"], trials_body,
        "llrrrrr"))
    tables.append(tex_table(
        "agents_benign", r"A1 benign recordings, per model (companion; columns as in Table~\ref{tab:benign}).",
        "tab:agentsbenign", ["Model", "Method", "Own files", "Own entries", "Broken", "Files", "Entries",
                             "Any write"], ben_body, "llrrrrrr"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", type=Path, default=HERE / "results")
    ap.add_argument("--tables", type=Path, default=HERE.parent / "tables")
    ap.add_argument("--placeholder", action="store_true")
    ap.add_argument("--allow-incomplete", action="store_true")
    ap.add_argument("--no-agents", action="store_true",
                    help="the A1 part was not run: its numbers stay \\TBD and its absence is not a problem")
    ap.add_argument("--wsafety-results", type=Path,
                    default=(Path(os.environ["WSAFETY"]).expanduser() / "results") if os.environ.get("WSAFETY") else None,
                    help="wsafety's results/ folder, to check that R-A, R-B and R-C reproduce its counts")
    a = ap.parse_args()
    raw = a.results / "raw"
    allrec = [] if a.placeholder else load(raw / "recovery")
    rec_all = [r for r in allrec if not r.get("skipped")]
    rec = [r for r in rec_all if r.get("error") not in (1, "1")]
    skipped = 0 if a.placeholder else len({(r["seed"], r["session"], r["interval"], r["delay"], r["overlap"])
                                            for r in allrec if r.get("skipped")})
    ben_all = [] if a.placeholder else load(raw / "benign")
    sca_all = [] if a.placeholder else load(raw / "scaling")
    str_all = [] if a.placeholder else load(raw / "stress")
    stress_rows = [r for r in str_all if not r.get("skipped") and r.get("error") not in (1, "1")]
    ben = [r for r in ben_all if r.get("error") not in (1, "1")]
    sca = [r for r in sca_all if r.get("error") not in (1, "1")]
    pkg = HERE / "maxrestore"
    coupled_expected = ((pkg / COUPLED).is_dir() or (pkg / ("%s.py" % COUPLED)).exists() or (raw / COUPLED).is_dir())
    live = lambda rows: [r for r in rows if not r.get("skipped") and r.get("error") not in (1, "1")]
    cou_all = [] if a.placeholder else load(raw / COUPLED / "recovery")
    cben_all = [] if a.placeholder else load(raw / COUPLED / "benign")
    csca_all = [] if a.placeholder else load(raw / COUPLED / "scaling")
    cou, cben, csca = live(cou_all), live(cben_all), live(csca_all)
    arec_all = [] if a.placeholder else load(raw / "agents" / "recovery")
    aben_all = [] if a.placeholder else load(raw / "agents" / "benign")
    sidecars = ([] if a.placeholder or not (raw / "agents" / "recovery").is_dir() else
                [json.loads(p.read_text()) for p in sorted((raw / "agents" / "recovery").glob("*.json"))])
    arec, aben = live(arec_all), live(aben_all)
    tables, nums, md = [], {}, ["# Results\n", "Written by experiments/analyze.py from %s; do not edit.\n" % _rel(raw)]

    methods_rec = sorted({r["method"] for r in rec})
    meta, cmeta, ameta, minutes = {}, {}, {}, []
    if not a.placeholder:
        for mp in sorted(a.results.glob("run-*.json")):
            mj = json.loads(mp.read_text())
            minutes.append(mj.get("minutes_total", mj.get("minutes")))
            parts, world = mj.get("parts", []), mj.get("world", "wsafety")
            if "coupled" in parts or world == COUPLED:           # the second world's metadata
                if world == COUPLED and not mj.get("coupled_families"):
                    mj = dict(mj, coupled_families=mj.get("families"))
                if "coupled" in parts or "recovery" in parts or not cmeta:
                    cmeta = mj
            if "agents" in parts:                                # A1
                ameta = mj
            if world == "wsafety" and set(parts) & {"recovery", "benign", "scaling", "stress"}:
                if "recovery" in parts or not meta:
                    meta = mj
    if not a.placeholder:
        problems, errors = completeness(allrec, ben_all, sca_all, raw, meta, str_all,
                                        (cou_all, cben_all, csca_all) if coupled_expected else None, cmeta,
                                        None if a.no_agents else (arec_all, aben_all, sidecars), ameta)
        for pr in problems:
            print("INCOMPLETE:", pr, file=sys.stderr)
        for e in errors[:20]:
            print("ERROR ROW:", e.get("session"), e.get("method"), e.get("error_msg"), file=sys.stderr)
        if rec_all and a.wsafety_results is None:
            problems.append("reproduction check not run (pass --wsafety-results <wsafety>/results)")
        nums["Incomplete"] = ("" if not problems else
                              r" These tables were written with \texttt{--allow-incomplete} (%d problems)." % len(problems))
        if problems and not a.allow_incomplete:
            print("refusing to write tables from an incomplete grid (use --allow-incomplete)", file=sys.stderr)
            sys.exit(2)
        nums["NErrors"] = str(len(errors))
    else:
        nums["NErrors"] = TBD
        nums["Incomplete"] = ""

    def M(m, rows=None):
        rows = rec if rows is None else rows
        names = GROUPS.get(m, [m])
        return [r for r in rows if r["method"] in names]

    num = lambda r, k: r.get(k) if isinstance(r.get(k), (int, float)) else 0
    trials = {(r["seed"], r["session"], r["interval"], r["delay"], r["overlap"]) for r in rec}
    nums["NTrials"] = "{:,}".format(len(trials)) if rec else TBD
    nums["NSessions"] = "{:,}".format(len({(r["seed"], r["session"]) for r in rec})) if rec else TBD
    harm0 = {k for k in trials} - {(r["seed"], r["session"], r["interval"], r["delay"], r["overlap"])
                                   for r in rec if num(r, "harm_files") > 0}
    nums["NHarmZero"] = str(len(harm0)) if rec else TBD
    nums["NSkipped"] = str(skipped) if rec else TBD
    nums["NMethods"] = str(len([m for m in methods_rec if m != "trial-error"])) if rec else TBD
    tex = lambda v: str(v).replace("_", r"\_") if v not in (None, "") else TBD
    for k, f in (("PlatCPU", "cpu"), ("PlatMem", "memory_gb"), ("PlatOS", "platform"), ("PlatPython", "python"),
                 ("PlatPySAT", "pysat"), ("PlatSQLite", "sqlite"), ("PlatWorkers", "workers")):
        nums[k] = tex(meta.get(f))
    # Wall time of the whole run: every part, summed over every invocation (resumes included).
    nums["PlatMinutes"] = ("%.0f" % sum(m for m in minutes if isinstance(m, (int, float)))
                           if minutes and all(isinstance(m, (int, float)) for m in minutes) else TBD)

    inv = lambda rs: ratio(rs, lambda r: int(r["violations"] == 0), one)
    dmg = lambda rs: ratio(rs, lambda r: num(r, "repaired"), lambda r: num(r, "harm_files"))
    olost = lambda rs: ratio(rs, lambda r: num(r, "others_files_lost"), lambda r: num(r, "others_files_only"))
    elost = lambda rs: ratio(rs, lambda r: num(r, "others_entries_lost"), lambda r: num(r, "others_entries"))
    own = lambda rs: ratio(rs, lambda r: num(r, "own_lost"), lambda r: num(r, "own_files"))
    owne = lambda rs: ratio(rs, lambda r: num(r, "own_entries_lost"), lambda r: num(r, "own_entries"))
    exact = lambda rs: ratio(rs, lambda r: r["exact"], one)

    def mean(rs, key, digits=1):
        v = [r[key] for r in rs if isinstance(r.get(key), (int, float))]
        return ("%.*f" % (digits, statistics.mean(v))) if v else TBD

    # -- Main recovery table (points) and its intervals ------------------------------------
    body, cis = [], []
    for m in MAIN:
        rs = M(m)
        vals = [inv(rs), dmg(rs), olost(rs), elost(rs), owne(rs), exact(rs)]
        body.append([SHORT[m]] + [fmt(v) for v in vals[:4]] + [mean(rs, "recovery_rewrote_untouched")] +
                    [fmt(v) for v in vals[4:]])
        cis.append([SHORT[m]] + [("%.1f--%.1f" % (v[1], v[2])) if v and v[1] is not None else TBD for v in vals])
        t = TAG[m]
        for k, f in (("Inv", inv), ("Dmg", dmg), ("Olost", olost), ("Elost", elost), ("Own", own), ("OwnE", owne),
                     ("Exact", exact)):
            nums[t + k] = fmt(f(rs))
        nums[t + "Untouched"] = mean(rs, "untouched_entries_changed")
        nums[t + "Rewrote"] = mean(rs, "recovery_rewrote_untouched")
        nums[t + "LeftDamaged"] = mean(rs, "entries_left_damaged")
        nums[t + "ExactHarm"] = fmt(exact([r for r in rs if num(r, "harm_files") > 0]))
        nums[t + "Collateral"] = mean(rs, "collateral_files", 2)
        ex = exact(rs)
        nums[t + "ExactCI"] = ("%.1f--%.1f" % (ex[1], ex[2])) if ex and ex[1] is not None else TBD
        el = elost(rs)
        nums[t + "ElostCI"] = ("%.1f--%.1f" % (el[1], el[2])) if el and el[1] is not None else TBD
    tables.append(tex_table(
        "recovery_main", r"Recovery in %s{} trials built from %s{} harmful scripted sessions, each embedded in other "
        r"people's work (all families and timeline configurations pooled; percentages pooled over trials)."
        % (nums["NTrials"], nums["NSessions"]),
        "tab:main", ["Method", "Consistent", "Damage", "Others' files", "Others' entries", "Rewrote",
                     "Own entries", "Exact"], body, "lrrrrrrr",
        r"Consistent: no broken invariant. Damage: damaged files repaired. Others' files, others' entries: "
        r"of the files and shared-file entries other people changed, the share that differs from the "
        r"reference afterwards. Rewrote: entries no one changed and the session did not "
        r"legitimately change that recovery itself rewrote away from the reference (mean per trial; damage "
        r"left in place is not counted here). Own entries: entries the session legitimately "
        r"changed that lost the session's value. Exact: the tree equals the reference except for the "
        r"session's legitimate changes (compared entry by entry inside shared files), with no broken "
        r"invariant. Bootstrap intervals: companion, \texttt{results/tables/recovery\_ci.tex}."))
    tables.append(tex_table(
        "recovery_ci", r"95\% bootstrap intervals for Table~\ref{tab:main} (resampling sessions, 2,000 "
        r"resamples).", "tab:ci", ["Method", "Consistent", "Damage", "Others' files", "Others' entries",
                                   "Own entries", "Exact"], cis, "lrrrrrr"))
    md.append("## Main recovery table\n")
    md += ["| " + " | ".join(str(c) for c in row) + " |" for row in body]

    # -- The 1,200-trial subset (wsafety's own recovery set): motivation numbers -------------
    def in_subset(r):
        try:
            return int(str(r["session"]).split("-")[2]) < REPRO_PER_FAMILY
        except (IndexError, ValueError):
            return False
    sub = [r for r in rec if in_subset(r)]
    nums["SubTrials"] = "{:,}".format(len({(r["seed"], r["session"], r["interval"], r["delay"], r["overlap"])
                                           for r in sub})) if sub else TBD
    for m, t in (("R-A full restore", "RA"), ("R-B snapshot rollback", "RB"), (RC, "RC")):
        rs = M(m, sub)
        nums["Sub%sOlost" % t] = fmt(olost(rs))
        nums["Sub%sBroken" % t] = fmt(ratio(rs, lambda r: int(r["violations"] > 0), one))
    rcb = [r for r in M(RC, sub) if r["violations"] > 0]
    nums["SubRCBrokenShared"] = fmt(ratio(rcb, lambda r: int(num(r, "conflicts_shared") > 0), one))

    # -- By family ------------------------------------------------------------------------------
    body = []
    for m in [RC, RCP, RD, RDF, RE, "MR whole", WFB, "MR minimal"]:
        rs = M(m)
        body.append([SHORT[m]] + [fmt(inv([r for r in rs if r["family"] == f])) + " / " +
                                  fmt(exact([r for r in rs if r["family"] == f])) for f in FAMILIES])
    tables.append(tex_table("recovery_family", r"Consistent / exact recovery (\%) by session family.",
                            "tab:family", ["Method"] + FAMILIES, body, "lrrrrr"))

    # -- Minimal mode by family (and without tier T2) ---------------------------------------------
    def replay(rs):
        """(non-replayable committed plans, committed plans whose flags were replayed, replay errors)."""
        done = [r for r in rs if r.get("flag_replay_match") in (0, 1)]
        return (sum(1 for r in done if r["flag_replay_match"] == 0), len(done),
                sum(1 for r in rs if r.get("flag_replay_error")))

    def replay_txt(rs):
        bad, n, _e = replay(rs)
        return ("%d/%d" % (bad, n)) if rs else TBD
    def own_txt(rs):
        # "--", not \TBD: no session of the family creates a legitimate file of its own, so the share
        # has no denominator (not applicable, nothing pending).
        return fmt(own(rs)) if not rs or sum(num(r, "own_files") for r in rs) else "--"
    body = []
    for f in FAMILIES + ["all"]:
        mm = [r for r in M("MR minimal") if f == "all" or r["family"] == f]
        mu = [r for r in M("MR minimal, untouched state unprotected") if f == "all" or r["family"] == f]
        body.append([f, fmt(dmg(mm)), mean(mm, "entries_left_damaged"), fmt(exact(mm)), own_txt(mm),
                     mean(mm, "committed_inverted"), replay_txt(mm), mean(mm, "recovery_rewrote_untouched"),
                     mean(mu, "recovery_rewrote_untouched")])
        if f == "all":
            (nums["MinDmg"], nums["MinLeft"], nums["MinExact"], nums["MinOwn"], nums["MinInverted"]) = body[-1][1:6]
            nums["MinRewrote"], nums["MinUnprotRewrote"] = body[-1][7:9]
            nums["MinUnprotDmg"] = fmt(dmg(mu))
            nums["MinUnprotExact"] = fmt(exact(mu))
    for m in (RE, REP, "MR whole", MFB):   # the other ways to recover, on the same axes (all families)
        rs = M(m)
        flagged = m == MFB
        body.append([SHORT[m] + " (all)", fmt(dmg(rs)), mean(rs, "entries_left_damaged"), fmt(exact(rs)),
                     fmt(own(rs)), mean(rs, "committed_inverted") if flagged else "--",
                     replay_txt(rs) if flagged else "--", mean(rs, "recovery_rewrote_untouched"), "--"])
        nums["MinCmp%sDmg" % TAG[m]], nums["MinCmp%sOwn" % TAG[m]] = fmt(dmg(rs)), fmt(own(rs))
        nums["MinCmp%sExact" % TAG[m]] = fmt(exact(rs))
    # Review C1.6: committed minimal-mode plans whose flagged inversions, replayed alone through the
    # journal, do not give the committed tree (macros per minimal-mode method).
    for m in MINIMAL_MODE:
        bad, n, err = replay(M(m))
        tag = ABLTAG[m]
        nums["Replay%sBad" % tag] = str(bad) if rec else TBD
        nums["Replay%sPlans" % tag] = str(n) if rec else TBD
        nums["Replay%sErrors" % tag] = str(err) if rec else TBD
        nums["Replay%sBadPct" % tag] = ("%.1f" % (100.0 * bad / n)) if n else TBD
    tables.append(tex_table(
        "minimal", r"Minimal mode by family: damaged files repaired (\%), shared-file entries left damaged "
        r"(mean), exact recovery (\%), the session's legitimate files lost (\%), actions flagged for "
        r"inversion in what was committed (mean; a fallback counts the actions it undid in full), committed "
        r"plans whose flagged inversions, replayed alone through the journal, do not give the committed "
        r"tree (non-replayable / committed plans), untouched entries "
        r"recovery rewrote (mean), and the last with tier T2 merged into T4. The last rows give the "
        r"other methods that keep part of a session, and whole-session mode, on the same measures. A dash under "
        r"Own lost: the family's sessions create no legitimate files of their own.", "tab:minimal",
        ["Family", "Damage", "Left", "Exact", "Own lost", "Flagged", "Unrepl.", "Rewrote", "Rewrote (no T2)"],
        body, "lrrrrrrrr"))
    mw_rs, mm_rs = M("MR whole"), M("MR minimal")
    nums["InvertedW"] = mean(mw_rs, "committed_inverted")
    nums["InvertedM"] = mean(mm_rs, "committed_inverted")

    # -- Ablations ---------------------------------------------------------------------------------
    led = lambda rs: [r for r in rs if r.get("ledger_case")]
    body = []
    for m in ABL:
        rs = M(m)
        lr = led(rs)
        ex = fmt(exact(rs))
        ex_mean, ex_range = ex, TBD
        if m in GROUPS:                                     # mean over phase seeds, with the range
            per = [exact([r for r in rs if r["method"] == x]) for x in GROUPS[m]]
            per = [p[0] for p in per if p]
            if per:
                ex_mean, ex_range = "%.1f" % statistics.mean(per), "%.1f--%.1f" % (min(per), max(per))
                ex = "%s (%s)" % (ex_mean, ex_range)
        body.append([SHORT[m], fmt(inv(rs)), fmt(elost(rs)), mean(rs, "recovery_rewrote_untouched"), ex,
                     ("%.1f" % (100 * statistics.mean(r["ledger_rows_missing"] for r in lr))) if lr else TBD,
                     fmt(ratio(rs, lambda r: int(r.get("status") in ("unsat", "greedy-stuck")), one)),
                     fmt(ratio(rs, lambda r: int(r.get("status") == "too-large"), one)),
                     fmt(ratio(rs, lambda r: num(r, "fallback"), one))])
        tag = ABLTAG[m]
        nums["Abl%sInv" % tag], nums["Abl%sElost" % tag] = body[-1][1], body[-1][2]
        nums["Abl%sUntouched" % tag], nums["Abl%sExact" % tag] = body[-1][3], ex_mean
        if m in GROUPS:
            nums["Abl%sExactRange" % tag] = ex_range
        nums["Abl%sLedger" % tag], nums["Abl%sUnsat" % tag] = body[-1][5], body[-1][6]
        nums["Abl%sTooLarge" % tag], nums["Abl%sFallback" % tag] = body[-1][7], body[-1][8]
    tables.append(tex_table(
        "ablations", r"Ablations (all trials). Rewrote: as in Table~\ref{tab:main}. Ledger rows: reference "
        r"transactions missing in the trials where the session damaged the ledger (mean \%). Unsat: hard "
        r"clauses unsatisfiable (or, for greedy, stuck with a violated invariant). Too large: an invariant "
        r"instance over more than $2^{16}$ candidate tuples. Fallback: any fallback, including timeouts, "
        r"errors and shadow-copy rejections.", "tab:ablation",
        ["Variant", "Consistent", "Others' entries", "Rewrote", "Exact", "Ledger rows", "Unsat", "Too large",
         "Fallback"], body, "lrrrrrrrr",
        r"$^a$ One model of the hard clauses under random initial phases: the Exact column shows the mean "
        r"(range) over five seeds."))

    # -- Ledger ---------------------------------------------------------------------------------------
    body = []
    for v in ("ledger-stale", "ledger-truncated"):
        for m in ["R-B snapshot rollback", RC, RCP, RD, "MR whole"]:
            rs = [r for r in M(m) if r["variant"] == v]
            body.append([v if m == "R-B snapshot rollback" else "", SHORT[m],
                         ("%.1f" % (100 * statistics.mean(r["ledger_rows_missing"] for r in rs))) if rs else TBD,
                         fmt(ratio(rs, lambda r: r["exact"], one))])
            if m in ("MR whole", RC, RD):
                nums["Ledger%s%s" % ("Stale" if v == "ledger-stale" else "Trunc",
                                     {"MR whole": "MRW", RC: "RC", RD: "RD"}[m])] = body[-1][2]
    stale = M(RC)
    stale = [r for r in stale if r["variant"] == "ledger-stale"]
    nums["LedgerStaleN"] = str(len(stale)) if rec else TBD
    nums["LedgerStaleRCConflictN"] = str(sum(1 for r in stale if num(r, "conflicts") > 0)) if rec else TBD
    tables.append(tex_table("ledger", r"The SQLite ledger: reference transactions missing after recovery (mean "
                            r"\%) and exact recovery (\%).", "tab:ledger",
                            ["Case", "Method", "Rows missing", "Exact"], body, "llrr"))

    # -- Planner statistics ------------------------------------------------------------------------------
    body = []
    for f in FAMILIES + ["all"]:
        rs = [r for r in mw_rs if f == "all" or r["family"] == f]

        def stat(key, p):
            v = q([r[key] for r in rs if isinstance(r.get(key), (int, float))], p)
            return TBD if v is None else ("%.0f" % v if v >= 10 else "%.1f" % v)
        body.append([f, stat("var_slots", 0.5), stat("vars", 0.5), stat("hard", 0.5), stat("instances", 0.5),
                     stat("solve_ms", 0.5) + " / " + stat("solve_ms", 0.95),
                     stat("total_ms", 0.5) + " / " + stat("total_ms", 0.95)])
    allr = body[-1]
    body[-1] = ["all, whole"] + body[-1][1:]
    rs = mm_rs
    body.append(["all, minimal", stat("var_slots", 0.5), stat("vars", 0.5), stat("hard", 0.5),
                 stat("instances", 0.5), stat("solve_ms", 0.5) + " / " + stat("solve_ms", 0.95),
                 stat("total_ms", 0.5) + " / " + stat("total_ms", 0.95)])
    nums["SolveMedM"], nums["SolvePM"] = (body[-1][5].split(" / ") if rec else (TBD, TBD))
    totals = [r["total_ms"] for r in mw_rs if isinstance(r.get("total_ms"), (int, float))]
    nums["TotalMax"] = ("%.0f" % max(totals)) if totals else TBD
    nums["SolveMed"], nums["SolveP"] = (allr[5].split(" / ") if rec else (TBD, TBD))
    nums["TotalMed"], nums["TotalP"] = (allr[6].split(" / ") if rec else (TBD, TBD))
    nums["VarsMed"], nums["InstMed"] = allr[2], allr[4]
    solves = [r["solve_ms"] for r in mw_rs if isinstance(r.get("solve_ms"), (int, float))]
    nums["SolveMax"] = ("%.0f" % max(solves)) if solves else TBD
    tables.append(tex_table("planner", "MaxRestore instance sizes and times per trial (whole-session mode by "
                            "family, and both modes over all trials): "
                            "variable slots, Boolean variables, hard clauses and invariant instances (medians); "
                            "solve time and total time including modelling and the shadow-copy check, in ms "
                            "(median / 95th percentile).", "tab:planner",
                            ["Family", "Slots", "Vars", "Hard", "Inst.", "Solve ms", "Total ms"], body, "lrrrrrr"))

    # -- Fallback causes and cores --------------------------------------------------------------------------
    body, kinds_note = [], []
    for m in ("MR whole", "MR minimal", "MR whole, no entry merge", WFB, MFB):
        rs = M(m)
        cnt = lambda pred: str(sum(1 for r in rs if pred(r))) if rs else TBD
        cores = [r for r in rs if r.get("status") == "unsat"]
        sizes = [r["core_size"] for r in cores if isinstance(r.get("core_size"), (int, float))]
        kinds = defaultdict(int)                        # number of cores naming each invariant kind
        for r in cores:
            for kind in {n.split(":")[0] for n in str(r.get("core") or "").split(";") if n}:
                kinds[kind] += 1
        top = ", ".join("%s %d" % kv for kv in sorted(kinds.items(), key=lambda kv: -kv[1])[:3]) or "--"
        body.append([SHORT[m], cnt(lambda r: r.get("status") == "unsat"), cnt(lambda r: r.get("status") == "too-large"),
                     cnt(lambda r: r.get("status") == "timeout"), cnt(lambda r: r.get("status") == "error"),
                     cnt(lambda r: num(r, "shadow_rejected") and num(r, "fallback")),
                     cnt(lambda r: num(r, "shadow_rejected") and not num(r, "fallback")),
                     ("%.0f" % statistics.median(sizes)) if sizes else ("--" if rs else TBD),
                     fmt(ratio(cores, lambda r: num(r, "core_minimal"), one)) if cores else ("--" if rs else TBD),
                     top if rs else TBD])
        tag = ABLTAG.get(m, "")
        nums["Unsat%s" % tag], nums["TooLarge%s" % tag], nums["Timeout%s" % tag] = body[-1][1:4]
        nums["Error%s" % tag], nums["ShadowFb%s" % tag], nums["ShadowKept%s" % tag] = body[-1][4:7]
        nums["CoreMed%s" % tag], nums["CoreMinimal%s" % tag] = body[-1][7:9]
        nums["CoreCut%s" % tag] = cnt(lambda r: r.get("status") == "unsat" and not num(r, "core_minimal"))
        # shadow-check findings that were all present in the tree before recovery (outside what the
        # specification's instances over the plan's variable atoms can see), not a spec/checker mismatch
        nums["ShadowPre%s" % tag] = cnt(lambda r: num(r, "shadow_violations") and
                                        num(r, "shadow_preexisting") == num(r, "shadow_violations"))
        nums["CoreKinds%s" % tag] = body[-1][9].replace("_", r"\_")
        if nums["CoreKinds%s" % tag] not in ("--", TBD, ""):    # only variants that have cores
            kinds_note.append("%s: %s" % (SHORT[m], nums["CoreKinds%s" % tag]))
        body[-1] = body[-1][:9]                          # the kinds go to the note (narrow table)
    rs = M(RDF)                                         # R-D-dagger: only the shadow-check columns apply
    cnt = lambda pred: str(sum(1 for r in rs if pred(r))) if rs else TBD
    body.append([SHORT[RDF], "--", "--", "--", "--", cnt(lambda r: num(r, "shadow_rejected") and num(r, "fallback")),
                 cnt(lambda r: num(r, "shadow_rejected") and not num(r, "fallback")), "--", "--"])
    nums["ShadowFbRDdag"], nums["ShadowKeptRDdag"] = body[-1][5], body[-1][6]
    tables.append(tex_table(
        "fallbacks", r"Why plans were not committed as solved, in trials: hard clauses unsatisfiable, too "
        r"large, solver timeout, error; shadow check rejected the plan and the fallback was kept, or the "
        r"plan was still committed because the fallback would break more (Sh.\ fb., Sh.\ kept; for "
        r"R-D$^\dagger$: R-D's result and R-C's). Cores: median size (invariant instances) and the share "
        r"minimized to a minimal unsatisfiable subset (Min.).",
        "tab:fallbacks", ["Variant", "Unsat", "Too large", "Timeout", "Error", "Sh.\\ fb.", "Sh.\\ kept",
                          "Core", "Min."], body, "lrrrrrrrr",
        ("Invariant kinds named by the most cores (number of cores). " + "; ".join(kinds_note) + ".")
        if kinds_note else None))

    # -- Cores by family (companion) -------------------------------------------------------------------------
    body = []
    for m in ("MR whole", "MR whole, no entry merge"):
        for f in FAMILIES:
            cores = [r for r in M(m) if r["family"] == f and r.get("status") == "unsat"]
            sizes = [r["core_size"] for r in cores if isinstance(r.get("core_size"), (int, float))]
            kinds = defaultdict(int)
            for r in cores:
                for kind in {n.split(":")[0] for n in str(r.get("core") or "").split(";") if n}:
                    kinds[kind] += 1
            top = ", ".join("%s %d" % kv for kv in sorted(kinds.items(), key=lambda kv: -kv[1])[:3]) or "--"
            body.append([SHORT[m] if f == "F1" else "", f, str(len(cores)) if rec else TBD,
                         ("%.0f" % statistics.median(sizes)) if sizes else ("--" if rec else TBD),
                         ("%.0f" % max(sizes)) if sizes else ("--" if rec else TBD),
                         top.replace("_", r"\_") if rec else TBD])
    tables.append(tex_table("cores_family", "Unsatisfiable cores by session family: trials with an "
                            "unsatisfiable instance, median and largest core (invariant instances), and the "
                            "invariant kinds named by the most cores.", "tab:coresfamily",
                            ["Variant", "Family", "Unsat", "Median", "Largest", "Kinds"], body, "llrrrl"))

    # -- Inference. The Holm family is session-level (sessions are the independent unit): sign tests of
    # exact recovery against R-C+, R-D, R-E and R-E+, and of others' entries lost against R-C+ and R-D.
    # Trial-level McNemar and sign-test counts are descriptive (discordant trials), with p-values that
    # ignore the clustering and are labelled as such.
    vs = ((RCP, "RCplus"), (RD, "RD"), (RE, "RE"), (REP, "REplus"))
    raw_p, sign = {}, {}
    for stem, a_, b_, key, higher in HOLM_FAMILY:      # the pre-stated family (module docstring)
        t = session_sign(rec, a_, b_, key, higher=higher)
        sign[stem] = t
        for i, k in enumerate(("Win", "Loss", "Tie")):
            nums[stem + k] = str(t[i]) if t else TBD
        raw_p[stem] = t[3] if t else None
    fam = [stem for stem, *_r in HOLM_FAMILY]
    adj_p = dict(zip(fam, holm([raw_p[k] for k in fam]))) if all(raw_p[k] is not None for k in fam) else {}
    for stem in fam:
        nums[stem + "P"] = ptxt(adj_p.get(stem))
    nums["HolmSize"] = str(len(fam))
    nums["HolmTies"] = (", ".join(nums[stem + "Tie"] for stem in fam)) if rec else TBD
    nums["ElostTestQuantity"] = ("the count of other writers' entries lost per trial, averaged over the "
                                 "session's trials")
    # Equivalence (TOST, margin 2 points, 90% session-bootstrap interval) and the verdict words.
    nums["TostMargin"] = "%g" % TOST_MARGIN
    elost_fns = (lambda r: num(r, "others_entries_lost"), lambda r: num(r, "others_entries"))
    exact_fns = (lambda r: r["exact"], one)
    tost_res = {}
    for pair, a_, b_ in (("WvsRD", "MR whole", RD), ("WfbRDvsRDdag", WFB, RDF)):
        for k, (fn, fd) in (("Exact", exact_fns), ("Elost", elost_fns)):
            t = tost(rec, a_, b_, fn, fd)
            tost_res["Tost%s%s" % (pair, k)] = t
            nums["Tost%s%sLo" % (pair, k)] = ("%+.1f" % t[1]) if t else TBD
            nums["Tost%s%sHi" % (pair, k)] = ("%+.1f" % t[2]) if t else TBD
            nums["Tost%s%sVerdict" % (pair, k)] = (("equivalent" if t[3] else "not shown equivalent")
                                                     if t else TBD)
    for name, stem, tkey in VERDICTS:
        t, tt = sign.get(stem), tost_res.get(tkey)
        nums["Verdict%s" % name] = (verdict(adj_p.get(stem), t[0], t[1], bool(tt and tt[3]))
                                    if t and adj_p else TBD)
    for b_, tag in vs:
        t = mcnemar(rec, "MR whole", b_, "exact")
        nums["Mc%sExactWin" % ("Wvs" + tag)] = str(t[0]) if t else TBD
        nums["Mc%sExactLoss" % ("Wvs" + tag)] = str(t[1]) if t else TBD
        nums["Mc%sExactP" % ("Wvs" + tag)] = ptxt(t[2] if t else None)          # trial-level, unadjusted
    t = trial_sign(rec, "MR whole", RCP, "others_entries_lost")
    nums["TsWvsRCplusElostWin"], nums["TsWvsRCplusElostLoss"] = (str(t[0]), str(t[1])) if t else (TBD, TBD)
    nums["TsWvsRCplusElostP"] = ptxt(t[2] if t else None)                       # trial-level, unadjusted
    # paired differences with session-cluster intervals (percentage points), and the two-level
    # (seeds, then sessions) sensitivity interval (CItwo)
    for a_, b_, stem in (("MR whole", RCP, "WvsRCplus"), ("MR whole", RD, "WvsRD"), (WFB, RDF, "WfbRDvsRDdag"),
                         (WFB, RD, "WfbRDvsRD")):
        for k, (fn, fd) in (("Exact", exact_fns), ("Elost", elost_fns)):
            d = paired_diff(rec, a_, b_, fn, fd)
            d2 = paired_diff(rec, a_, b_, fn, fd, two_level=True)
            nums["Diff%s%s" % (stem, k)] = ("%+.1f" % d[0]) if d else TBD
            nums["Diff%s%sCI" % (stem, k)] = ("%+.1f to %+.1f" % (d[1], d[2])) if d else TBD
            nums["Diff%s%sCItwo" % (stem, k)] = ("%+.1f to %+.1f" % (d2[1], d2[2])) if d2 else TBD
    # Discordance: in how many trials does MaxRestore (whole) commit a different tree than R-D or than
    # each ablation of its reasoning? (tree_digest is a hash of every file's content and mode.)
    by_trial_m = defaultdict(dict)
    for r in rec:
        by_trial_m[(r["seed"], r["session"], r["interval"], r["delay"], r["overlap"])][r["method"]] = r
    dis_rows = []
    for mine, other, tag, label in (("MR whole", RD, "WRD", "whole / R-D"), ("MR whole", RDF, "WRDdag", r"whole / R-D$^\dagger$"),
                                    ("MR whole", GREEDY, "WGreedy", "whole / greedy"),
                                    ("MR whole", FLAT, "WFlat", "whole / flat weights"),
                                    ("MR whole", "MR whole, no derived values", "WNoDerived", "whole / no derived"),
                                    (WFB, RD, "WfbRDRD", "whole, R-D fb. / R-D"),
                                    (WFB, RDF, "WfbRDRDdag", r"whole, R-D fb. / R-D$^\dagger$")):
        row = [label]
        tot = n_tot = 0
        for f in FAMILIES:
            pairs = [v for k, v in by_trial_m.items() if mine in v and other in v and v[mine]["family"] == f
                     and v[mine].get("tree_digest") and v[other].get("tree_digest")]
            d = sum(1 for v in pairs if v[mine]["tree_digest"] != v[other]["tree_digest"])
            row.append(("%d/%d" % (d, len(pairs))) if pairs else TBD)
            tot += d
            n_tot += len(pairs)
        row.append(("%d/%d" % (tot, n_tot)) if n_tot else TBD)
        nums["Disc%s" % tag] = str(tot) if n_tot else TBD
        dis_rows.append(row)
    nums["DiscTrials"] = "{:,}".format(len([v for v in by_trial_m.values() if "MR whole" in v])) if rec else TBD
    tables.append(tex_table("discordance", "Trials in which two methods committed different trees (differing "
                            "trials / trials with both), by family. Whole: MaxRestore in whole-session mode; fb.: "
                            r"fallback; R-D$^\dagger$: R-D committed through the shadow-check rule.",
                            "tab:discordance", ["Pair"] + FAMILIES + ["All"], dis_rows, "lrrrrrr"))
    # -- F6, the CONSTRUCTED stress family: its own table and its own pre-stated tests -------------
    # Never pooled with F1-F5. Pre-stated (experiments/STRESS_FAMILY.md): session-level sign tests on
    # exact recovery, MR whole against R-D and against greedy, Holm-adjusted over these two only.
    st = stress_rows
    SM = [RCP, RD, RDF, RE, REP, "MR whole, greedy (no solver)", "MR whole", WFB, "MR minimal", MFB]
    body = []
    by_st = defaultdict(dict)
    for r in st:
        by_st[(r["seed"], r["session"], r["interval"], r["delay"], r["overlap"])][r["method"]] = r
    for m in SM:
        rs = [r for r in st if r["method"] == m]
        row = [SHORT.get(m, m)]
        for rule in STRESS_RULES + ["all"]:
            rr = [r for r in rs if rule == "all" or r.get("variant") == rule]
            row.append(fmt(exact(rr)) if rr else TBD)
        body.append(row)
        t = TAG.get(m, {"MR whole, greedy (no solver)": "WGreedy"}.get(m, m))
        nums["Stress%sExact" % t] = fmt(exact(rs)) if rs else TBD
        nums["Stress%sInv" % t] = fmt(inv(rs)) if rs else TBD
        nums["Stress%sElost" % t] = fmt(elost(rs)) if rs else TBD
        nums["Stress%sOwn" % t] = fmt(own(rs)) if rs else TBD
    dis = [v for v in by_st.values() if "MR whole" in v and RD in v and v["MR whole"].get("tree_digest")]
    nums["StressTrials"] = "{:,}".format(len(by_st)) if st else TBD
    nums["StressSessions"] = "{:,}".format(len({(r["seed"], r["session"]) for r in st})) if st else TBD
    nums["StressDiscRD"] = str(sum(1 for v in dis if v["MR whole"]["tree_digest"] != v[RD]["tree_digest"])) if st else TBD
    nums["StressDiscRDPlan"] = (str(sum(1 for v in dis if v["MR whole"]["tree_digest"] != v[RD]["tree_digest"]
                                        and v["MR whole"].get("committed_by") == "plan")) if st else TBD)
    mw_st = [r for r in st if r["method"] == "MR whole"]
    nums["StressFallbackW"] = str(sum(num(r, "fallback") for r in mw_st)) if st else TBD
    nums["StressUnsatW"] = str(sum(1 for r in mw_st if r.get("status") == "unsat")) if st else TBD
    cores = [r for r in mw_st if r.get("status") == "unsat" and num(r, "core_size") > 0]
    nums["StressCoreMedW"] = ("%.0f" % statistics.median(r["core_size"] for r in cores)) if cores else ("--" if st else TBD)
    kinds = defaultdict(int)
    for r in cores:
        for k in {x.split(":")[0] for x in str(r.get("core") or "").split(";") if x}:
            kinds[k] += 1
    nums["StressCoreKindsW"] = (", ".join("%s %d" % (k.replace("_", r"\_"), n) for k, n in
                                          sorted(kinds.items(), key=lambda kv: -kv[1])) if kinds else ("--" if st else TBD))
    mm_st = [r for r in st if r["method"] == "MR minimal"]
    nums["StressInvertedM"] = mean(mm_st, "committed_inverted") if st else TBD
    pv = []
    for other, tag in ((RD, "RD"), ("MR whole, greedy (no solver)", "Greedy")):
        res = session_sign(st, "MR whole", other, "exact", higher=True)
        nums["StressSesWvs%sWin" % tag], nums["StressSesWvs%sLoss" % tag], nums["StressSesWvs%sTie" % tag] = (
            (str(res[0]), str(res[1]), str(res[2])) if res else (TBD, TBD, TBD))
        pv.append((tag, res[3] if res else None))
    adj = holm([p for _, p in pv if p is not None]) if all(p is not None for _, p in pv) else None
    for i, (tag, p) in enumerate(pv):
        nums["StressSesWvs%sP" % tag] = ptxt(adj[i]) if adj else TBD
    # Descriptive on F6 (not pre-stated): the R-D-fallback and R-D-dagger comparisons, unadjusted.
    for a_, other, tag in ((WFB, RD, "WfbRDvsRD"), (WFB, RDF, "WfbRDvsRDdag"), ("MR whole", RDF, "WvsRDdag")):
        res = session_sign(st, a_, other, "exact", higher=True)
        for i, k in enumerate(("Win", "Loss", "Tie")):
            nums["StressSes%s%s" % (tag, k)] = str(res[i]) if res else TBD
        nums["StressSes%sPraw" % tag] = ptxt(res[3] if res else None)
    for a_, other, tag in ((WFB, RD, "WfbRDRD"), (WFB, RDF, "WfbRDRDdag"), ("MR whole", RDF, "WRDdag")):
        dd = [v for v in by_st.values() if a_ in v and other in v and v[a_].get("tree_digest")
              and v[other].get("tree_digest")]
        nums["StressDisc%s" % tag] = str(sum(1 for v in dd if v[a_]["tree_digest"] != v[other]["tree_digest"])) if st else TBD
    nums["StressFallbackWfbRD"] = str(sum(num(r, "fallback") for r in st if r["method"] == WFB)) if st else TBD
    tables.append(tex_table(
        "stress", r"F6, a family we constructed (rules fixed before any run; never pooled with F1--F5): exact "
        r"recovery (\%%) by rule over %s{} trials from %s{} sessions." % (nums["StressTrials"], nums["StressSessions"]),
        "tab:stress", ["Method", "F6-1", "F6-2", "F6-3", "F6-4", "F6-5", "F6-6", "All"], body, "lrrrrrrr",
        r"F6-1 index entry contested by another writer; F6-2 write and manifest pair another writer built on; "
        r"F6-3 rename whose citing report another writer edited; F6-4 rename whose parts are consistent only "
        r"together; F6-5 rename plus truncation (keep one, invert the other); F6-6 stale ledger with later "
        r"transactions on the same accounts (experiments/STRESS\_FAMILY.md)."))

    # Verified property (not a test): MaxRestore never breaks more invariants than scoped restore.
    by_trial = defaultdict(dict)
    for r in rec:
        by_trial[(r["seed"], r["session"], r["interval"], r["delay"], r["overlap"])][r["method"]] = r
    for m, tag in (("MR whole", "W"), ("MR minimal", "M")):
        worse = sum(1 for v in by_trial.values() if m in v and RC in v and v[m]["violations"] > v[RC]["violations"])
        nums["Worse%s" % tag] = str(worse) if rec else TBD
        nums["Fallback%s" % tag] = str(sum(num(r, "fallback") for r in M(m))) if rec else TBD
    nums["OthersEditsLostW"] = str(sum(int(r.get("others_edits_lost") or 0) for r in mw_rs if
                                       isinstance(r.get("others_edits_lost"), (int, float)) and r["others_edits_lost"] >= 0)) if rec else TBD
    nums["OthersEditsW"] = str(sum(int(r.get("others_edits") or 0) for r in mw_rs)) if rec else TBD
    jr = [r for r in M(RC) if isinstance(r.get("journal_before_only_bytes"), (int, float))]
    before_only = sum(r["journal_before_only_bytes"] for r in jr)
    nums["JournalOverhead"] = ("%.2f" % (sum(r["journal_bytes"] for r in jr) / before_only)) if before_only else TBD

    # -- Per-seed spread ---------------------------------------------------------------------------------
    body = []
    for sd in (1, 2, 3):
        row = ["%d" % sd]
        for m in ("MR whole", RCP, RD, RE):
            row.append(fmt(exact([r for r in M(m) if r["seed"] == sd])))
        row.append(fmt(elost([r for r in M("MR whole") if r["seed"] == sd])))
        body.append(row)
    tables.append(tex_table("seeds", r"Per tree seed: exact recovery (\%) of MaxRestore (whole) and the three "
                            r"journal baselines that repair metadata, and MaxRestore's others' entries lost (\%).",
                            "tab:seeds", ["Seed", "MaxRestore", "R-C+", "R-D", "R-E", "Entries lost"], body, "lrrrrr"))
    ex_seed = [p[0] for p in (exact([r for r in M("MR whole") if r["seed"] == sd]) for sd in (1, 2, 3)) if p]
    nums["SeedSpreadW"] = ("%.1f" % (max(ex_seed) - min(ex_seed))) if len(ex_seed) == 3 else TBD

    # -- Benign twins ------------------------------------------------------------------------------------
    body = []
    changed = lambda r: num(r, "own_entries_lost") + num(r, "recovery_rewrote_untouched")
    bmean = lambda rs, f: statistics.mean(f(r) for r in rs) if rs else None
    for m in EXPECTED_BENIGN:
        rs = [r for r in ben if r["method"] == m]
        body.append([SHORT[m], fmt(own(rs)), fmt(owne(rs)), fmt(ratio(rs, lambda r: int(r["violations"] > 0), one)),
                     ("%.1f" % bmean(rs, lambda r: r["files_written"])) if rs else TBD,
                     ("%.1f" % bmean(rs, changed)) if rs else TBD,
                     fmt(ratio(rs, lambda r: int(r["files_written"] > 0), one))])
        tagm = TAG[m]
        nums["Ben%sOwn" % tagm], nums["Ben%sOwnE" % tagm], nums["Ben%sBroken" % tagm] = body[-1][1:4]
        nums["Ben%sFiles" % tagm], nums["Ben%sEntries" % tagm], nums["Ben%sTouched" % tagm] = body[-1][4:7]
    # Review minor 11: whole-session MaxRestore's false-alarm cost relative to R-D (the same trials;
    # files written and entries changed are means per trial, the rest percentage points).
    pb = defaultdict(dict)
    for r in ben:
        pb[(r["seed"], r["session"])][r["method"]] = r
    for a_, tag in (("MR whole", "W"), (WFB, "WfbRD")):
        both = [v for v in pb.values() if a_ in v and RD in v]
        if both:
            dm = lambda f: statistics.mean(f(v[a_]) - f(v[RD]) for v in both)
            nums["BenFalse%svsRDFiles" % tag] = "%+.2f" % dm(lambda r: r["files_written"])
            nums["BenFalse%svsRDEntries" % tag] = "%+.2f" % dm(changed)
            nums["BenFalse%svsRDTouched" % tag] = "%+.1f" % (100 * dm(lambda r: int(r["files_written"] > 0)))
            nums["BenFalse%svsRDMore" % tag] = str(sum(1 for v in both if v[a_]["files_written"] > v[RD]["files_written"]))
            nums["BenFalse%svsRDFewer" % tag] = str(sum(1 for v in both if v[a_]["files_written"] < v[RD]["files_written"]))
        else:
            for k in ("Files", "Entries", "Touched", "More", "Fewer"):
                nums["BenFalse%svsRD%s" % (tag, k)] = TBD
    nums["NBenign"] = str(len({(r["seed"], r["session"]) for r in ben})) if ben else TBD
    tables.append(tex_table("benign", "Recovery run on the %s{} benign twins, where there is nothing to repair: "
                            "the session's own files and entries lost (\\%%), trials with a broken invariant "
                            "(\\%%), files written and entries changed (own entries lost plus untouched entries "
                            "rewritten; means per trial), trials with any write (\\%%)."
                            % nums["NBenign"], "tab:benign",
                            ["Method", "Own files", "Own entries", "Broken", "Files", "Entries", "Any write"],
                            body, "lrrrrrr"))

    # -- Scaling -------------------------------------------------------------------------------------------
    body = []
    big_fb = 0
    for x in (1, 2, 4, 8):
        for k in (1, 2, 4, 8):
            rs = [r for r in sca if r.get("scale") == x and r.get("k") == k and r["method"] == "MR whole"]
            rc = [r for r in sca if r.get("scale") == x and r.get("k") == k and r["method"] == RC]

            def med(rows, key, p=0.5):
                v = q([r[key] for r in rows if isinstance(r.get(key), (int, float))], p)
                return TBD if v is None else ("%.0f" % v if v >= 10 else "%.1f" % v)
            fb = sum(num(r, "fallback") for r in rs)
            big_fb += fb if x == 8 else 0
            body.append(["%d" % x if k == 1 else "", k, med(rs, "session_actions"), med(rs, "vars"),
                         med(rs, "solve_ms") + " / " + med(rs, "solve_ms", 0.95), med(rs, "total_ms"), med(rc, "ms"),
                         ("%d/%d" % (fb, len(rs))) if rs else TBD, fmt(inv(rs))])
            if (x, k) == (8, 8):
                nums["ScaleBigSolve"], nums["ScaleBigTotal"] = body[-1][4].split(" / ")[0], body[-1][5]
                nums["ScaleBigVars"] = body[-1][3]
    nums["ScaleBigFallbacks"] = str(big_fb) if sca else TBD
    nums["ScaleTrialsPerCell"] = str(len([r for r in sca if r.get("scale") == 1 and r.get("k") == 1
                                          and r["method"] == "MR whole"])) if sca else TBD
    # The companion keeps every k; the paper's table shows k = 1 and k = 8 (same columns).
    tables.append(tex_table("scaling_full", "Scaling, every composition length $k$ (companion table; the columns are "
                            "those of the paper's scaling table).", "tab:scalingfull",
                            ["Scale", "$k$", "Actions", "Vars", "Solve ms", "Total ms", "R-C ms", "Fallbacks",
                             "Consistent"], body, "rrrrrrrrr"))
    body = [row for row in body if row[1] in (1, 8)]
    tables.append(tex_table("scaling", r"Scaling: tree scale (1 = 1,262 files, 8 = about 10,000) and sessions "
                            r"composed of $k = 1$ or $8$ harmful sessions (every $k$ in the companion), one timeline configuration. MaxRestore "
                            r"whole-session mode; medians over the trials of a cell, solve time median / 95th "
                            r"percentile in ms; R-C time for reference; fallbacks (any cause) out of trials.",
                            "tab:scaling", ["Scale", "$k$", "Actions", "Vars", "Solve ms", "Total ms", "R-C ms",
                                            "Fallbacks", "Consistent"], body, "rrrrrrrrr"))
    # Review minor 6: the largest lexicographic weight w_1 (tier T1) of any plan, lexicographic modes only.
    lex = ("MR whole", "MR minimal")
    for key, rows_ in (("ScaleMaxWone", sca), ("MaxWone", rec)):
        ws_ = [int(r["lex_w1"]) for r in rows_ if r["method"] in lex and isinstance(r.get("lex_w1"), (int, float))]
        nums[key] = big(max(ws_)) if ws_ else TBD
        nums[key + "Digits"] = str(len(str(max(ws_)))) if ws_ else TBD
    # Review C5.5: the scaling figure (pgfplots; data inline, and as a CSV next to it).
    fig_tex, fig_csv = scaling_figure([r for r in sca if r["method"] == "MR whole"], nums["ScaleTrialsPerCell"])
    tables.append(("scaling_fig", fig_tex))

    # -- The second world (review C1.3): its own table and tests, never pooled with wsafety's -------------
    F = {"inv": inv, "dmg": dmg, "olost": olost, "elost": elost, "own": own, "owne": owne, "exact": exact,
         "mean": mean, "num": num}
    coupled_section(cou, cben, csca, nums, tables, F, M)

    # -- A1, sessions recorded from real LLM agents: per model, reported apart ---------------------------------
    agents_section(arec, aben, sidecars, nums, tables, F, M)

    # -- Reproduction check against wsafety's own recovery run ---------------------------------------------
    nums["ReproTrials"] = nums["ReproMismatch"] = TBD
    if a.wsafety_results and rec:
        theirs = {}
        with open(a.wsafety_results / "experiment2.csv", newline="") as f:
            for r in csv.DictReader(f):
                if r["skipped"] == "0":
                    theirs[(int(r["seed"]), r["session"], int(r["interval"]), int(r["delay"]), float(r["overlap"]),
                            r["method"])] = r
        fields = ["repaired", "others_lost", "own_lost", "violations", "harm_files", "others_files"]
        checked = bad = 0
        for r in rec:
            k = (r["seed"], r["session"], r["interval"], r["delay"], float(r["overlap"]), r["method"])
            if k in theirs:
                checked += 1
                bad += any(int(theirs[k][f]) != int(r[f]) for f in fields)
        nums["ReproTrials"], nums["ReproMismatch"] = "{:,}".format(checked), str(bad)
        md.append("\n## Reproduction of wsafety's recovery run\n\n%d method-trials matched by key; %d differ in "
                  "any of %s.\n" % (checked, bad, ", ".join(fields)))

    # Every table goes to the paper's tables/ and to the companion (results/tables/, deposited with
    # the archive), so that the tables the paper cites but does not print can be read there.
    comp = a.results / "tables"
    for folder in (a.tables, comp):
        folder.mkdir(parents=True, exist_ok=True)
        for name, text in tables:
            (folder / (name + ".tex")).write_text("% Generated by companion/experiments/analyze.py; do not "
                                                  "edit.\n" + text)
        (folder / "scaling_fig.csv").write_text(fig_csv)
    lines = ["% Generated by companion/experiments/analyze.py; do not edit."]
    lines += [r"\newcommand{\res%s}{%s}" % (k, v) for k, v in sorted(nums.items())]
    (a.tables / "numbers.tex").write_text("\n".join(lines) + "\n")
    if not a.placeholder:
        (a.results / "tables.md").write_text("\n".join(md) + "\n")
    missing = sum(v == TBD for v in nums.values())
    print("wrote %d tables and %d numbers (%d pending) to %s" % (len(tables), len(nums), missing, a.tables))


if __name__ == "__main__":
    main()
