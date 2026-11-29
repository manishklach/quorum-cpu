#!/usr/bin/env python3
"""Build the Linux baseline, calibrate 1x, then measure paired open-loop loads."""
import argparse
import csv
import pathlib
import random
import statistics
import subprocess

p = argparse.ArgumentParser()
p.add_argument("--seconds", type=int, default=15)
p.add_argument("--seeds", type=int, default=10)
p.add_argument("--cal-seconds", type=int, default=5)
p.add_argument("--out", default="results.csv")
a = p.parse_args()
if min(a.seconds, a.seeds, a.cal_seconds) < 1:
    p.error("durations and seeds must be positive")
root = pathlib.Path(__file__).resolve().parent
binary = root / "quorum-bench"
subprocess.run(["g++", "-O2", "-std=c++17", "-pthread", str(root/"bench.cpp"), "-o", str(binary)], check=True)

def run(rate, seconds, seed):
    out = subprocess.check_output([str(binary), str(rate), str(seconds), str(seed)], text=True, timeout=seconds+30)
    return [list(map(float, row)) for row in csv.reader(out.splitlines())]

def passes(rate):
    rows = [r for seed in (901,902) for r in run(rate, a.cal_seconds, seed)]
    ratio = sum(r[2] for r in rows)/max(1,sum(r[1] for r in rows))
    print(f"calibrate {rate:.1f} req/s: {ratio:.2%} on time", flush=True)
    return ratio >= .99

with open(a.out,"x",newline="") as f:
    w = csv.writer(f)
    w.writerow("capacity,multiple,seed,seconds,service,offered,on_time,rejected,expired,goodput,max_arrival_lag_ms,arrivals_late_50ms".split(","))
    lo,hi = 0,100
    while passes(hi):
        lo,hi = hi,hi*2
    for _ in range(6):
        mid=(hi+lo)/2
        if passes(mid): lo=mid
        else: hi=mid
    if lo==0: raise SystemExit("Could not establish capacity; inspect host load")
    print(f"Frozen capacity estimate: {lo:.2f} req/s",flush=True)
    totals={m:[] for m in (.5,1,3,5)}
    for seed in range(1,a.seeds+1):
        order=list(totals)
        random.Random(seed).shuffle(order)
        for m in order:
            rows=run(lo*m,a.seconds,seed)
            for row in rows:
                assert row[1]==sum(row[2:5])
                w.writerow([lo,m,seed,a.seconds,*row])
            f.flush()
            value=sum(r[5] for r in rows)
            totals[m].append(value)
            print(f"seed {seed:2}  {m}x  {value:.1f} on-time req/s",flush=True)
    for m,values in totals.items():
        relative=statistics.median(v/b for v,b in zip(values,totals[1]) if b)
        print(f"{m}x: median {statistics.median(values):.1f} on-time req/s; paired median {relative:.1%} of 1x")
