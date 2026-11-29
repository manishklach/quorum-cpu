"""Analyze the balanced, paired post-shift trials. Usage: python3 analyze_shift.py epochs.csv"""
import csv, random, sys
from statistics import median
ARMS = ("stock", "tracer", "oracle", "stock-traced")

with open(sys.argv[1]) as f:
    data={(int(r["seed"]),r["arm"],int(r["epoch"])):r for r in csv.DictReader(f)}
seeds=range(201,207)
assert len(data)==len(seeds)*len(ARMS)*4
def vals(arm,epoch,field):
    return [float(data[s,arm,epoch][field]) for s in seeds]

print("epoch arm           p99_ms   reads/s  burst_pins_%  update_ms  score_ms")
for epoch in range(4):
    for arm in ARMS:
        p99,rate,correct,update,score=[median(vals(arm,epoch,k)) for k in ("p99_ms","reads_per_s","pinned_burst","update_ms","trace_score_ms")]
        precision=f"{100*correct/256:.1f}" if arm in ("tracer","oracle") else "-"
        print(f"{epoch:>5} {arm:12} {p99:7.3f} {rate:9.1f} {precision:>12} {update:10.2f} {score:9.2f}")
for epoch in (2,3):
    a=vals("stock",epoch,"p99_ms")
    for arm in ("tracer","oracle","stock-traced"):
        gains=[100*(1-y/x) for x,y in zip(a,vals(arm,epoch,"p99_ms"))]
        rng=random.Random(1881)
        boot=sorted(median(rng.choices(gains,k=len(gains))) for _ in range(10000))
        print(f"epoch {epoch} {arm} paired p99 reduction vs stock: {median(gains):.2f}% (exploratory 95% bootstrap {boot[249]:.2f} to {boot[9749]:.2f}%).")

