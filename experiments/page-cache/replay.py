"""Cross frozen pin histories with frozen final selections for six paired traces."""
import base64
import csv
import ctypes
import gzip
import json
import mmap
import os
import random
import time
from contextlib import ExitStack
from pathlib import Path
from shiftbench import B, N, W, K, DATA, CG, ReaderTrace, worker, keeper, spawn, trial

def snapshot(mapping):
    # mincore inspects residency without touching the mapped data.
    size = len(mapping)
    n = size // mmap.PAGESIZE
    vec = (ctypes.c_ubyte*n)()
    addr = ctypes.addressof(ctypes.c_char.from_buffer(mapping))
    libc = ctypes.CDLL(None,use_errno=True)
    if libc.mincore(ctypes.c_void_p(addr),ctypes.c_size_t(size),vec):
        raise OSError(ctypes.get_errno(),"mincore")
    return bytes(v & 1 for v in vec)

def replay(seed, cell, pins, reads, summaries, snapshots, diagnostic=None):
    history, final = cell
    CG.mkdir()
    (CG/"memory.max").write_text(str(64*1024*1024))
    (CG/"memory.swap.max").write_text("0")
    labels=list(range(2*N));random.Random(seed).shuffle(labels)
    with DATA.open("r+b") as f, mmap.mmap(f.fileno(),0) as m:
        for attempt in range(10):
            os.posix_fadvise(f.fileno(),0,0,os.POSIX_FADV_DONTNEED)
            if not any(snapshot(m)): break
            time.sleep(.1)
        else: raise RuntimeError("could not establish cold residency")
        workers=[spawn(worker,w,seed,labels,True) for w in range(W)]
        helper=spawn(keeper)
        trace=None
        try:
            if diagnostic is None:
                trace=ReaderTrace([p.pid for p,c in workers])
            else:
                diagnostic.prepare([p.pid for p,c in workers])
            for epoch in range(4):
                for _,c in workers: assert c.recv()=="ready"
                due=time.monotonic_ns()+700_000_000
                selected=set(pins[history if epoch<3 else final][epoch])
                if epoch==3:
                    if diagnostic is not None: diagnostic.start()
                    before=snapshot(m)
                start=time.monotonic_ns()
                helper[1].send(selected);assert helper[1].recv()=="ok"
                update_ms=(time.monotonic_ns()-start)/1e6
                if epoch==3: after=snapshot(m)
                assert time.monotonic_ns()<due-10_000_000
                if epoch==3 and diagnostic is not None: diagnostic.mark(due)
                for _,c in workers:c.send(due)
                groups=[c.recv() for _,c in workers]
                if trace: trace.scores(B,2*N,2*N)
                if epoch==3 and diagnostic is not None: diagnostic.stop()
                if epoch!=3: continue
                lat=[]
                for w,group in enumerate(groups):
                    for block,scheduled,entered,finished in group:
                        reads.writerow([seed,cell,w,block,scheduled-due,entered-due,finished-due])
                        lat.append((finished-scheduled)/1e6)
                for label,state in [("before",before),("after",after)]:
                    snapshots.write(json.dumps(dict(seed=seed,cell=cell,when=label,page_bytes=mmap.PAGESIZE,
                        pages_b64=base64.b64encode(state).decode()))+"\n")
                order=sorted(lat)
                summaries.writerow([seed,cell,len(lat),order[(99*len(lat)+99)//100-1],update_ms,sum(before),sum(after)])
        finally:
            if trace:trace.close()
            for p,c in [*workers,helper]:p.terminate();p.join();c.close()
            CG.rmdir()

def main():
    with DATA.open("xb") as f:
        for _ in range(2*N):f.write(os.urandom(B))
        f.flush();os.fsync(f.fileno())
    try:
        with ExitStack() as stack:
            def table(path,header):
                f=stack.enter_context(open(path,"x",newline=""))
                w=csv.writer(f);w.writerow(header.split());return w
            capture=table("capture.csv","seed arm epoch pinned pinned_burst p99_ms reads_per_s update_ms trace_score_ms reads")
            result=table("cells.csv","seed cell reads p99_ms update_ms pages_before pages_after")
            raw=csv.writer(stack.enter_context(gzip.open("reads.csv.gz","xt",compresslevel=3,newline="")))
            raw.writerow("seed cell worker block due_ns enter_ns finish_ns".split())
            states=stack.enter_context(gzip.open("residency.jsonl.gz","xt"))
            pinfile=stack.enter_context(open("pins.jsonl","x"))
            for seed in range(201,207):
                pins={"T":[],"O":[]}
                for key,arm in [("T","tracer"),("O","oracle")]:
                    trial(seed,arm,capture,pins[key])
                    assert len(pins[key])==4 and all(len(x)==K for x in pins[key])
                pinfile.write(json.dumps(dict(seed=seed,pins=pins))+"\n");pinfile.flush()
                cells=["TT","TO","OT","OO"];random.Random(701+seed).shuffle(cells)
                for cell in cells:
                    replay(seed,cell,pins,raw,result,states)
                    print(seed,cell,flush=True)
    finally:DATA.unlink()

if __name__=="__main__":main()
