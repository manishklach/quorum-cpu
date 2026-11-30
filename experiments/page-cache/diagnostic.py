"""Seed-205 syscall-time diagnostic. Run as root on a disposable Linux host."""
import csv
import gzip
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from replay import replay
from shiftbench import B, N, DATA

TRACE = Path("/sys/kernel/tracing/instances/cache205")
ADD = "filemap/mm_filemap_add_to_page_cache"
DELETE = "filemap/mm_filemap_delete_from_page_cache"

class Diagnostic:
    def __init__(self, enabled):
        self.enabled = enabled
        self.meta = {}

    def put(self, name, value):
        (TRACE/name).write_text(str(value))

    def event(self, name, condition=None):
        if condition:
            self.put("events/"+name+"/filter",condition)
        self.put("events/"+name+"/enable",1)

    def prepare(self, tids):
        self.meta["tids"] = tids
        if not self.enabled: return
        TRACE.mkdir()
        self.put("tracing_on",0)
        self.put("trace_clock","mono")
        self.put("buffer_size_kb",8192)
        file = DATA.stat()
        dev = os.major(file.st_dev)*2**20 + os.minor(file.st_dev)
        for event in (ADD,DELETE):
            self.event(event,f"i_ino == {file.st_ino} && s_dev == {dev}")
        for event in ["block/block_bio_queue","block/block_bio_complete"]:
            self.event(event)
        def pid_filter(field):
            return "("+" || ".join(f"{field} == {pid}" for pid in tids)+")"
        prev=pid_filter("prev_pid")
        self.event("sched/sched_switch",prev+" || "+pid_filter("next_pid"))
        self.event("sched/sched_wakeup",pid_filter("pid"))
        self.put("events/sched/sched_switch/trigger","stacktrace if prev_state != 0 && "+prev)

    def start(self):
        if self.enabled: self.put("tracing_on",1)

    def mark(self,due):
        self.meta.update(due_ns=due,post_snapshot_ns=time.monotonic_ns())

    def stop(self):
        if self.enabled:
            self.put("tracing_on",0)
            self.meta["stats"]={p.parent.name:p.read_text() for p in (TRACE/"per_cpu").glob("cpu*/stats")}
            with (TRACE/"trace").open("rb") as f,gzip.open("events.txt.gz","wb",compresslevel=3) as g:
                shutil.copyfileobj(f,g)
        Path("metadata.json").write_text(json.dumps(self.meta,indent=2))

    def close(self):
        if self.enabled and TRACE.exists():
            self.put("tracing_on",0)
            TRACE.rmdir()

def controls():
    d=Diagnostic(True)
    try:
        d.prepare([os.getpid()]); d.start()
        fd=os.open(DATA,os.O_RDONLY)
        os.posix_fadvise(fd,0,0,os.POSIX_FADV_DONTNEED)
        os.posix_fadvise(fd,0,0,os.POSIX_FADV_RANDOM)
        for tag in ("cold","warm"):
            d.put("trace_marker",tag+"_start")
            os.pread(fd,B,0)
            d.put("trace_marker",tag+"_end")
        d.put("trace_marker","drop_start")
        os.posix_fadvise(fd,0,B,os.POSIX_FADV_DONTNEED)
        os.close(fd);d.stop()
        with gzip.open("events.txt.gz","rt") as f:log=f.read()
        assert "mm_filemap_add_to_page_cache:" in log.split("cold_start")[1].split("cold_end")[0]
        assert "mm_filemap_add_to_page_cache:" not in log.split("warm_start")[1].split("warm_end")[0]
        assert "mm_filemap_delete_from_page_cache:" in log.split("drop_start")[1]
    finally:d.close()

def main():
    base=Path.cwd()
    pins=next(r["pins"] for r in map(json.loads,(base/"pins.jsonl").read_text().splitlines()) if r["seed"]==205)
    with DATA.open("xb") as f:
        for _ in range(2*N): f.write(os.urandom(B))
        f.flush(); os.fsync(f.fileno())
    try:
        out=base/"diagnostic-results";out.mkdir()
        (out/"extents.txt").write_text(subprocess.check_output(["filefrag","-b512","-v",DATA],text=True))
        (out/"devices.txt").write_text(subprocess.check_output(["lsblk","-o","NAME,START,MAJ:MIN"],text=True))
        (out/"control").mkdir();os.chdir(out/"control");controls()
        for cell,on in [("TT",False),("OT",True),("TT",True),("OT",False)]:
            dest=out/(cell+("-on" if on else "-off"));dest.mkdir();os.chdir(dest)
            d=Diagnostic(on)
            try:
                with gzip.open("reads.csv.gz","xt") as f,open("cell.csv","w") as g,gzip.open("states.jsonl.gz","xt") as h:
                    w=csv.writer(f);w.writerow("seed cell worker block due_ns enter_ns finish_ns".split())
                    v=csv.writer(g);v.writerow("seed cell reads p99_ms update_ms pages_before pages_after".split())
                    replay(205,cell,pins,w,v,h,diagnostic=d)
            finally:d.close()
            print(dest.name,flush=True)
    finally:os.chdir(base);DATA.unlink()

if __name__=="__main__":main()
