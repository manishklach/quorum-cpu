# Experiment protocol

## Calibration and trials

Calibration doubles the offered rate until a trial fails, then bisects the bracket six times. Each rate uses two training seeds. The pooled on-time fraction must reach 99% of all offered requests, including rejected arrivals. The highest passing tested rate estimates 1x. Calibration noise can shift that estimate; retain the log.

For each held-out seed the runner executes 0.5x, 1x, 3x and 5x in randomized order, in separate fresh processes. Each trial drains its admitted requests after arrivals stop. Goodput divides on-time completions by the offered interval. These independent runs do not measure recovery after an overload burst.

## Frozen decisions

Primary overload point: 5x. Secondary: 3x. Investigate collapse if the paired median of 5x/1x aggregate goodput is at most 0.50. Examine per-service outcomes and coordinator lag. If admission keeps goodput level, the proposed collapse mechanism lacks evidence on this workload.

For a future kernel comparison require at least 25% median paired uplift at 5x, a paired 95% confidence interval for uplift excluding zero, and at least 95% retention of each service's baseline goodput. Pair by trace seed. The current runner measures the baseline only and does not calculate this future interval.

## Interpretation limits

Arrival generation shares a core and event loop with coordination. A delayed loop processes past arrivals against their scheduled deadlines. Check maximum arrival lag for this artifact. Completion time is observed by the coordinator. The fixed worker pool bounds concurrent candidates, and cancellation is cooperative between work blocks. Before claiming a kernel advantage, tune checkpoint frequency, admission and the adaptive controller on separate training traces.

A kernel comparison would need matched information, comparable CPU budgets and measurements of CPU time spent on surplus work before and after quorum. The current CSV does not measure those costs. The closest policy precedent is [preemptive SERPT-R for redundant storage downloads](https://webhome.auburn.edu/~yzs0078/paper/conference/storage.pdf); [ghOSt](https://cs.stanford.edu/~jhumphri/documents/ghost.pdf) demonstrates application-aware Linux CPU dispatch.
