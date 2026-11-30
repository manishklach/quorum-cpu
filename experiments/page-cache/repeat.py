"""Execute the committed two-pass timing-only schedule from an empty result directory."""
import csv,gzip,json,os
from pathlib import Path
from diagnostic import Diagnostic
from replay import replay
from shiftbench import DATA,B,N

src=Path(__file__).resolve().parent
base=Path.cwd()
pins={r["seed"]:r["pins"] for r in map(json.loads,(src/"sydney-replay/pins.jsonl").read_text().splitlines())}
with DATA.open("xb") as f:
    for _ in range(2*N):f.write(os.urandom(B))
    f.flush();os.fsync(f.fileno())
try:
    with (src/"repeat_schedule.csv").open() as orders:
        for row in csv.DictReader(orders):
            seed=int(row["seed"]);cell=row["cell"]
            dest=base/f"pass{row['pass']}-{seed}-{cell}"
            dest.mkdir();os.chdir(dest)
            with gzip.open("reads.csv.gz","xt") as f,open("cell.csv","x") as g,gzip.open("states.jsonl.gz","xt") as h:
                w=csv.writer(f);w.writerow("seed cell worker block due_ns enter_ns finish_ns".split())
                v=csv.writer(g);v.writerow("seed cell reads p99_ms update_ms pages_before pages_after".split())
                replay(seed,cell,pins[seed],w,v,h,diagnostic=Diagnostic(False))
            print(dest.name,flush=True)
finally:os.chdir(base);DATA.unlink()
