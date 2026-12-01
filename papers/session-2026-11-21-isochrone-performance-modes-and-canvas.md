# Session 2026-11-21: Isochrone Performance, Modes, and Canvas Rendering

## Objective

Review and improve the individual multimodal isochrone pipeline while keeping the 0.25 km output grid and its local variation. The work covered OSRM runtime, source deduplication, travel-mode reporting, progress output, map usability, and contour-based car-to-pedestrian extension.

## Decisions

- Deduplicated GTFS stop points by parent station while retaining the minimum arrival time.
- Added `generate_hints=false` to OSRM table requests.
- Added a coarse 5 km pre-pass for the direct car origin so its fine candidates were not the full 150 km/h geometric disk.
- Preserved whether initial station access used car or foot, then propagated path-mode masks through final OSRM results.
- Added mode categories for car, pedestrian, car and train, pedestrian and train, all three modes, and car and pedestrian.
- Used the requested tie order: pedestrian, pedestrian and train, all three, car and pedestrian, car and train, car.
- Added `--debug`, concise normal output, request-count progress bars, and separate car and pedestrian OSRM progress phases.
- Added `--clean-logs` and silent cleanup of run-specific temporary files on Ctrl-C.
- Reworked individual map rendering to use one custom Leaflet canvas for cell colors and contours.
- Kept contour geometry projected through Leaflet coordinates so cell fills remain aligned with boundaries.
- Renamed `generalMap.html` to `individualMap.html` and updated its caller.
- Moved web boundary assets to `web/data`.
- Added administrative boundaries and base, saturated, Viridis, and Turbo palettes.
- Added a car-to-pedestrian extension from the car isochrone contour. The final V3 approach uses an eight-neighbor, multi-source grid Dijkstra with crow-fly walking costs and no OSRM calls for that extension.

## Rejected Alternatives

- Coarser final output: rejected because it would remove local 0.25 km variation.
- A 2.5 km precomputed access matrix: rejected because it did not address the origin fallback or the fine-pass source-by-destination cost enough to justify its build cost.
- A single image overlay: rejected after Mercator stretching displaced colors inside otherwise aligned boundaries.
- Forty SVG paths grouped by color: rejected after testing because Safari was slower than the rectangle implementation.
- All contour cells as OSRM pedestrian sources with all destinations: implemented as V1, measured as impractically slow, and abandoned for V3.
- Exact OSRM for every car-reached destination: rejected because it produced too many source-by-destination pairs.
- A complete graph-state multimode router: described, but rejected as outside the desired cost and effort.

## Tests and Comparisons

- Ran Python syntax checks and JavaScript `node --check` after relevant edits.
- Ran synthetic tests for mode masks, parent-station deduplication, checkpoint defaults, source batching, silent temporary cleanup, and north-first raster orientation.
- Generated synthetic HTML outputs to verify placeholder replacement and template loading.
- The initial Dijon 60 min / 0.25 km run took 1298.537 s.
- After source and origin optimizations, a Dijon run took 389.387 s; a later run took 566.484 s with 3257.752 s of summed table time.
- V1 car-to-pedestrian contour OSRM used 571592 fine candidates and 32803.676 s of summed table time, completing in 5634.443 s with 243202 kept cells.
- Saved-map comparisons showed V1 retained 243202 cells, V2 239126, V3 at 3 km/h 240135, and V3 at 4 km/h 244551 cells.
- Comparing V3 at 2.5 km/h with V1 found 20705 equal-time cells that V1 recategorized as car and pedestrian, 2647 cells where V1 was strictly faster, 1923 V3-only cells, and 8375 V1-only cells.

## Results

- Parent-station deduplication reduced the Dijon source list from 87 rows to 70 sources.
- The origin coarse filter and removal of duplicate sources made the normal 0.25 km map several times faster.
- The canvas renderer remained aligned with contours through pan and zoom after adding Leaflet zoom animation handling.
- V3 recategorizes equal-time cells using the same mode priority as V1.
- The latest V3 remains intentionally faster but less physically constrained than OSRM because its walking extension ignores rivers, railways, fences, and private land.

## Errors and Fixes

- Missing `modes` in a newly created checkpoint caused a `KeyError`; new and incompatible checkpoints now receive default mode data.
- A removed optional `journal` path caused cleanup to fail; journal cleanup is now conditional.
- `console.debug()` passed `flush` twice when callers already supplied it; it now uses `setdefault`.
- Ctrl-C left multiprocessing semaphore warnings because tqdm created a multiprocessing lock; tqdm now uses a threading lock.
- Repeated Ctrl-C interrupted OSRM cleanup; interrupted runs now ignore later SIGINT while cleaning up.
- The first raster rendering was vertically flipped; rows were later encoded north-first.
- Image overlays still showed a Mercator-dependent vertical displacement; this was fixed by replacing them with projected canvas drawing.
- The canvas initially snapped only after pan or zoom ended; it now moves with the Leaflet pane and receives a `zoomanim` transform.
- Large contour source sets exceeded practical OSRM packet sizes; sources are now batched at 1000 per request.
- Progress totals changed between phases; the final UI uses separate car and pedestrian progress bars.

## Uncertain or Not Tested

- No final full pipeline benchmark was run after the latest V3 equal-time recategorization.
- No final interactive Safari performance measurement was reported for the canvas renderer.
- The exact runtime and memory use of V3 on other hardware: not discussed.
- Production deployment requirements for the 53 GB local data directory: not discussed.
- The latest saved V3 outputs were generated while tuning walking speed externally; the final requested speed was not benchmarked in this session.
