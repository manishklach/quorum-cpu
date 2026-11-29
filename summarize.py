#!/usr/bin/env python3
"""Summarize paired overload trials produced by run.py."""
import argparse
import csv
from statistics import median

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("csv_path", help="results CSV from a single baseline run")
args = parser.parse_args()
loads = (1, 3, 5)
runs = {}
try:
    with open(args.csv_path, newline="") as stream:
        for row in csv.DictReader(stream):
            load = float(row["multiple"])
            if load not in loads:
                continue
            key = (load, float(row["service"]))
            trials = runs.setdefault(key, {})
            seed = int(row["seed"])
            if seed in trials:
                parser.error(f"duplicate row for load/service {key}, seed {seed}")
            trials[seed] = {name: float(row[name]) for name in
                            ("offered", "rejected", "expired", "goodput", "max_arrival_lag_ms")}
except (OSError, KeyError, ValueError, TypeError, csv.Error) as exc:
    parser.error(str(exc))

seeds = set().union(*(trial.keys() for trial in runs.values()))
for service in (0, 1):
    for load in loads:
        if not seeds or runs.get((load, service), {}).keys() != seeds:
            parser.error(f"incomplete paired trials for service {service} at {load}x")

print("svc load seeds  good/s  %of1x  rejected%  expired%  lag_med_ms  lag_max_ms")
for service in (0, 1):
    baseline = runs[1, service]
    for load in loads:
        trials = runs[load, service]
        rows = trials.values()
        good = median(r["goodput"] for r in rows)
        ratios = [trials[s]["goodput"] / baseline[s]["goodput"]
                  for s in seeds if baseline[s]["goodput"] > 0]
        relative = f"{100 * median(ratios):.1f}" if len(ratios) == len(seeds) else "n/a"
        offered = sum(r["offered"] for r in rows)
        def percentage(field):
            return f"{100 * sum(r[field] for r in rows) / offered:.1f}" if offered else "n/a"
        lag = [r["max_arrival_lag_ms"] for r in rows]
        print(f"{service:>3} {load:>3}x {len(seeds):>5} {good:>7.1f} {relative:>6} "
              f"{percentage('rejected'):>10} {percentage('expired'):>9} "
              f"{median(lag):>11.2f} {max(lag):>11.2f}")
