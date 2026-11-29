#!/usr/bin/env python3
"""Linux buffered-read benchmark. Run as root on a disposable cgroup-v2 host."""
import argparse, csv, ctypes, hashlib, json, math, mmap, multiprocessing as mp
import os, pathlib, random, resource, statistics, subprocess, sys, time

BLOCK = 65536
N = 512  # blocks per class
READERS = 8
STEP = 6_000_000  # each worker issues two requests every 6 ms
DATA = pathlib.Path("/var/tmp/pcache-experiment.data")
CG = pathlib.Path("/sys/fs/cgroup/pcache-experiment")
ARMS = ["stock", "popularity", "oracle"]
clock = time.monotonic_ns

def physical():
    return int(next(line.split()[1] for line in pathlib.Path("/proc/self/io").read_text().splitlines() if line.startswith("read_bytes:")))

def read_worker(worker, seed, probe, phase, gate, tzero, conn):
    fd = os.open(DATA, os.O_RDONLY)
    os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_RANDOM)
    # Shared burst order; independent permutations spread the equally popular other class.
    schedule = []
    for epoch in range(3):
        burst = list(range(N))
        spread = list(range(N))
        random.Random(seed*100 + epoch).shuffle(burst)
        random.Random(seed*10000 + worker*10 + epoch).shuffle(spread)
        flip = phase and epoch == 2
        for i in range(N):
            t = (epoch*N+i)*STEP
            schedule.append((t, burst[i] + (0 if flip else N), True))
            schedule.append((t + STEP//3 + worker*100000, spread[i] + (N if flip else 0), False))
    gate.wait()
    results=[]
    events = [(0,0,True)] if probe else schedule
    for i,(offset,block,is_burst) in enumerate(events):
        due=tzero.value+offset
        wait=due-clock()
        if wait>0: time.sleep(wait/1e9)
        start=clock()
        os.pread(fd,BLOCK,block*BLOCK)
        end=clock()
        if probe or i>=4*N: results.append((due,start,end))
        if i==4*N-1: before=physical()
    conn.send((results,physical()-(0 if probe else before)))
    conn.close()
    os.close(fd)

def trial(arm,seed,probe,phase):
    os.sched_setaffinity(0,range(8))
    fd=os.open(DATA,os.O_RDWR)
    os.posix_fadvise(fd,0,0,os.POSIX_FADV_DONTNEED)
    # Shared training trace has equal frequency for all blocks; seeded tie-break.
    pool=list(range(N,2*N) if arm=="oracle" else range(2*N))
    random.Random(80001).shuffle(pool)
    if arm!="stock":
        resource.setrlimit(resource.RLIMIT_MEMLOCK,(resource.RLIM_INFINITY,resource.RLIM_INFINITY))
        mapping=mmap.mmap(fd,0)
        base=ctypes.addressof(ctypes.c_char.from_buffer(mapping))
        libc=ctypes.CDLL(None,use_errno=True)
        for block in pool[:256]:
            if libc.mlock(ctypes.c_void_p(base+block*BLOCK),ctypes.c_size_t(BLOCK)):
                raise OSError(ctypes.get_errno(),"mlock")
    gate=mp.Barrier(READERS+1)
    tzero=mp.Value("q",0)
    procs=[]; pipes=[]
    for worker in range(READERS):
        recv,send=mp.Pipe(False)
        p=mp.Process(target=read_worker,args=(worker,seed,probe,phase,gate,tzero,send))
        p.start();send.close();pipes.append(recv);procs.append(p)
    while gate.n_waiting!=READERS:
        if any(p.exitcode is not None for p in procs): raise RuntimeError("worker startup failed")
        time.sleep(.005)
    tzero.value=clock()+50_000_000
    gate.wait()
    rows=[]; io=0
    for pipe in pipes:
        records,n=pipe.recv();rows.extend(records);io+=n
    for p in procs:p.join();assert p.exitcode==0
    end_to_end=sorted((end-due)/1e6 for due,start,end in rows)
    starts=sorted(start for due,start,end in rows)
    earliest_end=min(end for due,start,end in rows)
    return dict(arm=arm,seed=seed,phase=phase,n=len(rows),
                p99_ms=end_to_end[math.ceil(.99*len(rows))-1],
                throughput=len(rows)*1e9/(max(end for _,_,end in rows)-min(due for due,_,_ in rows)),
                read_wait_ms=sum((end-start)/1e6 for _,start,end in rows),
                physical_bytes=io,early_readers=sum(start<earliest_end for start in starts),
                memory_peak=int((CG/"memory.peak").read_text()))

def run():
    with DATA.open("xb") as f:
        for i in range(2*N): f.write(os.urandom(BLOCK))
        f.flush();os.fsync(f.fileno())
    try:
        out=pathlib.Path("trials.csv")
        with out.open("x",newline="") as f:
            writer=None
            for seed in range(8):
                probe=seed==0
                phase=seed==7
                arms=["stock"] if probe else ARMS[seed%3:]+ARMS[:seed%3]
                for arm in arms:
                    CG.mkdir()
                    try:
                        (CG/"memory.max").write_text(str(64*1024*1024))
                        (CG/"memory.swap.max").write_text("0")
                        proc=subprocess.run([sys.executable,__file__,"trial",arm,str(seed)],check=True,capture_output=True,text=True)
                        row=json.loads(proc.stdout)
                    except subprocess.CalledProcessError as e:
                        raise RuntimeError(e.stderr) from e
                    finally: CG.rmdir()
                    if writer is None:
                        writer=csv.DictWriter(f,fieldnames=row);writer.writeheader()
                    writer.writerow(row);f.flush()
                    if probe and (row["early_readers"]<2 or row["physical_bytes"]!=BLOCK):
                        raise RuntimeError("Cold probe failed: "+str(row))
    finally: DATA.unlink()

if __name__=="__main__":
    if len(sys.argv)==1:run()
    else:
        (CG/"cgroup.procs").write_text(str(os.getpid()))
        seed=int(sys.argv[3])
        print(json.dumps(trial(sys.argv[2],seed,seed==0,seed==7)))
