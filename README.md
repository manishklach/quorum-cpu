# Quorum CPU

When a request needs five valid replies from eight workers, the sixth reply has no value to the caller. Which workers should get scarce CPU time while the fifth reply is still outstanding? This Linux experiment measures how far a shared userspace coordinator can go under overload before a kernel scheduling interface would earn its complexity.

## Run the baseline

On Linux with Python 3, g++, and at least five available logical CPUs for the reference configuration:

~~~bash
git clone https://github.com/manishklach/quorum-cpu.git
cd quorum-cpu
python3 -u run.py --cal-seconds 15 --seconds 30 --seeds 10 --out baseline.csv
~~~

The runner builds the C++17 binary itself. Use a fresh output filename for each run. For a wiring check, use one second for both durations and one seed. The full run spends 20 minutes on evaluation plus calibration and startup.

## What runs

Two service processes each own eight persistent workers. A coordinator on a separate logical CPU generates arrivals, grants execution permits, and accepts completions. Requests need five completions within 100 ms. The offered traffic alternates its preferred service every quarter second. CPU jobs use a fixed amount of integer arithmetic with occasional long jobs. Workers check permits between computation blocks and sleep on futexes when parked.

At each scheduling pass the coordinator considers requests in arrival order (also deadline order for identical relative deadlines). It prefers up to the remaining reply count per request, allowing one extra hedge when required demand is below available worker CPUs. The global admission cap is four active requests per worker CPU. Both services share this cap.

## Read the result

The terminal prints absolute on-time requests per second and paired ratios to 1x. Rising rejections with stable goodput indicate a plateau. A falling success percentage by itself does not demonstrate collapse. Inspect each service and arrival lag before interpreting an aggregate decline.

The delivered implementation is the adaptive userspace arm. A short Linux/WSL smoke run verified compilation, calibration, and reporting. EC2 performance and kernel compatibility await measurement.

- [EC2 setup, topology checks, and execution](docs/ec2.md)
- [Experimental protocol, decision thresholds, and limitations](docs/experiment.md)
- [Source files and CSV reference](docs/reference.md)
