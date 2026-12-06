#!/usr/bin/env python3
"""Turns results.csv into: pass/fail matrix, mean/std/min/max table, and a throughput chart.
   python3 runner/summarize.py [--csv results/results.csv] [--size 100]
Outputs (in results/): summary.csv, matrix.md, throughput_<size>MB.png"""
import argparse, csv, os, statistics as st
from collections import defaultdict, Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser()
ap.add_argument("--csv", default=os.path.join(ROOT, "results", "results.csv"))
ap.add_argument("--size", type=int, default=100, help="file size (MB) used for the chart")
a = ap.parse_args()
outdir = os.path.dirname(a.csv)

rows = list(csv.DictReader(open(a.csv)))
def f(x):
    try: return float(x)
    except (TypeError, ValueError): return None
def stats(vals):
    vals = [v for v in vals if v is not None]
    if not vals: return ("", "", "", "")
    return (round(st.mean(vals), 4), round(st.stdev(vals), 4) if len(vals) > 1 else 0.0,
            round(min(vals), 4), round(max(vals), 4))

g = defaultdict(list)
for r in rows:
    g[(r["scenario"], r["helper"], r["mode"], int(r["size_mb"]), r["rtt_ms"], r["loss_pct"])].append(r)
hdr = ["scenario", "helper", "mode", "size_mb", "rtt_ms", "loss_pct", "runs", "ok_runs",
       "thr_mean", "thr_std", "thr_min", "thr_max", "setup_mean_s", "total_mean_s",
       "syn_conns_mean", "ct_r1_mean", "ct_r2_mean", "failure_symptom"]
out = []
for k, rs in sorted(g.items()):
    ok = [r for r in rs if r["ok"] == "1"]
    thr = stats([f(r["throughput_mbps"]) for r in ok])
    setup = stats([f(r["data_setup_s"]) for r in ok])[0]
    tot = stats([f(r["total_s"]) for r in ok])[0]
    syn = stats([f(r["syn_conns"]) for r in rs])[0]
    c1 = stats([f(r["ct_r1"]) for r in rs])[0]
    c2 = stats([f(r["ct_r2"]) for r in rs])[0]
    errs = Counter(r["error"] for r in rs if r["ok"] != "1")
    sym = errs.most_common(1)[0][0] if errs else ""
    out.append(list(k) + [len(rs), len(ok), *thr, setup, tot, syn, c1, c2, sym])
with open(os.path.join(outdir, "summary.csv"), "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(hdr); w.writerows(out)
print("wrote summary.csv")

m = defaultdict(lambda: [0, 0, ""])
modes = ["active", "passive", "http"]
for r in rows:
    key = (r["scenario"], r["helper"])
    cell = m[(key, r["mode"])]
    cell[1] += 1
    if r["ok"] == "1": cell[0] += 1
    elif not cell[2]: cell[2] = r["error"]
keys = sorted({k for k, _ in m})
lines = ["| Scenario | Helper | Active | Passive | HTTP |", "|---|---|---|---|---|"]
for key in keys:
    cells = []
    for md in modes:
        if (key, md) not in m: cells.append("-"); continue
        okc, tot, err = m[(key, md)]
        cells.append(f"PASS ({okc}/{tot})" if okc == tot else (f"FAIL (0/{tot}): {err[:45]}" if okc == 0 else f"PARTIAL ({okc}/{tot})"))
    lines.append(f"| {key[0]} | {key[1]} | " + " | ".join(cells) + " |")
open(os.path.join(outdir, "matrix.md"), "w").write("\n".join(lines) + "\n")
print("\n".join(lines))

try:
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    scen = sorted({r["scenario"] for r in rows})
    fig, ax = plt.subplots(figsize=(9, 4.5)); wd = 0.25
    for i, md in enumerate(modes):
        ys = []
        for s in scen:
            v = [f(r["throughput_mbps"]) for r in rows if r["scenario"] == s and r["mode"] == md
                 and r["ok"] == "1" and int(r["size_mb"]) == a.size]
            v = [x for x in v if x is not None]
            ys.append(st.mean(v) if v else 0)
        ax.bar([x + i * wd for x in range(len(scen))], ys, wd, label=md)
    ax.set_xticks([x + wd for x in range(len(scen))]); ax.set_xticklabels(scen, rotation=15)
    ax.set_ylabel("Mbit/s (mean of successful runs)"); ax.set_title(f"Throughput, {a.size} MB file (0 = failed / not run)")
    ax.legend(); fig.tight_layout()
    p = os.path.join(outdir, f"throughput_{a.size}MB.png"); fig.savefig(p, dpi=150); print("wrote", p)
except ImportError:
    print("matplotlib missing: sudo apt install python3-matplotlib")
