# Does pin-update time explain the tail latency gap?

Run `python3 experiments/page-cache/sydney-shift/offline.py` from the repository root to reproduce the four-arm comparison and rank correlations from [epochs.csv](epochs.csv). The measured window is epoch 3, after one full observation window following the burst reversal. Each row is a matched seed. Latencies and update times are milliseconds.

| Seed | Stock p99 | Stock with tracing | Tracer with pins | Oracle with pins | Tracer update | Precision |
|---|---:|---:|---:|---:|---:|---:|
|201|1.188|1.110|1.205|0.899|15.66|99.6%|
|202|1.359|1.513|1.534|0.909|26.48|99.2%|
|203|1.217|1.129|1.021|0.904|12.70|100.0%|
|204|1.271|1.152|1.139|0.935|33.93|99.2%|
|205|1.157|1.092|1.373|0.944|19.91|99.6%|
|206|1.183|1.102|1.185|0.954|26.89|99.6%|

The pin update finishes before the driver starts the measured arrival clock. Its duration therefore contributes no elapsed time directly to the reported p99. Across seeds, update time also showed little association with the subsequent p99 penalty: Spearman rho was +0.029 against stock and -0.029 against stock with tracing. Seed 204 had the longest update and beat stock; seed 205 had a shorter update and the largest penalty. Six seeds provide limited power to detect indirect effects.

The oracle beat the tracer in every seed. Even the 100%-precision selection in seed 203 covered only 256 of 512 burst blocks. The oracle had also held its post-shift selection for an extra epoch. The recorded class counts cannot establish pin-set overlap, the residency of other pages, or which reads formed the tail.

## Smallest follow-up: replay two histories crossed with two final pin sets

For each original seed, first capture the actual tracer and oracle block IDs at each epoch boundary. The historical CSV lacks those IDs. Freeze these decisions for replay so changes in cache state cannot feed back into the predictor.

Start each replay from the same cold file-cache condition and fresh memory cgroup. Replay epochs 0–2 using either the tracer's recorded pin history or the oracle's. At the epoch-3 barrier switch to one of the two frozen final sets. This yields four cells per seed (24 replays for six seeds):

| History through epoch 2 | Final tracer set | Final oracle set |
|---|---|---|
| Tracer history | T/T | T/O |
| Oracle history | O/T | O/O |

Keep the file data, request order, memory cap, pin budget, trace instrumentation and barrier-to-arrival delay identical. Randomize cell order within seed. Use the same pin helper in every cell and avoid warming the file to measure residency. Save exact pin IDs, their overlap, file-page residency via mincore before and after the update, and scheduled/start/finish times with block IDs for each read.

Compare epoch-3 p99 within seed. T/T versus O/T and T/O versus O/O isolate prior history at a fixed final selection. T/T versus T/O and O/T versus O/O isolate final selection at a fixed history. Report the differences for both final sets and histories; if the effect of switching sets depends on history, report the interaction. Inspect early versus late reads and the actual tail block IDs to locate a transient. If the diagonal gap fails to reproduce or the contrasts are small and inconsistent, leave the mechanism unresolved. This experiment is proposed and has not been run.

