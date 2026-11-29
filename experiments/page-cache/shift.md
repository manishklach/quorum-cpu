# Predicting useful page-cache residency after a burst shift

Run on a disposable Linux host as root with cgroup v2 memory accounting enabled, tracefs mounted, and perf access to syscall tracepoints. The driver uses /var/tmp/cache-shift.data and /sys/fs/cgroup/cache-shift, and requires both to be absent. It writes epochs.csv into the current directory.

~~~sh
python3 shiftbench.py
python3 analyze_shift.py epochs.csv
~~~

Eight reader processes use buffered, randomly accessed 64 KiB blocks. Every epoch gives every block eight reads. Half receive simultaneous reads; the others receive spread-out reads. Physical block IDs are shuffled independently per seed. A 64 MiB memory cgroup contains the readers and retention helper. The observers and their perf rings run outside that budget.

The read-only tracer attaches perf syscall entry/exit tracepoints to individual reader TIDs. It pairs the offset at entry with the successful read at exit and ranks each block by accumulated reader time during which two or more of its preads overlapped. This measures elapsed syscall time, including scheduling delay. Only the previous epoch contributes to ranking. The tracer does not inspect the workload's burst labels. A separate userspace helper pins the top 256 blocks using mlock. No kernel reclaim policy is modified.

Stock uses no pins or tracing; stock-traced records and scores identical events without pinning. Oracle pins the same 16 MiB as the predictor, using current burst membership. The stock arms run the same helper with an empty selection. Six held-out seeds replay the same requests across arms. Arm order rotates. The first epoch starts with a blind tie break; the second measures learning in stable traffic. Membership reverses before epoch 2, then stays fixed in epoch 3. Precision is the proportion of chosen pins belonging to the current burst set (random expectation 50%).

Compare epoch 2 (immediately stale) with epoch 3 (one observation window later). The oracle sees the shift before the first new request; the tracer learns only from completed reads. p99 includes scheduling lateness relative to open-loop arrivals. Throughput and p99 cover each active epoch. Collection, scoring, pin changes and synchronization occur between epochs; the CSV reports scoring and pin-update wall times separately. This design evaluates predictive signal and offline control feasibility, not continuous production overhead.
