# Which blocks crossed the tail threshold?

Run `python3 experiments/page-cache/sydney-replay/block_tail.py` from the repository root. It reproduces [one row per block, seed and final pin policy](sydney-replay/block-tail-crossings.csv) from saved data. Match each request by worker, block and scheduled arrival. Within each matched comparison use the oracle-history p99 as a common inclusive cutoff. Net crossings count tracer-history-only tail reads minus oracle-history-only tail reads. These counts describe tail membership, not additive milliseconds of p99.

| Final selection | Net crossings | Burst blocks | Spread blocks | Pinned blocks | Fully resident under both histories after update (all classes) |
|---|---:|---:|---:|---:|---:|
| Tracer | 648 | 745 | -97 | 0 | 451 |
| Oracle | 330 | 415 | -85 | 0 | 203 |

Categories overlap across columns. In seed 205, with tracer pins fixed, blocks 14 and 73 each had eight net crossings. The source snapshots report 16 pages per 64 KiB block and cover only the final selection boundary.

## Smallest diagnostic replay (proposed)

Start with seed 205 and the two histories that share the final tracer pins (TT and OT). Replay the original three history epochs and identical timed final requests. Use the frozen pin IDs. Include every initially fully resident, unpinned burst block common to both cells in the analysis; blocks 14 and 73 are examples of tail contributors, not a preselected proof. Repeat each cell once with tracing disabled and once enabled, rotating order. Expand to the other seeds only if the paired gap survives instrumentation.

1. Start recording before the post-update residency snapshot. For the benchmark file only, collect timestamped page-cache removals and insertions with device, inode, page index and folio span. Correlate with read entry/exit and reader thread IDs on the same monotonic clock. Follow the entire burst from the first reader, including any refill completed before a later reader enters. Keep the snapshot and log lost events; validate the event mapping with a known cold read and a fully warm read.
2. For each matched tail crossing reconstruct the timeline for all 16 pages. A removal after the snapshot followed by a refill overlapping the slow burst supports eviction/refill. A removal and refill completed well before the burst establishes prior eviction only. Record an overlapping wait for the same folio or correlated read I/O where available to establish that the refill delayed the reader.
3. For blocks continuously present, collect reader scheduling intervals and off-CPU wait stacks during slow reads. A matching lock/folio wait or runnable delay supports a particular contention mechanism. Presence alone cannot establish one. Separate mixed cases (eviction followed by several waiters), instrument loss, and unexplained in-read time.
4. Report TT-only and OT-only tail reads and net crossings for each mechanism, plus matched read-duration differences. Compare tails using the paired OT cutoff as in the offline analysis. Report the tracing-on/off p99 gap. If the original gap disappears, event coverage is incomplete, or only a few outliers support a mechanism, leave the cause unresolved.

No reprobe or remote run was performed for this analysis.
