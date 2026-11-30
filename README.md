# Quorum CPU

**Project status: frozen.** Active development and EC2 testing have ended. The code, protocols, and raw results remain public. [Read the technical retrospective](docs/retrospective.md).

**Why we stopped.** Adaptive userspace sustained 101.7% of baseline goodput at 5x load. An oracle showed that some cache evictions cost more reader time than others, and kernel traces confirmed shared waits during refill. However, 99.6% burst-class pin precision did not translate into a repeatable p99 improvement. The randomized history repeat measured a 1.88% difference against a 10% practical threshold (exact two-sided p = 0.5625).

**What would reopen the project.** For reclaim, bring a representative service trace showing shared refills consume a material share of its latency budget, plus a signal available before eviction. For scheduling, show a reproducible loss of deadline goodput in tuned userspace with redundant CPU work contributing to that loss. Either would justify a new paired experiment with a service-specific success threshold.

## Sydney EC2 result

On November 29, 2026, one Sydney `c6g.2xlarge` ran the adaptive userspace baseline with ten paired seeds and 30-second trials. Calibration set 1x offered load at 78.12 requests/s.

| Offered load | Median on-time requests/s | Median paired goodput vs. 1x |
|---|---:|---:|
| 1x | 78.8 | 100.0% |
| 3x | 79.2 | 100.7% |
| 5x | 80.1 | 101.7% |

**Decision: stop the kernel-scheduler experiment for this workload.** The preregistered gate required 5x goodput to fall to 50% or less of baseline. Both services sustained their baseline throughput as admission rejections rose. At 5x, zero of 117,575 arrivals were at least 50 ms late, so generator lag did not trigger the inconclusive-result rule. These measurements test the userspace collapse hypothesis only; a kernel implementation was never benchmarked.

[Raw CSV](results/2026-11-29-sydney/baseline.csv) · [Per-service and lag summary](results/2026-11-29-sydney/summary.txt) · [Calibration and trial log](results/2026-11-29-sydney/baseline.log) · [Host and benchmark revision](results/2026-11-29-sydney/host.txt) · [SHA-256 checksums](results/2026-11-29-sydney/SHA256SUMS)

## Run the baseline

On Linux with Python 3, g++, and at least five available logical CPUs for the reference configuration:

~~~bash
git clone https://github.com/manishklach/quorum-cpu.git
cd quorum-cpu
python3 -u run.py --cal-seconds 15 --seconds 30 --seeds 10 --out baseline.csv
~~~

The runner builds the C++17 binary itself. Use a fresh output filename for each run. For a wiring check, use one second for both durations and one seed. The full run spends 20 minutes on evaluation plus calibration and startup.

## Reproducing the EC2 measurement

The userspace baseline is ready to run on a CPU-only EC2 host. Follow the [EC2 runbook](docs/ec2.md) for the Ubuntu ARM64 image, build tools, and CPU topology check. On the reference `c6g.2xlarge`, confirm that the four worker CPUs and the coordinator CPU occupy distinct cores. Use the stock Linux scheduler.

From the cloned repository, collect the ten-seed baseline and its summary together:

~~~bash
set -o pipefail
RUN="ec2-baseline-$(date -u +%Y%m%dT%H%M%SZ)"
python3 -u run.py --cal-seconds 15 --seconds 30 --seeds 10 --out "$RUN.csv" | tee "$RUN.log" &&
  python3 summarize.py "$RUN.csv" | tee "$RUN-summary.log"
~~~

Save the CSV, both logs, and the host details from the runbook. Use the aggregate 5x/1x ratio and the arrival-lag verdict to decide whether the cliff warrants a userspace tuning run. A reproducible cliff after tuning is the gate for testing a stock scx scheduler before custom kernel work.

## What runs

Two service processes each own eight persistent workers. A coordinator on a separate logical CPU generates arrivals, grants execution permits, and accepts completions. Requests need five completions within 100 ms. The offered traffic alternates its preferred service every quarter second. CPU jobs use a fixed amount of integer arithmetic with occasional long jobs. Workers check permits between computation blocks and sleep on futexes when parked.

At each scheduling pass the coordinator considers requests in arrival order (also deadline order for identical relative deadlines). It prefers up to the remaining reply count per request, allowing one extra hedge when required demand is below available worker CPUs. The global admission cap is four active requests per worker CPU. Both services share this cap.

## Summarize EC2 results

In the SSH session where you set `RUN` for your timestamped EC2 results, run:

~~~bash
cd ~/quorum-cpu
git pull --ff-only
python3 summarize.py "$RUN.csv"
~~~

For the quick-start filename, run `python3 summarize.py baseline.csv`. In a new SSH session, pass the saved CSV filename directly.

The table shows each service at 1x, 3x, and 5x. **%of1x** is the median of goodput ratios paired by seed. Rejection and expiration percentages use total offered requests at that load for that service. An undefined percentage appears as `n/a`.

