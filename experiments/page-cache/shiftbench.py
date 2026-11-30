"""Run as root on a disposable Linux cgroup-v2 host; output epochs.csv in cwd."""
import csv
import ctypes
import mmap
import multiprocessing as mp
import os
from pathlib import Path
import random
import resource
import time
from readtrace import ReaderTrace

B, N, W, K = 65536,512,8,256
STEP = 6_000_000
DATA = Path("/var/tmp/cache-shift.data")
CG = Path("/sys/fs/cgroup/cache-shift")
ARMS = ["stock","tracer","oracle","stock-traced"]

def join_group():
    (CG/"cgroup.procs").write_text(str(os.getpid()))

def worker(conn, w, seed, labels, detail=False):
    join_group()
    fd=os.open(DATA,os.O_RDONLY)
    os.posix_fadvise(fd,0,0,os.POSIX_FADV_RANDOM)
    for epoch in range(4):
        burst=labels[N:] if epoch<2 else labels[:N]
        spread=labels[:N] if epoch<2 else labels[N:]
        random.Random(seed*100+epoch).shuffle(burst)
        random.Random(seed*10000+w*10+epoch).shuffle(spread)
        conn.send("ready")
        start=conn.recv()
        records=[]
        detail_epoch = detail and epoch == 3
        for i in range(N):
            for delta,block in [(0,burst[i]),(STEP//3+w*100000,spread[i])]:
                due=start+i*STEP+delta
                wait=due-time.monotonic_ns()
                if wait>0: time.sleep(wait/1e9)
                if detail_epoch: entered=time.monotonic_ns()
                os.pread(fd,B,block*B)
                finished=time.monotonic_ns()
                records.append((block,due,entered,finished) if detail_epoch else finished-due)
        conn.send(records)
    conn.recv()  # keep perf targets live through final collection

def keeper(conn):
    join_group()
    resource.setrlimit(resource.RLIMIT_MEMLOCK,(resource.RLIM_INFINITY,resource.RLIM_INFINITY))
    fd=os.open(DATA,os.O_RDWR)
    os.posix_fadvise(fd,0,0,os.POSIX_FADV_RANDOM)
    m=mmap.mmap(fd,0)
    base=ctypes.addressof(ctypes.c_char.from_buffer(m))
    libc=ctypes.CDLL(None,use_errno=True)
    previous=set()
    while True:
        selected=conn.recv()
        if selected is None: return
        for func,blocks in [(libc.munlock,previous-selected),(libc.mlock,selected-previous)]:
            for block in sorted(blocks):
                if func(ctypes.c_void_p(base+block*B),ctypes.c_size_t(B)):
                    raise OSError(ctypes.get_errno(),"pin update")
        previous=selected
        conn.send("ok")

def spawn(fn,*args):
    local,remote=mp.Pipe()
    p=mp.Process(target=fn,args=(remote,*args));p.start();remote.close()
    return p,local

def trial(seed,arm,writer,record_pins=None):
    CG.mkdir()
    (CG/"memory.max").write_text(str(64*1024*1024))
    (CG/"memory.swap.max").write_text("0")
    fd=os.open(DATA,os.O_RDONLY)
    os.posix_fadvise(fd,0,0,os.POSIX_FADV_DONTNEED);os.close(fd)
    labels=list(range(2*N));random.Random(seed).shuffle(labels)
    tie=list(range(2*N));random.Random(12345).shuffle(tie)
    workers=[spawn(worker,w,seed,labels) for w in range(W)]
    helper=spawn(keeper);trace=None
    try:
        if arm in ("tracer","stock-traced"):
            trace=ReaderTrace([p.pid for p,c in workers])
        scores=[0]*(2*N)
        for epoch in range(4):
            for p,c in workers: assert c.recv()=="ready"
            burst=set(labels[N:] if epoch<2 else labels[:N])
            decision=time.monotonic()
            selected=set()
            if arm=="oracle": selected=set([b for b in tie if b in burst][:K])
            if arm=="tracer": selected=set(sorted(tie,key=scores.__getitem__,reverse=True)[:K])
            if record_pins is not None: record_pins.append(sorted(selected))
            helper[1].send(selected);assert helper[1].recv()=="ok"
            update_ms=(time.monotonic()-decision)*1000
            start=time.monotonic_ns()+50_000_000
            for p,c in workers:c.send(start)
            latencies=[c.recv() for p,c in workers]
            end=max(start+(N-1)*STEP+STEP//3+w*100000+r[-1] for w,r in enumerate(latencies))
            ordered=sorted(v for r in latencies for v in r)
            collect=time.monotonic()
            if trace:scores=trace.scores(B,2*N,2*N)
            writer.writerow([seed,arm,epoch,len(selected),len(selected&burst),ordered[(99*len(ordered)+99)//100-1]/1e6,len(ordered)*1e9/(end-start),update_ms,(time.monotonic()-collect)*1000,len(ordered)])
    finally:
        if trace:trace.close()
        for p,c in [*workers,helper]:
            p.terminate();p.join();c.close()
        CG.rmdir()

def main():
    with DATA.open("xb") as f:
        for _ in range(2*N):f.write(os.urandom(B))
        f.flush();os.fsync(f.fileno())
    try:
        with open("epochs.csv","x",newline="") as f:
            w=csv.writer(f);w.writerow(["seed","arm","epoch","pinned","pinned_burst","p99_ms","reads_per_s","update_ms","trace_score_ms","reads"])
            for j in range(6):
                arms=ARMS[j%4:]+ARMS[:j%4]
                for arm in arms:
                    trial(201+j,arm,w);f.flush()
    finally:DATA.unlink()

if __name__=="__main__": main()
