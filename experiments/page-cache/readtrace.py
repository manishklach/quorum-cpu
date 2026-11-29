"""Read Linux syscall tracepoints through perf_event_open, scoped to worker TIDs."""
import ctypes
import fcntl
import mmap
import os
import pathlib
import platform
import re
import struct

BASE = pathlib.Path("/sys/kernel/tracing/events/syscalls")
libc = ctypes.CDLL(None, use_errno=True)
PAGE = os.sysconf("SC_PAGE_SIZE")
CAPACITY = PAGE * 256

class Ring:
    def __init__(self, tid, event):
        path = BASE / event
        attr = bytearray(128)
        # PERF_TYPE_TRACEPOINT, sample period 1, PERF_SAMPLE_TIME | PERF_SAMPLE_RAW.
        struct.pack_into("IIQQQ", attr, 0, 2, len(attr), int((path/"id").read_text()), 1, 0x404)
        struct.pack_into("Q", attr, 40, 1)  # initially disabled
        buf = (ctypes.c_char * len(attr)).from_buffer(attr)
        number = {"aarch64": 241, "x86_64": 298}[platform.machine()]
        self.fd = libc.syscall(number, ctypes.byref(buf), tid, -1, -1, 8)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), event)
        self.mem = mmap.mmap(self.fd, PAGE+CAPACITY, mmap.MAP_SHARED, mmap.PROT_READ|mmap.PROT_WRITE)
        self.tail = 0
        self.enter = event == "sys_enter_pread64"
        field = "pos" if self.enter else "ret"
        self.offset = int(re.search(r"\b"+field+r";\s*offset:(\d+)", (path/"format").read_text())[1])
        fcntl.ioctl(self.fd, 0x2400, 0)  # PERF_EVENT_IOC_ENABLE

    def read(self):
        # Called with workers idle at an epoch barrier.
        head = struct.unpack_from("Q", self.mem, 1024)[0]
        if head-self.tail > CAPACITY:
            raise RuntimeError("perf ring overflow")
        start = self.tail % CAPACITY
        size = head-self.tail
        first = min(size, CAPACITY-start)
        data = self.mem[PAGE+start:PAGE+start+first] + self.mem[PAGE:PAGE+size-first]
        self.tail = head
        struct.pack_into("Q", self.mem, 1032, head)
        result = []
        i = 0
        while i < len(data):
            kind, _, length = struct.unpack_from("IHH", data, i)
            if kind == 2: raise RuntimeError("lost trace samples")
            if kind == 9:
                stamp = struct.unpack_from("Q", data, i+8)[0]
                value = struct.unpack_from("q", data, i+20+self.offset)[0]
                result.append((stamp,value))
            i += length
        return result

    def close(self):
        self.mem.close()
        os.close(self.fd)

class ReaderTrace:
    def __init__(self, tids):
        self.rings = [(Ring(t,"sys_enter_pread64"),Ring(t,"sys_exit_pread64")) for t in tids]

    def scores(self, block_size, count, expected):
        ranges = [[] for _ in range(count)]
        for entry, exit_event in self.rings:
            starts, ends = entry.read(), exit_event.read()
            if len(starts)!=expected or len(ends)!=expected: raise RuntimeError("incomplete epoch trace")
            for (start,pos),(end,n) in zip(starts,ends):
                if n!=block_size or end<start: raise RuntimeError("invalid read pair")
                ranges[pos//block_size].append((start,end))
        # Attribute the overlapping part of each reader's syscall to shared waiting.
        # This measures overlap, not proof of an individual page fault.
        scores = []
        for reads in ranges:
            events = sorted((t,delta) for start,end in reads for t,delta in ((start,1),(end,-1)))
            active = last = score = 0
            for t,delta in events:
                if active>=2: score += active*(t-last)
                active += delta
                last=t
            scores.append(score)
        return scores

    def close(self):
        for a,b in self.rings: a.close(); b.close()
