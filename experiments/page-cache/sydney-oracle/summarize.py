"""Print paired measurements from trials.csv; run beside the results."""
import csv, pathlib, statistics, random
root=pathlib.Path(__file__).resolve().parent
rows=list(csv.DictReader((root/"trials.csv").open()))
steady={(int(r["seed"]),r["arm"]):r for r in rows if 1<=int(r["seed"])<=6}
med=statistics.median
def values(arm,key):
    return [float(steady[seed,arm][key]) for seed in range(1,7)]
winner=min(["stock","popularity"],key=lambda a:med(values(a,"p99_ms")))
print("arm,median_trial_p99_ms,median_throughput_reads_per_sec,median_summed_read_wait_ms,median_physical_MiB")
for a in ("stock","popularity","oracle"):
    print(f"{a},{med(values(a,'p99_ms')):.3f},{med(values(a,'throughput')):.2f},{med(values(a,'read_wait_ms')):.1f},{med(values(a,'physical_bytes'))/2**20:.2f}")
def ratio(a,b,key):
    return [x/y for x,y in zip(values(a,key),values(b,key))]
gains=[100*(1-v) for v in ratio("oracle",winner,"p99_ms")]
rng=random.Random(123)
boots=sorted(med(rng.choices(gains,k=len(gains))) for _ in range(10000))
print(f"Stronger baseline: {winner}. Paired median p99 reduction: {med(gains):.2f}%; exploratory seed bootstrap 95% interval [{boots[249]:.2f}, {boots[9749]:.2f}]%.")
print(f"Paired median throughput retention: {100*med(ratio('oracle',winner,'throughput')):.2f}%")
for r in rows:
    if int(r["seed"])==7: print("Phase reversal:",r["arm"],"p99 ms",r["p99_ms"])
