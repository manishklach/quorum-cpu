"""Regenerate block-tail-crossings.csv from the four-cell replay, offline."""
import base64
import csv
import gzip
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path

root = Path(__file__).resolve().parent
reads = defaultdict(dict)
with gzip.open(root / "reads.csv.gz", "rt") as stream:
    for row in csv.DictReader(stream):
        group = reads[int(row["seed"]), row["cell"]]
        key = tuple(int(row[name]) for name in ("worker", "block", "due_ns"))
        assert key not in group
        group[key] = int(row["finish_ns"]) - key[2]

pages = {}
with gzip.open(root / "residency.jsonl.gz", "rt") as stream:
    for row in map(json.loads, stream):
        flags = base64.b64decode(row["pages_b64"])
        width = 65536 // row["page_bytes"]
        pages[row["seed"], row["cell"], row["when"]] = [
            sum(flags[i:i + width]) for i in range(0, len(flags), width)
        ]

with (root / "pins.jsonl").open() as stream:
    pins = {row["seed"]: row["pins"] for row in map(json.loads, stream)}

with (root / "block-tail-crossings.csv").open("w", newline="") as stream:
    writer = csv.writer(stream)
    writer.writerow(("seed final block burst pinned pre_pages_T pre_pages_O post_pages_T "
                     "post_pages_O oracle_p99_ns T_only O_only net").split())
    for final in ("T", "O"):
        for seed in range(201, 207):
            cells = ("T" + final, "O" + final)
            tracer, oracle = (reads[seed, cell] for cell in cells)
            assert tracer.keys() == oracle.keys() and len(oracle) == 8192
            cutoff = sorted(oracle.values())[math.ceil(.99 * len(oracle)) - 1]
            tracer_only, oracle_only = Counter(), Counter()
            for key, latency in tracer.items():
                if latency >= cutoff > oracle[key]:
                    tracer_only[key[1]] += 1
                elif oracle[key] >= cutoff > latency:
                    oracle_only[key[1]] += 1
            labels = list(range(1024))
            random.Random(seed).shuffle(labels)
            burst = set(labels[:512])
            selected = set(pins[seed][final][3])
            for block in range(1024):
                residency = [pages[seed, cell, when][block]
                             for when in ("before", "after") for cell in cells]
                t, o = tracer_only[block], oracle_only[block]
                writer.writerow([seed, final, block, int(block in burst), int(block in selected),
                                 *residency, cutoff, t, o, t - o])
