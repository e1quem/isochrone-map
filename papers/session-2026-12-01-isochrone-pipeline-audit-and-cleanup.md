# Isochrone Pipeline Audit and Cleanup

**Date:** 2026-12-01 (current date at writing; the conversation environment dated from 2026-11-22 through 2026-12-01).

## Objective

Audit the IsochroneMap production path, reduce generated-code bloat, identify
performance and storage issues, simplify configuration, and repair regressions
introduced while cleaning the pipeline. The intended entry points were:

```text
python3 scripts/mainGeneral.py 5
python3 scripts/mainGeneral.py 5 --serve
python3 scripts/mainIndividual.py --nom ... --coord ...
```

## Decisions and Changes

- The user chose to keep `--osrm-base`, remove `--validate-only`, remove
  `--clean-logs`, and keep final validation. Logs are now cleaned
  unconditionally.
- The custom weighted progress system was removed from `mainGeneral.py`.
  Stage scripts were given tqdm progress bars instead. `--debug` disables the
  bars and retains detailed stage logs.
- Build scripts now derive dataset paths from `--pas`; redundant path,
  `--force`, `--access`, `--output`, and related controls were removed.
- Transit matrix selection now always means all parent stations. The obsolete
  detail command and its `--depart`, `--arrivee`, and `--transit` options were
  removed.
- `mainIndividual.py` was reduced to `--coord`; the alternative `--lat`/`--lon`,
  `--mode`, and `--clean-logs` options were removed.
- The standalone `estimate` execution mode was removed. The pedestrian
  contour-extension heuristic was initially removed with it by mistake, then
  restored as requested: `car_boundary_sources()`,
  `estimate_walk_from_contour()`, mode 5, its label, colour, and heap import.
- `index.npz` was changed from duplicated origin/destination key and index
  arrays to single `keys` and `indices` arrays, with the existing dataset
  migrated.
- The server train matrix `T` and temporary itinerary values were converted
  from `float64` to `float32`.
- Individual-map GeoJSON boundaries are loaded from `web/data` instead of being
  embedded in every generated HTML.
- `direct.npy` is treated as a temporary artifact and is deleted after a
  successful full build.
- The server now suppresses HTTP access logs unless debug mode is enabled.
  It prints `Serveur actif` after the HTTP socket is ready.
- A parent-process spinner covers server import, dataset loading, Redis/Addok
  startup, and HTTP binding; it is cleared when `Serveur actif` is emitted.
- Import path ordering was corrected so scripts can be launched as subprocesses
  from the repository root without relying on `PYTHONPATH`.
- `parse_coord()` was shortened while retaining validation of malformed,
  non-finite, and out-of-range coordinates.

## Alternatives Rejected or Deferred

- Larger OSRM table batches were measured but not implemented in this session.
  The user explicitly deferred changing batch sizes.
- A complete rebuild around RAPTOR/CSA and on-demand routing was discussed but
  rejected for now; it would be a substantial redesign and was not justified
  while the existing precomputed pipeline remained usable.
- Full manifest output hashing was removed because the hashes were never read.
- Keeping the custom weighted global progress parser was rejected; local
  per-stage tqdm bars avoid parsing child stdout.
- Keeping the standalone estimation execution mode was rejected; only the
  full-mode pedestrian approximation was restored.

## Measurements and Comparisons

- Local OSRM table benchmark:
  - `50x500`: about 2.35 s, 94 microseconds per pair.
  - `250x2500`: about 6.60 s, 10.6 microseconds per pair.
  - `1000x5000`: about 29.9 s, 5.98 microseconds per pair.
  - The larger batches were approximately 15.7 times faster per pair in this
    spot test.
- A min-plus spot test with 50 origins took about 1.81 s, projecting roughly
  13 minutes for the full matrix.
- A transit-matrix spot test took about 0.086 s per station after network load,
  projecting roughly five minutes for all stations.
- The completed national dataset passed the project validation path during
  the session.

## Results

- At the last measured count, production Python files totaled 3,036 lines,
  compared with 3,600 at the start of the session, a reduction of about 564
  lines (15.7%). This count was taken before some final spinner and cleanup
  edits and was not recounted afterward.
- Temporary direct-matrix cleanup avoids retaining approximately 932 MB after
  a successful build.
- The server API index payload was reduced from duplicated origin/destination
  arrays to one key list.
- Generated individual maps no longer embed roughly 5.1 MB of administrative
  GeoJSON per file.
- `T` memory dropped from roughly 89.5 MB to 44.7 MB in `float32`.

## Errors and Corrections

- Subprocesses failed with `ModuleNotFoundError: general` because local imports
  happened before `scripts/` was added to `sys.path`. Bootstrap ordering was
  corrected in the entry and shared scripts.
- Generated individual maps initially failed because `toggleAdmin()` used
  `await` without being declared `async`; the template and the generated Dijon
  file were corrected.
- The pedestrian heuristic was removed during an overly broad interpretation
  of “remove estimation mode.” It was restored after clarification.
- A real Redis bind failure (`Address already in use`) appeared during server
  startup. This was an external/runtime state issue; the spinner was moved to
  the parent so its lifetime still covered the complete startup interval.

## Uncertainties and Untested Work

- The complete national build from an empty dataset was not rerun after all
  changes.
- The complete individual pipeline was not run end-to-end after the final
  changes.
- Visual browser rendering and concurrent HTTP load were not load-tested.
- Stale-stage invalidation, input-data freshness, hardcoded service dates, and
  the weak single-row count validation remain unresolved.
- External GeoJSON layers may be blocked when a generated individual map is
  opened directly with `file://`; serving it over HTTP is the intended path.
- Git LFS behavior, OSRM graph regeneration on constrained hardware, and
  production deployment were not tested.

