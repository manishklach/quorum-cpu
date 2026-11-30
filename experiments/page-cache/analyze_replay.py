"""Validate and summarize the saved paired replay. Usage: python analyze_replay.py RESULT_DIR"""
import base64
import csv
import gzip
import json
import math
import random
import statistics
import sys
from collections import defaultdict
from pathlib import Path

root=Path(sys.argv[1])
seeds=list(range(201,207))
cells=("TT","TO","OT","OO")
def p99(values):
    return sorted(values)[math.ceil(.99*len(values))-1]
def med(values):
    return statistics.median(values)

with (root/"cells.csv").open() as f:
    trials={(int(r["seed"]),r["cell"]):r for r in csv.DictReader(f)}
with (root/"pins.jsonl").open() as f:
    policies={row["seed"]:row["pins"] for row in map(json.loads,f)}
with gzip.open(root/"residency.jsonl.gz","rt") as f:
    states={(r["seed"],r["cell"],r["when"]):(r["page_bytes"],base64.b64decode(r["pages_b64"])) for r in map(json.loads,f)}
reads=defaultdict(list)
with gzip.open(root/"reads.csv.gz","rt") as f:
    for r in csv.DictReader(f):
        reads[int(r["seed"]),r["cell"]].append(tuple(int(r[k]) for k in ("worker","block","due_ns","enter_ns","finish_ns")))

keys={(s,c) for s in seeds for c in cells}
assert set(trials)==set(reads)==keys and len(states)==48
metrics=defaultdict(list)
print("seed   TT_ms   TO_ms   OT_ms   OO_ms   O/T final-set intersection")
for s in seeds:
    reference=None
    for c in cells:
        row=trials[s,c]
        records=reads[s,c]
        schedule=sorted(r[:3] for r in records)
        if reference is None: reference=schedule
        assert reference==schedule and len(records)==8192
        latency=[(end-due)/1e6 for _,_,due,_,end in records]
        assert abs(p99(latency)-float(row["p99_ms"]))<1e-9
        final=set(policies[s][c[1]][3])
        page_size,state=states[s,c,"after"]
        pages=65536//page_size
        assert len(final)==256 and all(all(state[b*pages:(b+1)*pages]) for b in final)
        cutoff=p99(latency)
        tail=[r for r in records if (r[-1]-r[2])/1e6>=cutoff]
        count=sum(r[1] in final for r in tail)
        metrics[c,"tail pinned pct"].append(100*count/len(tail))
        metrics[c,"resident MiB"].append(sum(state)*page_size/2**20)
        for part,lo,hi in [("early p99",0,768_000_000),("late p99",2_304_000_000,4_000_000_000)]:
            metrics[c,part].append(p99([(end-due)/1e6 for _,_,due,_,end in records if lo<=due<hi]))
    a,b,c,d=[float(trials[s,key]["p99_ms"]) for key in cells]
    overlap=len(set(policies[s]["T"][3])&set(policies[s]["O"][3]))
    print(f"{s}   {a:.3f}   {b:.3f}   {c:.3f}   {d:.3f}   {overlap}/256")
    for k,v in {"diagonal TT-OO":a-d,"history TT-OT":a-c,"history TO-OO":b-d,
                "selection TT-TO":a-b,"selection OT-OO":c-d,"interaction":a-b-c+d,
                "average history":(a-c+b-d)/2,"average selection":(a-b+c-d)/2}.items():
        metrics[k].append(v)
print("Contrasts in milliseconds; positive favors oracle. Paired medians; descriptive six-seed bootstrap intervals.")
for key,vals in metrics.items():
    if isinstance(key,tuple):continue
    rng=random.Random(42)
    boot=sorted(med(rng.choices(vals,k=6)) for _ in range(10000))
    print(f"{key:20}: {med(vals):+.3f} [{boot[249]:+.3f}, {boot[9749]:+.3f}]; positive in {sum(v>0 for v in vals)}/6")
for c in cells:
    print(c, ", ".join(f"{k}={med(metrics[c,k]):.3f}" for k in ("early p99","late p99","resident MiB","tail pinned pct")))

