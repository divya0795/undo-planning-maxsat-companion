"""The first full run and what the 2026-12-26 amendment changed (experiments/AGENT_SESSIONS.md, "Amendment
after the first full run"). Run from companion/ after analyze.py, on the laptop:

    python3 experiments/first_run.py            # writes ../tables/first_run.tex and results/first_run/changes.md

1. The first run's pre-registered A1 verdict, as macros \\resFirst<Name>, copied from the numbers the first
   run's analysis wrote (results/first_run/numbers.tex), so the paper never types them by hand.
2. For every trial and method of the first run (results/first_run/raw.tar.gz) and of the rerun
   (results/raw/), whether the committed tree and the exact flag are the same, by part. Only trials present
   in both are compared; any trial in one run alone is counted and reported.
"""
import argparse
import csv
import io
import re
import sys
import tarfile
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
FIRST = HERE / "results" / "first_run"

# The first run's A1 numbers the paper states (macro names of analyze.py, without \res).
KEEP = ["AgentAllMRWExact", "AgentAllRDExact", "AgentSesAllWvsRDWin", "AgentSesAllWvsRDLoss",
        "AgentSesAllWvsRDP", "AgentSesAllMvsRDWin", "AgentSesAllMvsRDLoss", "AgentDiscWRDAll"]
KEY = ("seed", "session", "interval", "delay", "overlap", "method")
csv.field_size_limit(sys.maxsize)


def first_macros():
    text = (FIRST / "numbers.tex").read_text()
    out = {}
    for name in KEEP:
        m = re.search(r"\\newcommand\{\\res%s\}\{(.*)\}\s*$" % name, text, re.M)
        if m is None:
            sys.exit("first_run.py: %s not in %s" % (name, FIRST / "numbers.tex"))
        out[name] = m.group(1)
    out["AgentVerdictAllWvsRD"] = verdict(out["AgentSesAllWvsRDWin"], out["AgentSesAllWvsRDLoss"],
                                          out["AgentSesAllWvsRDP"])
    return out


def verdict(wins: str, losses: str, p: str) -> str:
    """analyze.verdict on the first run's macros (Holm-adjusted p as analyze.ptxt printed it; A1 has no
    TOST, so never "matched")."""
    m = re.fullmatch(r"\$p\s*(<|=)\s*(?:10\^\{(-?\d+)\}|([0-9.eE+\-]+)(?:\\times\s*10\^\{(-?\d+)\})?)\$", p.strip())
    if m is None:
        sys.exit("first_run.py: cannot read the p-value %r" % p)
    val = 10.0 ** int(m.group(2)) if m.group(2) else float(m.group(3)) * 10.0 ** int(m.group(4) or 0)
    w, l_ = int(wins), int(losses)
    if val < 0.05 and w > l_:
        return "exceeded"
    if val < 0.05 and l_ > w:
        return "fell short of"
    return "could not be told apart from"


def part_of(path: str) -> str:
    """raw/<part dirs>/<cell>.csv -> the part, e.g. recovery, coupled/recovery, agents/recovery."""
    parts = Path(path).parts
    i = parts.index("raw")
    return "/".join(parts[i + 1:-1])


def rows_by_trial(files):
    out = {}
    for part, fh in files:
        for r in csv.DictReader(fh):
            if r.get("skipped") == "1" or r.get("method") in ("none", "trial-error"):
                continue
            out[(part,) + tuple(r.get(k, "") for k in KEY)] = (r.get("tree_digest", ""), r.get("exact", ""))
    return out


def first_rows():
    files = []
    with tarfile.open(FIRST / "raw.tar.gz") as tf:
        for m in tf.getmembers():
            if m.isfile() and m.name.endswith(".csv") and not Path(m.name).name.startswith("._"):
                files.append((part_of(m.name), io.TextIOWrapper(tf.extractfile(m), encoding="utf-8")))
        return rows_by_trial(files)


def rerun_rows():
    raw = HERE / "results" / "raw"
    return rows_by_trial((part_of(str(p)), open(p, newline="", encoding="utf-8")) for p in sorted(raw.rglob("*.csv")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tables", type=Path, default=HERE.parent / "tables")
    a = ap.parse_args()
    mac = first_macros()
    old, new = first_rows(), rerun_rows()
    common = set(old) & set(new)
    stat = defaultdict(lambda: [0, 0, 0])          # part -> [method-trials, tree changed, exact changed]
    for k in common:
        s = stat[k[0]]
        s[0] += 1
        s[1] += old[k][0] != new[k][0]
        s[2] += old[k][1] != new[k][1]
    only_old, only_new = len(set(old) - set(new)), len(set(new) - set(old))
    # The measure fix alone: tree the same, exact flag changed; which way, and for which methods.
    meas = [k for k in common if old[k][0] == new[k][0] and old[k][1] != new[k][1]]
    up = sum(new[k][1] in ("1", "True") for k in meas)
    mac["MeasureOnly"] = "{:,}".format(len(meas))
    mac["MeasureUp"] = "{:,}".format(up)
    mac["MeasureDown"] = "{:,}".format(len(meas) - up)
    mac["MeasureBaselines"] = "{:,}".format(sum(not k[-1].startswith("MR ") for k in meas))
    mac["TreeBaselines"] = "{:,}".format(sum(not k[-1].startswith("MR ") and old[k][0] != new[k][0] for k in common))
    group = {"Grid": lambda p: p in ("recovery", "benign", "scaling", "stress"),
             "Coupled": lambda p: p.startswith("coupled"), "Agents": lambda p: p.startswith("agents")}
    for g, f in group.items():
        tot = [sum(stat[p][i] for p in stat if f(p)) for i in range(3)]
        mac["Changed%sTrees" % g] = "{:,}".format(tot[1])
        mac["Changed%sExact" % g] = "{:,}".format(tot[2])
        mac["Changed%sAll" % g] = "{:,}".format(tot[0])
    mac["ChangedOnlyOne"] = "{:,}".format(only_old + only_new)
    a.tables.mkdir(parents=True, exist_ok=True)
    lines = ["% Generated by companion/experiments/first_run.py; do not edit."]
    lines += ["\\newcommand{\\resFirst%s}{%s}" % (k, v) for k, v in sorted(mac.items())]
    (a.tables / "first_run.tex").write_text("\n".join(lines) + "\n")
    md = ["# First run against the rerun (method-trials; tree = committed tree digest, exact = the exact flag)", "",
          "| Part | Method-trials in both | Tree changed | Exact changed |", "|---|---:|---:|---:|"]
    md += ["| %s | %d | %d | %d |" % (p, *stat[p]) for p in sorted(stat)]
    md += ["", "Method-trials in only one run: %d (first run only %d, rerun only %d)." % (only_old + only_new,
                                                                                       only_old, only_new)]
    md += ["", "Exact flag changed with the same tree (the measure fix alone): %s method-trials, %s from 0 to 1 and "
           "%s from 1 to 0; %s of them for a method other than MaxRestore. Trees changed for a method other than "
           "MaxRestore: %s." % (mac["MeasureOnly"], mac["MeasureUp"], mac["MeasureDown"], mac["MeasureBaselines"],
                                mac["TreeBaselines"])]
    (FIRST / "changes.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