**lag_med_ms** and **lag_max_ms** summarize the per-trial maximum arrival delay. Both services share the generator, so their lag figures repeat. Compare these delays with the 100 ms deadline. A large maximum flags a possible generator delay; the late-arrival table gives the count, offered total, and percentage at or above 50 ms for each seed and load. The all-seeds percentage pools arrivals across trials. Older CSVs lack this counter.

The aggregate verdict sums both services within each seed, divides 5x by 1x, then takes the median. A ratio at or below 50% hits the cliff threshold. Evaluate lag separately at 1x and 5x, pooling both services and all seeds within each load. Any delayed arrival prints a warning. The verdict becomes inconclusive when at least two arrivals and at least 1% of all offered arrivals at either load were 50 ms late or more. This engineering cutoff matches the calibration's 1% miss budget. Older CSVs showing high lag lack the counts needed to clear it. The numeric threshold result still prints. A zero aggregate baseline makes the ratio undefined.

## Read the result

The terminal prints absolute on-time requests per second and paired ratios to 1x. Rising rejections with stable goodput indicate a plateau. A falling success percentage by itself does not demonstrate collapse. Inspect each service and arrival lag before interpreting an aggregate decline.

The measured EC2 kernel had `CONFIG_SCHED_CLASS_EXT=y`. The baseline used the stock scheduler.

- [EC2 setup, topology checks, and execution](docs/ec2.md)
- [Experimental protocol, decision thresholds, and limitations](docs/experiment.md)
- [Source files and CSV reference](docs/reference.md)

## Page-cache experiment

A separate CPU-only experiment measured the cost of evicting blocks with overlapping readers. The burst-aware oracle reduced steady-workload p99 by 31.45% against stock, but its advantage disappeared after its labels became stale. [Benchmark](experiments/page-cache/bench.py) and [Sydney oracle results](experiments/page-cache/sydney-oracle/summary.txt).

The follow-up [read-only tracer experiment](experiments/page-cache/shift.md) correctly placed 99.6% of its pins in the new burst class after one observation window. Its paired median p99 was 0.72% worse than stock; the oracle improved p99 by 25.06%. Identifying the burst class alone did not demonstrate a reclaim-policy win. [Sydney results](experiments/page-cache/sydney-shift/summary.txt) and [per-epoch measurements](experiments/page-cache/sydney-shift/epochs.csv).

Across the six Sydney seeds, pin updates finished before the p99 measurement window. Longer updates also failed to predict a larger subsequent tracer p99 penalty (Spearman rho +0.03 against stock and -0.03 against stock with tracing). The saved data leave prior cache residency and the identities of selected blocks unresolved. The [offline analysis and proposed four-cell replay](experiments/page-cache/sydney-shift/offline.md) show how to test those explanations independently.

The [six-seed four-cell replay](experiments/page-cache/replay.md) favors **cache history** as the explanation for the p99 gap. With the tracer's final 256 pins fixed, replaying oracle history reduced p99 in all six seeds (paired median 0.225 ms). With the oracle's final pins fixed, the benefit was smaller and less consistent (0.057 ms; four of six). Averaging the two fixed-history selection contrasts within each seed, the oracle final set won in three of six. This exploratory association motivated the randomized repeat below. [Per-seed contrasts](experiments/page-cache/sydney-replay/summary.txt) and [raw data, frozen pins, and residency snapshots](experiments/page-cache/sydney-replay).

The [per-block tail analysis](experiments/page-cache/block-tail.md) matched reads within each fixed final pin set. With tracer pins fixed, burst blocks contributed +745 net tail crossings and spread blocks offset 97, leaving +648; pinned blocks contributed zero net. Of those +648, blocks fully resident under both histories immediately after the update accounted for +451 net crossings. A start-of-epoch snapshot cannot show whether a page was later evicted or a reader waited on a resident page. The linked experiment sketch describes how to distinguish those cases.

The [seed-205 eviction diagnostic](experiments/page-cache/diagnostic.md) identified eviction, refill I/O, and blocked folio waits for all 83 one-sided tail crossings among initially resident unpinned burst blocks. The earlier p99 disadvantage reversed even with tracing disabled, so this localizes the slow reads without establishing the cause of the original signed gap. [Raw traces and results](experiments/page-cache/sydney-diagnostic).

The [preregistered 24-run repeat](experiments/page-cache/repeat.md) did not establish a reliable p99 effect from cache history at identical final pins. The aggregate tracer/oracle history ratio was 1.0188 (exact two-sided randomization p = 0.5625); five of six seeds changed direction between passes. Omitting seed 205 gave 1.0184. Both the positive and reversal decision gates failed. [All paired results](experiments/page-cache/sydney-repeat/summary.txt) and [raw data](experiments/page-cache/sydney-repeat/raw.tgz).
