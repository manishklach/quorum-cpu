"""Reproduce the epoch-3 cross-seed comparisons using Python 3.10+."""
import csv
from pathlib import Path
from statistics import correlation

def ranks(values):
    return [1 + sum(y < x for y in values) + (values.count(x) - 1) / 2 for x in values]

with Path(__file__).with_name("epochs.csv").open() as f:
    rows = {(int(r["seed"]), r["arm"]): r for r in csv.DictReader(f) if r["epoch"] == "3"}

updates, stock_gaps, traced_gaps = [], [], []
print("seed  stock  traced-stock  tracer  oracle  update_ms  precision_pct")
for seed in range(201, 207):
    stock, control, tracer, oracle = [
        float(rows[seed, arm]["p99_ms"]) for arm in ("stock", "stock-traced", "tracer", "oracle")
    ]
    row = rows[seed, "tracer"]
    update = float(row["update_ms"])
    precision = 100 * int(row["pinned_burst"]) / int(row["pinned"])
    print(f"{seed}  {stock:.3f}  {control:.3f}  {tracer:.3f}  {oracle:.3f}  {update:.2f}  {precision:.1f}")
    updates.append(update)
    stock_gaps.append(tracer - stock)
    traced_gaps.append(tracer - control)
for label, gaps in [("stock", stock_gaps), ("stock-traced", traced_gaps)]:
    rho = correlation(ranks(updates), ranks(gaps))
    print(f"Tracer update time vs tracer-minus-{label} p99: Spearman rho = {rho:+.4f}")
