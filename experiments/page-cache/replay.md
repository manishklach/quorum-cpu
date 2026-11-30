# Frozen four-cell replay

Each seed (201–206) first recaptures all four pin decisions using the original online tracer and oracle. The original experiment did not record IDs, so these are new captures of the same workload. Each replay starts with a fresh 64 MiB memory cgroup, no swap, and zero resident pages in the data file verified with mincore. The 64 MiB data file is shared across the experiment. There are eight reader processes. Each arm pins 256 blocks (16 MiB), uses identical tracepoint instrumentation, and schedules the first arrival 700 ms after the reader-ready barrier. Per-read start and finish observations are enabled for every final epoch.

The first letter of TT, TO, OT or OO specifies the captured policy used for epochs 0 through 2; the second specifies the frozen 256-block selection used for epoch 3. T is tracer and O is oracle. Replay order within each seed is randomized. The primary outcome is end-to-end p99 in epoch 3. Compare histories within each final set (TT minus OT; TO minus OO). Compare selections within each history (TT minus TO; OT minus OO). Positive differences favor the oracle component. The difference of the conditional effects measures interaction. The diagonal TT minus OO checks whether the original ordering reproduces. Intervals resample the six paired seeds; the 196,608 individual reads are not independent replicates.

## Reproduce

On a disposable Linux host with cgroup v2, perf access and the setup described in [the shift experiment](shift.md), run as root from an empty output directory:

~~~bash
python3 /path/to/experiments/page-cache/replay.py
python3 /path/to/experiments/page-cache/analyze_replay.py .
~~~

The analyzer checks all 24 cells, matching final request traces within seed, reconstructed p99 from raw requests, and residency of every final pinned page. It can run offline using Python's standard library.

## Files

- `capture.csv` contains the fresh online tracer and oracle measurements, including all four epochs.
- `pins.jsonl` holds all captured block IDs, keyed by seed, policy, and epoch.
- `cells.csv` records final p99, pin-update duration and residency counts per replay.
- `reads.csv.gz` contains worker and block IDs plus due, entry, and finish times in nanoseconds relative to the epoch start.
- `residency.jsonl.gz` stores a byte (0 or 1) per OS page, base64-encoded, before and after the final selection. These snapshots describe the start of an epoch and cannot identify a miss later in that epoch.
- `summary.txt` gives paired contrasts, early/late p99, and tail membership. Early and late cover the first and last quarters of scheduled requests.
