"""Recompute each p99 and perform the frozen exact randomization test offline."""
import csv,gzip,itertools,math,statistics,sys
from pathlib import Path
base=Path(sys.argv[1]);seeds=list(range(201,207))
logs={}
for s in seeds:
    reference=None
    for p in (1,2):
        values={}
        for c in ("TT","OT"):
            d=base/f"pass{p}-{s}-{c}"
            with gzip.open(d/"reads.csv.gz","rt") as f:rows=list(csv.DictReader(f))
            schedule=[(r["worker"],r["block"],r["due_ns"]) for r in rows]
            if reference is None:reference=schedule
            assert schedule==reference and len(rows)==8192
            lat=sorted(int(r["finish_ns"])-int(r["due_ns"]) for r in rows)
            values[c]=lat[math.ceil(.99*len(lat))-1]/1e6
            with (d/"cell.csv").open() as f:reported=next(csv.DictReader(f))
            assert abs(values[c]-float(reported["p99_ms"]))<1e-9
        logs[s,p]=math.log(values["TT"]/values["OT"])
        print(f"{s} pass {p}: TT {values['TT']:.6f} ms, OT {values['OT']:.6f} ms, ratio {math.exp(logs[s,p]):.4f}")
avg={s:(logs[s,1]+logs[s,2])/2 for s in seeds}
estimate=statistics.mean(avg.values())
pval=sum(abs(sum(a*b for a,b in zip(avg.values(),signs))/6)>=abs(estimate)-1e-14 for signs in itertools.product((-1,1),repeat=6))/64
ratio=math.exp(estimate)
loo=math.exp(statistics.mean(v for s,v in avg.items() if s!=205))
print(f"Aggregate ratio {ratio:.6f}; exact two-sided p={pval:.5f}; without seed 205 {loo:.6f}")
print("Same direction across passes:",sum(logs[s,1]*logs[s,2]>0 for s in seeds),"/ 6")
print("Frozen positive gate:",ratio>=1.10 and pval<=.05 and loo>1)
print("Symmetric reversal gate:",ratio<=1/1.10 and pval<=.05 and loo<1)
