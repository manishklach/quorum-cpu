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
        reader = csv.DictReader(stream)
        has_counts = 'arrivals_late_50ms' in (reader.fieldnames or [])
        for row in reader:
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
            if has_counts:
                trials[seed]['arrivals_late_50ms'] = float(row['arrivals_late_50ms'])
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

lag_confounded = False
if has_counts:
    print("\nArrivals handled at least 50 ms late (both services)")
    print("load  seed  late/offered  affected")
    for load in loads:
        total_late = total_offered = 0
        for seed in sorted(seeds):
            rows = [runs[load, svc][seed] for svc in (0, 1)]
            late = int(sum(r["arrivals_late_50ms"] for r in rows))
            offered = int(sum(r["offered"] for r in rows))
            total_late += late
            total_offered += offered
            pct = f"{100 * late / offered:.3f}%" if offered else "n/a"
            print(f"{load}x  {seed:>5}  {late}/{offered}  {pct}")
        pct = f"{100 * total_late / total_offered:.3f}%" if total_offered else "n/a"
        print(f"{load}x    all  {total_late}/{total_offered}  {pct}")
        if load in (1, 5) and total_late:
            print(f"WARNING at {load}x: {total_late}/{total_offered} arrivals "
                  f"were at least 50 ms late ({pct}).")
            if total_late >= 2 and 100 * total_late >= total_offered:
                lag_confounded = True
else:
    print("Late-arrival counts unavailable in this older CSV.")

# Compare aggregate goodput within each trace seed before taking the median.
paired_ratios = []
for seed in seeds:
    base = sum(runs[1, svc][seed]["goodput"] for svc in (0, 1))
    overload = sum(runs[5, svc][seed]["goodput"] for svc in (0, 1))
    if base > 0:
        paired_ratios.append(overload / base)

if len(paired_ratios) != len(seeds):
    print("Aggregate 5x/1x: undefined; zero baseline goodput in a paired trial.")
    print("50% cliff threshold: unknown. Verdict: INCONCLUSIVE.")
else:
    ratio = median(paired_ratios)
    hit = ratio <= 0.5
    print(f"Aggregate 5x/1x (paired median): {ratio:.2%}")
    print(f"50% cliff threshold: {'HIT' if hit else 'NOT HIT'}")
    legacy_lag_unknown = not has_counts and any(
        row["max_arrival_lag_ms"] >= 50
        for load in (1, 5) for row in runs[load, 0].values()
    )
    if legacy_lag_unknown:
        print("Verdict: INCONCLUSIVE; older CSV lacks counts for observed high lag.")
    elif lag_confounded:
        print("Verdict: INCONCLUSIVE due to high arrival lag.")
    else:
        print("Verdict:", "CLIFF OBSERVED" if hit else "NO CLIFF OBSERVED")
