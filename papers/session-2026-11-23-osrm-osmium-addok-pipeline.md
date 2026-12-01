# IsochroneMap OSM, OSRM and service bootstrap

Session date: 2026-11-23.

## Objective

Make a downloadable copy of the project reproducible without committing the
large OSM, OSRM, Addok and precomputed grid data. The work covered downloading
France OSM data, creating car and pedestrian routing data, preparing Addok and
Redis, and correcting integration issues in the local web server.

## Decisions

- Use the Geofabrik France extract as the full OSM input.
- Add an Osmium preprocessing stage because running OSRM directly from the full
  PBF did not pass within the available resources.
- Create two intermediate extracts:
  - car roads, ferries, shuttle trains and turn restrictions for `car.lua`;
  - all `highway` objects, ferries and restrictions for the pedestrian profile.
- Keep the existing custom `car.lua`.
- Vendor the stock OSRM 26.10.0 `foot.lua` in `data/osrm/profiles`.
- Build the car and pedestrian OSRM MLD datasets sequentially to avoid loading
  both expensive extractions at once.
- Keep `data/build.py` linear rather than decomposing it into many functions.
- Detect existing `.osrm.mldgr` outputs and skip completed OSRM builds.
- Allow the full OSM PBF to be deleted once both Osmium extracts exist.
- Extend `data/build.py` with Redis and Addok checks and installation.
- Require both the Addok executable and `data/addok.db` before considering
  Addok present.
- Make `mainGeneral.py` select the car OSRM dataset explicitly, rather than the
  most recently modified OSRM dataset.
- Print project-local paths as `/data/...` and number the build stages `n/8`.
- Recompute the average-duration layer from the current `full.npy` rather than
  replacing the old layer in place.

## Rejected alternatives

- Extracting OSRM directly from the full France PBF for both profiles: rejected
  because the operation did not pass with available RAM/resources.
- Requiring users to recreate `france-routes-*.osm.pbf` and
  `france-ways-*.osm.pbf` manually: rejected in favor of automating both
  Osmium stages.
- A function-heavy `build.py`: rejected by the user as unnecessarily complex
  for a one-shot linear workflow.
- A separate Addok setup script only: initially suggested, but the chosen
  direction was to include the checks and installation in `build.py`.
- Continuing to share port 6379 with an existing Redis process: rejected after
  a bind conflict. The project uses a dedicated Redis port, defaulting to 6380.
- Using an unchanged 30-second Redis startup timeout: rejected because loading
  the 839 MiB Redis dump exceeded it.

## Tests and comparisons

- Inspected the full, car and pedestrian OSM PBF object counts with Osmium.
- Confirmed the car extract contained about 55 million nodes, 7.35 million ways
  and 100,015 relations.
- Confirmed the pedestrian extract contained about 104 million nodes,
  12.44 million ways and 100,015 relations.
- Identified the required and optional runtime files using
  `osrm-routed --list-inputs`.
- Verified the `foot.lua` copy byte-for-byte against OSRM 26.10.0.
- Ran Python syntax checks after changes.
- Verified the build script's reuse path when the full OSM, both filtered PBFs
  and both OSRM outputs were already present.
- Validated the Redis dump with `redis-check-rdb`: 5,375,712 keys and a valid
  checksum.
- Compared the old average layer with the current matrix and found it stale.
- Recomputed average durations for all 22,108 routable origins from
  `full.npy`, excluding value 65535, and independently validated sampled rows.

## Results

- Added or finalized `data/build.py` with download, Osmium, OSRM, Redis and
  Addok stages.
- Added `data/osrm/profiles/foot.lua`.
- Updated `mainGeneral` to use `profile_base('car')`.
- Improved Redis startup diagnostics and logging.
- Moved the project Redis instance to a dedicated port with a longer startup
  timeout.
- Created `web/data/average2.json` containing 22,108 cells, with minimum
  186.8 minutes and maximum 873.9 minutes.
- Documented the external Osmium and OSRM dependencies and the build command.

## Errors and corrections

- A missing Redis log masked the real startup error. The process-start helper
  now reports that the log is absent instead of raising `FileNotFoundError`.
- Concurrent processes could remove a shared log path. Logs became
  process-specific by including the server PID.
- Redis failed to bind because port 6379 was already occupied. The project was
  moved to a dedicated default port, 6380.
- Redis then timed out while loading its large dump. The startup timeout was
  increased from 30 to 180 seconds.
- `wait_for` was changed to a longer string that did not match the server's
  actual `Serveur actif` output. It was restored to the exact line.
- A validation run unintentionally started rebuilding a filtered OSM extract;
  it was interrupted, and the incomplete `.part` file was removed.
- The Addok database download could not be tested because the execution sandbox
  could not resolve the BAN download host.

## Uncertain or untested

- A complete cold rebuild from an empty data directory was not run in this
  session.
- End-to-end Redis, Addok and web-server startup was not completed because local
  networking was restricted in the execution environment.
- The exact formula used for the original `average.json` is not available in the
  conversation or project history. The new average calculation was explicitly
  defined as the mean over reachable destinations for each origin.
- Whether every intermediate OSRM file can be safely omitted at runtime was
  listed from OSRM's tool output but not tested by deleting and restarting from
  a pruned directory.
- Compatibility with OSRM versions other than 26.10.0 was not tested.
- The acceptable performance target for Redis cold starts was not discussed.
