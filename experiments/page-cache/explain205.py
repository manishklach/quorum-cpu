"""Analyze saved seed-205 diagnostic data. Usage: python explain205.py RESULT_DIR"""
import base64, csv, gzip, json, math, random, re, sys
from collections import Counter, defaultdict
from pathlib import Path

root=Path(sys.argv[1])
def reads(cell,mode):
    with gzip.open(root/(cell+"-"+mode)/"reads.csv.gz","rt") as f:
        return {(int(r["worker"]),int(r["block"]),int(r["due_ns"])):
                (int(r["enter_ns"]),int(r["finish_ns"])) for r in csv.DictReader(f)}

def p99(values):
    return sorted(values)[math.ceil(.99*len(values))-1]

def initial(cell):
    with gzip.open(root/(cell+"-on")/"states.jsonl.gz","rt") as f:
        row=next(r for r in map(json.loads,f) if r["when"]=="after")
    raw=base64.b64decode(row["pages_b64"]);width=65536//row["page_bytes"]
    return {b for b in range(1024) if all(raw[b*width:(b+1)*width])}

def evidence(cell):
    folder=root/(cell+"-on")
    meta=json.loads((folder/"metadata.json").read_text())
    for stats in meta["stats"].values():
        assert not any(int(v) for v in re.findall(r"(?:overrun|dropped events): (\d+)",stats))
    # EC2 root NVMe partition and ext4 extent map. Units: 512-byte sectors.
    partition=int(re.search(r"nvme0n1p1\s+(\d+)\s+259:1",(root/"devices.txt").read_text())[1])
    extents=[tuple(map(int,m)) for m in re.findall(r"^\s*\d+:\s*(\d+)\.\.\s*(\d+):\s*(\d+)\.\.",(root/"extents.txt").read_text(),re.M)]
    assert sum(end-first+1 for first,end,_ in extents)==131072
    event_pattern=re.compile(r"-(\d+)\s+\[\d+\].*?\s(\d+\.\d+): (.*)")
    changes=defaultdict(lambda:defaultdict(list)); waits=defaultdict(list); pending={}
    relative=meta["due_ns"]; mark=meta["post_snapshot_ns"]-relative
    tids=set(meta["tids"]);stack=None
    with gzip.open(folder/"events.txt.gz","rt") as lines:
        for line in lines:
            if line.startswith(" => "):
                if stack is not None: stack["frames"].append(line.strip()[3:])
                continue
            stack=None
            m=event_pattern.search(line)
            if not m:continue
            tid=int(m[1]);t=round(float(m[2])*1e9)-relative;msg=m[3]
            if t<mark:continue
            if msg.startswith("mm_filemap_"):
                offset,order=map(int,re.search(r"ofs=(\d+) order=(\d+)",msg).groups())
                kind="del" if "delete_from" in msg else "add"
                for b in range(offset//65536,(offset+4096*(1<<order)-1)//65536+1):
                    changes[b][kind].append(t)
            elif msg.startswith("block_bio_queue:"):
                bio=re.search(r"259,0 R\S* (\d+) \+ (\d+)",msg)
                if not bio:continue
                sector,n=map(int,bio.groups());sector-=partition
                for lo,hi,phys in extents:
                    left=max(sector,phys);right=min(sector+n,phys+hi-lo+1)
                    if left<right:
                        for b in range((lo+left-phys)//128,(lo+right-1-phys)//128+1):
                            changes[b]["io"].append(t)
            elif msg.startswith("sched_switch:"):
                prev,state,nxt=re.search(r"prev_pid=(\d+).*prev_state=(\S+) ==> .*next_pid=(\d+)",msg).groups()
                prev,nxt=int(prev),int(nxt)
                if nxt in pending:
                    item=pending.pop(nxt);item["end"]=t;waits[nxt].append(item)
                if prev in tids:
                    pending[prev]=dict(start=t,state=state,frames=[],wake=None)
            elif msg.startswith("<stack trace>") and tid in pending:
                stack=pending[tid]
            elif msg.startswith("sched_wakeup:"):
                target=int(re.search(r" pid=(\d+)",msg)[1])
                if target in pending:pending[target]["wake"]=t
    return changes,waits,meta["tids"]

def main():
    folder=Path(__file__).resolve().parent
    pins=next(r["pins"]["T"][3] for r in map(json.loads,(folder/"sydney-replay/pins.jsonl").read_text().splitlines()) if r["seed"]==205)
    labels=list(range(1024));random.Random(205).shuffle(labels)
    eligible=set(labels[:512]).difference(pins)&initial("TT")&initial("OT")
    print(len(eligible),"initially fully resident unpinned burst blocks in both traced cells")
    for mode in ["off","on"]:
        arms={c:reads(c,mode) for c in ("TT","OT")}
        assert arms["TT"].keys()==arms["OT"].keys() and len(arms["TT"])==8192
        q={c:p99([end-k[2] for k,(_,end) in rows.items()]) for c,rows in arms.items()}
        print(mode, "p99 ms TT, OT, gap:",*(round(v/1e6,6) for v in (q["TT"],q["OT"],q["TT"]-q["OT"])))
    counts=Counter()
    with (root/"crossings.csv").open("w",newline="") as out:
        w=csv.writer(out);w.writerow("only worker block due_ns latency_us class removed_before_first_entry folio_wait_us runnable_us lock_wait_us".split())
        for c,other in [("TT","OT"),("OT","TT")]:
            changes,waits,tids=evidence(c)
            first={}
            for k,(entry,end) in arms[c].items():
                first[k[1]]=min(first.get(k[1],entry),entry)
            for key,(entry,end) in arms[c].items():
                worker,b,due=key
                if end-due<q["OT"] or arms[other][key][1]-due>=q["OT"] or b not in eligible:continue
                times=changes[b]
                removed=any(t<=end for t in times["del"])
                def overlap(ts):return any(first[b]-1000<=t<=end+1000 for t in ts)
                refill=overlap(times["add"]) and overlap(times["io"])
                folio=runnable=lock=0
                for wait in waits[tids[worker]]:
                    if wait["end"]<=entry:continue
                    if wait["start"]>=end:break
                    wake=wait["wake"] if wait["wake"] is not None else wait["end"]
                    if wait["state"].startswith("R"):wake=wait["start"]
                    slept=max(0,min(wake,end)-max(wait["start"],entry))
                    runnable+=max(0,min(wait["end"],end)-max(wake,entry))
                    if any("folio_wait" in f for f in wait["frames"]):folio+=slept
                    elif any("mutex" in f or "rwsem" in f for f in wait["frames"]):lock+=slept
                before_burst=any(t<first[b]-1000 for t in times["del"])
                if before_burst and refill and folio:kind="evicted_refill_folio_wait"
                elif removed and refill:kind="evicted_refill_no_wait_stack"
                elif removed:kind="evicted_other_timing"
                elif runnable>(end-entry)/2:kind="resident_runqueue_dominated"
                elif lock>(end-entry)/2:kind="resident_lock_dominated"
                else:kind="resident_unresolved"
                counts[c,kind]+=1
                w.writerow([c,worker,b,due,(end-due)/1000,kind,int(before_burst),folio/1000,runnable/1000,lock/1000])
    for kind in sorted({k for c,k in counts}):
        print(kind,"TT-only",counts["TT",kind],"OT-only",counts["OT",kind],"net",counts["TT",kind]-counts["OT",kind])
if __name__=="__main__":main()

