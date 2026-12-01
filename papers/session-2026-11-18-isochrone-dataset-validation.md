# Session 2026-11-18: Isochrone Dataset Validation and OSRM Launch Diagnosis

## Objective

Verify whether the overnight `mainGeneral.py 5` run had successfully regenerated the France-wide isochrone dataset with the updated `car.lua`, then explain an OSRM startup failure.

My contribution was inspection and diagnosis. I made no code changes.

## Decisions

- Validate the existing run from its output, artifact metadata, matrix contents, and manifest instead of recomputing the pipeline.
- Treat the printed `count_at_240: 0` as a diagnostic result to investigate, not as proof that the map was empty.
- Diagnose the OSRM failure as an incorrect dataset prefix rather than corrupt routing files.

## Alternatives Rejected

- Rerunning the full pipeline was rejected because it took roughly nine hours and the existing artifacts could be checked directly.
- Declaring the dataset invalid because of `count_at_240: 0` was rejected after inspecting representative source cells.
- Starting OSRM during the final path diagnosis was avoided to prevent unnecessarily occupying port 5010.

## Tests and Comparisons

- Compared stage durations with file timestamps; the transit, road, direct, and final stages completed in sequence.
- Confirmed the car routing graph was produced after the `car.lua` modification.
- Parsed the OSRM log: 21,451 request responses had HTTP status 200, with no warning, error, or critical log entries.
- Verified all SHA-256 hashes in the manifest against the generated files.
- Checked matrix dimensions and populated values: 22,108 by 22,108 routable cells.
- Compared reachability counts with the indexed counters for Paris, Lyon, Marseille, Lille, Bordeaux, Toulouse, Strasbourg, and Nice; all sampled counters matched.
- Inspected the first reachability row and established that its zero counter came from a Corsica origin combined with a validation rule that excludes Corsica destinations.
- Checked the correct OSRM files under `data/osrm/car/` after the failed command referenced `data/osrm/`.

## Results

- The overnight run completed successfully in about 9 hours 3 minutes.
- The final dataset was populated, internally consistent for the sampled checks, and its file hashes matched the manifest.
- The routing graph reflected the updated `car.lua`.
- The OSRM error was caused by omitting the `car/` directory from the base path.
- Correct launch form:

  ```bash
  osrm-routed --algorithm mld --mmap -p 5010 --max-table-size 10000 \
    data/osrm/car/france-routes-261030
  ```

## Errors and Corrections

- `count_at_240: 0` was misleading because the current validation examines only the first origin, which is in the Corsica area, while excluding Corsica from destination counts.
- OSRM reported missing files because the supplied prefix pointed to `data/osrm/france-routes-261030`; the files were actually under `data/osrm/car/`.

## Uncertainties and Untested Items

- The whole matrix was not recomputed.
- The complete rendered map was not inspected visually.
- The integrated validation checks only one origin and is therefore not representative of the entire dataset.
- No quantitative comparison with the previous `car.lua` dataset was performed; not discussed.
- No whole-map runtime or visual regression comparison was performed; not discussed.
