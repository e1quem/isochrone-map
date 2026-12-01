# Session 2026-11-20: Isochrone Performance and Map Delivery

## Objective

Diagnose slow France-wide and local isochrone builds, improve local map generation
throughput, clarify the cost of finer precomputed access grids, and reduce standalone
map loading and interaction costs. The conversation continued into December 2026, but
the first session date is used here.

## Decisions and Contributions

- Diagnosed long OSRM road-matrix work as active computation rather than a dead process.
  Checkpointed direct-matrix progress was identified and verified.
- Parallelized independent OSRM table packets in the individual isochrone pipeline.
  Car and walking packet queries were flattened into one worker pool, while results
  remained separate and were merged by minimum travel time per destination.
- Preserved block-level parallelism when multiple source blocks exist, avoiding nested
  worker pools and oversubscription.
- Updated the `--workers` description to reflect concurrent OSRM requests rather than
  only concurrent blocks.
- Kept one packet result per destination. Different sources reaching the same destination
  were retained as candidates because they are not duplicate work.
- Integrated Redis lifecycle management into the map server: Redis starts before Addok
  when absent, and only the Redis process started by the server is stopped when the
  server exits. A pre-existing Redis instance is reused and left running.
- Disabled the permanent Homebrew Redis service and updated the setup documentation so
  Redis is no longer expected to run at login.
- Changed the individual-map access prefilter experimentally from 5 km to 2.5 km, then
  reverted it to 5 km because no meaningful speed gain was observed.
- Implemented a one-raster map prototype to replace one Leaflet rectangle and two event
  handlers per grid cell. It used one PNG, compact duration data, one image overlay, one
  boundary polyline, and one map-level pointer handler.
- Reverted the raster map implementation and its test completely after the user reported
  that it was broken. The original per-cell Leaflet rendering was restored.

## Rejected Alternatives

- Selecting only the globally faster profile was rejected. Car and walking can each win
  for different destinations, so both must run and their results must be merged.
- Per-cell pointer handlers while the cursor tool was disabled were identified as
  unnecessary overhead. The original rendering was nevertheless restored at the user's
  request after the raster replacement failed.
- A finer 2.5 km access matrix was rejected as a performance optimization: each coarse
  cell has fewer fine points, but there are proportionally more coarse cells, so the
  total number of fine destinations remains nearly unchanged.
- An `--access-pas` option was rejected when the user wanted a single fixed access
  dataset. The experiment later returned to the existing 5 km dataset.
- Adaptive boundary refinement, regional fine access caches, and 4 km or 3 km access
  matrices were discussed but not implemented.
- Recalculating every map cell during zoom was rejected conceptually in the raster
  experiment. The proposed image design relied on browser scaling rather than redrawing
  individual cells.

## Tests and Comparisons

- The 1 km Dijon individual map improved from 543.093 seconds to 217.558 seconds with
  four workers, approximately 2.5 times faster. The result retained the same 15,935
  points.
- A concurrency test verified execution on two threads, disjoint task indices, and
  deterministic result ordering.
- The 2.5 km Dijon run took 216.759 seconds, effectively the same as the 5 km-prefilter
  run and within expected noise.
- The 0.25 km Dijon generation took 1,298.537 seconds. Its standalone HTML was about
  15.1 MB and contained 199,216 points.
- The existing map was observed to use over 1 GB of browser memory, load slowly, and
  interact slowly. The diagnosis attributed this primarily to 199,216 Leaflet rectangle
  layers and 398,432 per-layer event handlers, with additional network dependence on
  unpkg-hosted Leaflet and OpenStreetMap tiles.
- Regenerating the existing Dijon data through the raster path, without rerunning OSRM,
  produced a temporary 4.46 MB HTML file and passed raster unit tests plus JavaScript
  syntax checking. This implementation was subsequently reverted.
- Redis was started, pinged, and stopped through the new server lifecycle. The Homebrew
  service status was then verified as inactive.

## Errors and Corrections

- An initial estimate claimed a finer access grid would reduce car candidates by 75%.
  This was incorrect: the number of fine destinations per coarse cell decreases, but the
  number of coarse cells increases by the inverse amount. The total candidate count is
  therefore approximately unchanged.
- The first standalone `roads` build failed because no OSRM server was running. The
  correct requirement was documented: start OSRM before running that command.
- A sandboxed Redis lifecycle test failed because the sandbox blocked the PID file and
  local TCP port. The same test succeeded outside the sandbox.
- A command to build the 2.5 km access matrix was started by the assistant after a user
  command paste; the user subsequently requested that it not run, and it was stopped
  immediately.
- The raster map prototype produced a much smaller temporary file but failed in actual
  use according to user feedback. The exact rendering failure was not diagnosed before
  the full raster implementation was reverted.

## Remaining Uncertainty

- The reported 12-hour 5 km calculation mixed the full pipeline with the much shorter
  `access.npz` road stage; a single definitive end-to-end timing was not established.
- Exact browser memory and frame-rate improvements for a working raster map were not
  measured.
- The cause of the raster rendering bug was not established.
- Parallel OSRM gain may depend on CPU count, server internals, memory pressure, and
  thermal throttling.
- Adaptive refinement and reusable regional caches remain unimplemented.
