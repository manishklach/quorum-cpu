# Seed 205 eviction and contention diagnostic

Each pair uses the saved tracer final block IDs. TT replays tracer pin history; OT replays oracle pin history. Order: TT-off, OT-on, TT-on, OT-off. Off runs use no perf or ftrace observer. On runs trace only the final epoch using tracefs on the monotonic clock, starting before the final pin update. A cold/warm/drop control verified that the observer saw file-page insertions during a cold read, none on the warm read, and removals on the explicit drop. All per-CPU trace buffers reported zero overruns and dropped events.

On a disposable Linux host prepared as in replay.md, copy sydney-replay/pins.jsonl to the working directory and run diagnostic.py as root. The program requires an empty diagnostic-results path and the absence of the benchmark data file and cgroup. For offline analysis run:

~~~bash
python3 experiments/page-cache/explain205.py experiments/page-cache/sydney-diagnostic
~~~

The analyzer compares end-to-end read latency with the matched OT p99 cutoff and counts crossings in one direction only per request. It restricts mechanism attribution to the 189 unpinned burst blocks fully resident under both traced histories at the final snapshot. It maps block-layer read sectors to file offsets with the captured ext4 extents and partition start. For each crossing it checks file-page deletion before the first reader entered that burst, page insertion and read I/O overlapping the burst through that reader's completion, and reader switch-out stacks showing a folio wait during its read. Queueing and folio-wait observations provide affirmative evidence of refill; device completion latency is not estimated. The stack is sampled on switch-out, and these observations do not account for every microsecond of a request.

| Final-epoch p99 (ms) | TT | OT | TT minus OT |
|---|---:|---:|---:|
| Diagnostic off | 1.051 | 1.464 | -0.413 |
| Diagnostic on | 1.181 | 1.244 | -0.063 |

All 31 TT-only and 52 OT-only crossings in the eligible subset had evidence of eviction followed by a refill and a folio wait. They came from four and seven block IDs respectively. Median folio-blocked time for those reads was 1.464 ms (TT) and 1.446 ms (OT); median runnable delay was 0.005 ms and 0.006 ms. Negative net crossings mean OT had more of these tail reads in this rerun. The earlier +0.760 ms seed-205 gap did not reproduce with diagnostics disabled or enabled. The mechanism of the observed slow reads is well localized; the original signed gap cannot be attributed from these four new runs. There was one run per cell and instrumentation changed the contrast. The saved traces do not show that continuously resident reads can never suffer contention.
