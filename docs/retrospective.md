# Eight readers, one cache miss, and the kernel policy we shelved

Eight Linux processes entered a read for the same cold block before the first reader finished. Together they triggered one 64 KiB physical read. A storage counter would record a modest event. From the application's perspective, eight requests had just spent part of their latency budget waiting for it.

That observation made us willing to test a page-cache policy. We eventually captured individual readers sleeping during a refill and built a tracer that recognized bursty blocks with 99.6% precision. We also froze the project. The distinction that decided it was between explaining a slow read and improving the service's 99th-percentile latency, or p99, across repeat runs.

## First, try to break userspace

The project started with a CPU scheduling question. A service sends eight workers after a request and needs five valid replies in 100 ms. When four replies have arrived, how many workers should keep racing for the fifth? Extra workers can rescue a straggler or occupy cores that another request needs. Coded-storage schedulers had already used remaining-reply counts to assign redundant work. The question for Linux was whether host CPU dispatch offered an advantage over a well-informed application. [Prior scheduling work](https://webhome.auburn.edu/~yzs0078/paper/conference/storage.pdf) · [Experiment protocol](experiment.md)

We set a gate before writing kernel code. On one CPU-only Graviton c6g.2xlarge in Sydney, two services each ran eight persistent worker threads on four shared worker cores. A userspace coordinator on a separate core saw both services' requests, bounded admission, and granted CPU permits in deadline order. It allowed an extra hedge when capacity was spare. Workers checked permits between fixed chunks of arithmetic and parked on futexes when asked. An open-loop generator alternated bursts between the services, so slower completions would not quietly reduce offered load. [C++ benchmark](../bench.cpp)

Calibration set 1x at 78.12 offered requests/s, the highest tested rate at which 99% of arrivals finished on time. We ran ten held-out seeds, each with randomized load order and 30-second trials. The primary metric was *goodput*: successful requests that actually met the deadline, divided by the offered interval.

| Offered load | Median on-time requests/s | Median paired goodput versus 1x |
|---|---:|---:|
| 1x | 78.8 | 100.0% |
| 3x | 79.2 | 100.7% |
| 5x | 80.1 | 101.7% |

At 5x, each service rejected about 59% of its arrivals and another 21% expired. Neither service lost its baseline completion rate. Zero of 117,575 arrivals were handled 50 ms or more behind schedule, so the generator had delivered the overload. Our gate for investigating collapse was 5x goodput at or below half of baseline. We stopped here. This experiment tested the need for a new scheduler; there was no kernel arm. The paired ratios in the table were computed within seed before aggregation. [Per-service results](../results/2026-11-29-sydney/summary.txt) · [Trial log](../results/2026-11-29-sydney/baseline.log)

## Is a shared miss expensive enough to change eviction?

Prior work on delayed cache hits describes requests queuing behind a miss already in progress. We wanted to measure how much that effect mattered in the Linux page cache. Before asking whether a kernel observer could learn the right policy, we gave one arm advance knowledge of which blocks would attract simultaneous readers. That arm was our oracle. [Caching with Delayed Hits](https://www.microsoft.com/en-us/research/publication/caching-with-delayed-hits/) · [Oracle benchmark](../experiments/page-cache/bench.py)

Eight reader processes issued buffered 64 KiB reads over 1,024 blocks. Half received synchronized bursts; the others received reads spread in time. Every block received eight reads per epoch. A 64 MiB cgroup with swap disabled contained the readers and the retention helper. We measured latency from scheduled arrival, including any late start. The cold probe described above verified that shared refills actually occurred.

Stock Linux chose what to keep. A popularity helper pinned 256 blocks with **mlock**, using a seeded tie-break because all blocks were equally popular. The oracle pinned the same 16 MiB from the known burst class. Here are the steady-workload medians across six seeds. [Raw trials](../experiments/page-cache/sydney-oracle/trials.csv) · [Paired analysis](../experiments/page-cache/sydney-oracle/summary.txt)

| Policy | End-to-end p99 | Reads/s | Physical MiB read per trial |
|---|---:|---:|---:|
| Stock reclaim | 1.530 ms | 2,668 | 108.81 |
| Popularity | 1.566 ms | 2,667 | 121.79 |
| Oracle | 1.049 ms | 2,669 | 173.87 |

The oracle's paired median p99 reduction against stock was **31.45%**, clearing our 25% target at equal throughput. Physical reads *increased*. An eviction policy could plausibly improve service latency by spending more I/O on blocks with fewer waiting readers. But when the burst class reversed and the oracle kept its stale pins, its p99 rose to 1.525 ms, close to stock at 1.522 ms. A useful policy needed a way to learn the shift.

## The tracer learned the class. What did it buy?

Using Linux perf syscall tracepoints, we recorded each worker's pread entry, offset, and exit. The tracer scored blocks by elapsed time with at least two overlapping readers, weighted by the number of readers. A separate helper pinned the top 256 blocks for the next epoch. We also ran stock with tracing enabled and no pins. Overlap includes scheduling delay, and the scoring and pin changes happened between timed epochs. Those are important limits on what this prototype measures. [Tracer and benchmark design](../experiments/page-cache/shift.md)

Immediately after reversal, only 0.8% of selected blocks were in the new burst class. One observation window later, that figure reached **99.6%**. Yet tracer p99 was **0.72% worse** than stock in the paired comparison; the oracle, which knew the shift a window earlier, improved p99 by **25.06%**. Even perfect precision covers only 256 of the 512 burst blocks. And although tracer pin updates took a median 23.20 ms, longer updates had little association with subsequent p99 penalties: rank correlation +0.03 against stock, −0.03 against traced stock. We had a predictor that learned a label, with no demonstrated latency payoff. [Four-arm results](../experiments/page-cache/sydney-shift/summary.txt) · [Six-seed analysis](../experiments/page-cache/sydney-shift/offline.md)

## Keeping the pins and changing the past

To separate block choice from cache history, we captured the actual pin IDs and replayed four combinations per seed. The first letter of TT, TO, OT, or OO identifies the policy whose earlier decisions built the cache state. The second identifies the final pin set. T means tracer and O means oracle. Each arm started with a verified cold file cache and a fresh memory cgroup. For the final epoch we saved per-read timestamps and block IDs, plus page residency before and after the pin update. [Four-cell design](../experiments/page-cache/replay.md)

At identical tracer final pins, oracle history lowered p99 in all six seeds, by a paired median **0.225 ms**. At identical oracle final pins, that advantage was **0.057 ms** and appeared in four seeds. Changing only the final selection produced mixed results. The largest TT-minus-OT gap was seed 205 at **+0.760 ms**. At this stage, history was the leading hypothesis. [Per-seed contrasts](../experiments/page-cache/sydney-replay/summary.txt)

We matched requests by worker, block, and scheduled time, then counted those that crossed the same OT p99 threshold under only one history. At tracer final pins, burst blocks contributed 745 net extra TT tail reads and spread blocks offset 97, leaving 648. Pinned blocks contributed zero net crossings. Of the 648, **451** came from blocks fully resident in both histories immediately after the update. A snapshot could tell us what was in RAM then. It could not tell us what happened when the workers arrived. [Per-block attribution](../experiments/page-cache/block-tail.md)

## Catching the refill and losing the original gap

We replayed seed 205 twice per history, with diagnostics on and off. The kernel trace followed file-page removal and insertion, joined file offsets to block read I/O using ext4 extents and partition offsets, and captured scheduler switches and wait stacks. A cold/warm/drop control verified the event mapping. [Diagnostic design](../experiments/page-cache/diagnostic.md)

Among 189 initially resident, unpinned burst blocks, 83 matched reads crossed the tail threshold in only one history. All 83 showed a removal before the burst, refill I/O overlapping the burst, and the reader sleeping on a folio wait. A folio is the kernel's unit for managing one or more pages. Median folio wait was about **1.45 ms**; median runnable delay was **5–6 microseconds**. We had directly observed why those reads were slow.

But 31 of the crossings occurred only under tracer history and 52 only under oracle history. Even with diagnostics **off**, TT p99 was **1.051 ms** against OT's **1.464 ms**. The signed gap had reversed. A convincing stack trace for a slow read could not establish which policy would produce fewer slow reads on the next run. [Diagnostic results](../experiments/page-cache/sydney-diagnostic/summary.txt)

## The repeat that decided the project

Before launching the last instance, we published the schedule, analysis, and decision rule. We ran six seeds in two separately shuffled passes, with adjacent within-seed pairs. A fair coin determined each seed's first-pass arm order and we reversed that order in pass two. All 24 arms used identical final tracer pins and ran without perf or ftrace. We verified execution order and reproduced each arm's p99 from **196,608 raw final-epoch reads**. [Protocol frozen before launch](https://github.com/manishklach/quorum-cpu/tree/6784caa9bcdad0bc7369f3d6e211f5b4d7ad826b/experiments/page-cache)

For each pair we took the log of TT p99 divided by OT p99, averaged the two logs within seed, weighted the six seeds equally, then exponentiated. We required a ratio of at least **1.10**, a two-sided exact randomization p-value at most **0.05**, and the same direction after omitting seed 205. There were only 64 permitted assignments because one coin flip per seed determined both passes. We enumerated all 64. Treating the individual reads as independent replications would have overstated the evidence.

| Seed | Pass 1 TT/OT | Pass 2 TT/OT |
|---|---:|---:|
| 201 | 0.979 | 1.033 |
| 202 | 0.847 | 1.081 |
| 203 | 0.901 | 1.056 |
| 204 | 0.962 | 1.120 |
| 205 | 0.983 | 1.060 |
| 206 | 1.061 | 1.192 |

The aggregate ratio was **1.018811**, with **p = 0.5625**. Omitting seed 205 gave **1.018376**. Five seeds changed direction between passes. This one-host, synthetic-workload result leaves room for a smaller effect. It failed both the positive and reversal criteria we had agreed would justify further work. [Paired results](../experiments/page-cache/sydney-repeat/summary.txt) · [Raw archive](../experiments/page-cache/sydney-repeat/raw.tgz)

## What would change the decision?

For page-cache reclaim, bring a trace from a real service showing shared refills consuming a material share of its latency budget. Identify the requests, their deadlines, the blocks they wait for, and a signal available early enough to influence eviction. Then a paired replay could ask whether a policy improves that service's p99 at equal memory and throughput. For CPU scheduling, the equivalent starting point is reproducible deadline-goodput loss in tuned userspace, with evidence that redundant work consumes CPU during that loss.

Until then, the project is frozen. The measurements remain available to check offline. From the repository root, these commands reproduce the CPU goodput summary and the final page-cache test:

~~~sh
python3 summarize.py results/2026-11-29-sydney/baseline.csv
mkdir -p repeat-offline
tar -xzf experiments/page-cache/sydney-repeat/raw.tgz -C repeat-offline
python3 experiments/page-cache/analyze_repeat.py repeat-offline
~~~
