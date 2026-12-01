# Session 2026-11-22 — Isochrone benchmark methodology

This work spanned 2026-11-21 and 2026-11-22. The note is dated using the last
substantive day of that session.

## Objective

Create a sequential runner for `mainIndividual.py` instead of manually entering
benchmark commands. The initial goal was to measure map-production time for five
destinations across three grid steps and three worker counts. After the first
45-run dataset proved inconclusive, strengthen the protocol to reduce order,
cache, and one-shot measurement bias.

## Decisions

- Use Paris, Toulouse, Marseille, Lyon, and the isolated village of Saint-Veran.
- Use a 60-minute budget, steps of 1, 0.5, and 0.25 km, and 2, 4, and 6 workers.
- Give every benchmark configuration a distinct output name so completed
  checkpoints cannot be reused across worker settings.
- Save each completed duration immediately to CSV and skip completed names when
  the runner is restarted.
- Keep only CSV output for the initial test; do not generate a summary plot.
- Measure wall-clock time for the complete `mainIndividual.py` call.
- For the revised protocol, use three repetitions per configuration, rotate the
  worker order through `6-4-2`, `4-2-6`, and `2-6-4`, and write the revised
  results to a separate CSV.
- Keep OSRM running between runs and perform one unmeasured warm-up, so the
  worker comparison is not dominated by repeated service startup.
- Store a debug log for each run and extract station, transit, and isochrone
  durations separately.
- Leave the production pipeline unchanged; only the benchmark runner was
  changed.

## Rejected alternatives

- Clermont-Ferrand was initially proposed as the fifth destination, then rejected
  because the user wanted a small isolated village.
- A mean-time graph was rejected after the user decided that the raw CSV was
  sufficient.
- Reusing one name for all worker settings was rejected because the isochrone
  checkpoint signature does not include the worker count.
- Treating the first 45-run result as proof that workers had no effect was
  rejected because each configuration had only one observation.
- Keeping all six-worker runs first, followed by four- and then two-worker runs,
  was rejected for the revised protocol because elapsed time and machine state
  could be confounded with worker count.
- Treating the bottleneck as an external rate-limited API was rejected after
  tracing the pipeline: worker requests target local OSRM services.
- Modifying the production pipeline to cache intermediate stages was not chosen;
  the session remained focused on the benchmark runner.

## Tests and comparisons

- Checked the Python syntax of the runner.
- Checked that the initial matrix contained 45 unique runs and that the revised
  matrix contained 135 unique runs.
- Checked restart behavior: an existing CSV header is not duplicated and names
  already present are skipped.
- Added an assert-based check for the number and uniqueness of run names.
- Used a synthetic debug log to test extraction of the three stage durations and
  the incomplete-run check.
- The user ran the original 45 configurations. The resulting CSV contained one
  observation for each combination of destination, step, and worker count.
- The full 135-run revised benchmark was not run in this session.

## Results

The verified means from the original run were:

| Step | 2 workers | 4 workers | 6 workers |
|---|---:|---:|---:|
| 0.25 km | 529.2 s | 501.0 s | 429.5 s |
| 0.50 km | 163.8 s | 173.1 s | 161.8 s |
| 1.00 km | 90.0 s | 96.1 s | 99.2 s |

The largest apparent difference was at 0.25 km, but the paired 95% confidence
interval for `2 workers - 6 workers` was `[-58.9, 258.4]` seconds. It included
zero. At 0.5 and 1 km, the corresponding intervals were approximately
`[-66.2, 70.2]` and `[-64.1, 45.6]`, also including zero. The observed
`529.2 / 429.5 = 1.23` ratio was therefore not sufficient to claim a speed-up.

The main explanation was experimental design rather than an arithmetic error:
worker count affected only the isochrone stage, destinations performed very
different amounts of work, all worker settings were run in blocks, and there was
no repetition.

## Errors and corrections

- The first runner was judged longer and more elaborate than necessary for the
  simple 45-command matrix.
- An early revised runner grew to about 210 lines while adding profiling fields.
  It was reduced to the measurements needed for repetitions, ordering, stage
  timing, and restart safety.
- A synthetic-log test found that the parser looked up `seconds` while the debug
  output used `secondes`. The mismatch was corrected.
- The initial result summary was corrected from a claim of no worker effect to
  no statistically detectable worker effect with this sample.

## Uncertainties and untested points

- No complete revised benchmark was run, so repeatability and the worker effect
  remain unknown.
- Exact CPU, memory, page-cache, and OSRM load balance were not profiled.
- The mapping from worker count to actual concurrent OSRM requests depends on the
  number of source blocks and could not be characterized from the original CSV.
- The original CSV had no completeness/status field, so equivalence of all
  produced maps was not verified.
- The revised protocol intentionally measures with warm OSRM services; cold-start
  end-to-end behavior was not benchmarked separately.
