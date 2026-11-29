# Code and output reference

**bench.cpp** implements one trial. Build and run directly with:

~~~bash
g++ -O2 -std=c++17 -pthread bench.cpp -o quorum-bench
./quorum-bench 200 10 1
~~~

Arguments are offered requests/second across both services, arrival duration in seconds, and random seed. Each output row contains service ID, offered, on time, rejected, expired, goodput maximum arrival lag in milliseconds, and the service's count of arrivals at least 50 ms late. Worker processes share slot state with the coordinator through anonymous shared memory. A generation counter distinguishes successive assignments to the same worker. Cancellation is acknowledged before reuse.

**run.py** compiles the trial binary beside the source, calibrates offered load, launches trials and writes two rows per trial. Use python3 run.py --help for options.

| CSV column | Meaning |
|---|---|
| capacity, multiple | Calibrated 1x offered rate and current load multiplier |
| seed, seconds | Replay seed and offered interval |
| service | Service 0 or 1 |
| offered | Requests generated for this service |
| on_time | Requests observed with five completions before deadline |
| rejected | Requests refused at admission |
| expired | Admitted requests that missed their deadline |
| goodput | On-time completions divided by offered interval in seconds |
| max_arrival_lag_ms | Trial-wide maximum delay in handling a scheduled arrival, repeated for both services |
| arrivals_late_50ms | Service-specific count of offered arrivals handled at least 50 ms after scheduled arrival, measured before admission |

For each row, offered equals on_time + rejected + expired. Sum goodput across the two services for the trial total; keep service-level counts to detect imbalance. Pair trial totals by seed before computing overload ratios.
