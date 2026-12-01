# Session 2026-12-01: Isochrone Map Simplification, OTP Review, and RAPTOR Validation

Date note: this filename uses the environment date at the end of the session,
2026-12-01. The conversation also included work reported under earlier
environment dates. This document summarizes only work performed in the
conversation and does not infer prior project history.

## Objective

The session reduced the isochrone project's dependencies and storage, reviewed
the browser map implementation, and investigated whether OpenTripPlanner or
RAPTOR would be preferable to the existing transit search.

A specific later objective was to validate the existing weekly transit
calculation against a RAPTOR profile derived from every departure in the week,
without imposing a departure time or combining legs from different days.

## Decisions implemented

- Removed the nationwide OSRM pedestrian graph and its pedestrian `ways`
  extraction. Pedestrian travel is now estimated at 3 km/h on the existing
  grid, including access to stations and walking from reached stations.
- Kept the existing car-boundary walking extension and added walking from the
  origin and train-reachable sources.
- Marked pedestrian modes as estimates and added `walk_kmh` to the individual
  isochrone checkpoint signature to invalidate old OSRM-foot checkpoints.
- Replaced Redis and Addok with a small proxy to the IGN Geoplateforme geocoder.
- Bound the local web server to `127.0.0.1:8000` instead of all interfaces.
- Removed the `main-general.py` disk and RAM preflight checks by request.
- Enforced a minimum grid step of 5 km for `main-general.py`.
- Centralized the walking speed at 3 km/h in the shared OSRM helper.
- Added `Python 3.14.5` as a comment in `requirements.txt` and as a
  `.python-version` file.
- Reduced repeated DOM work, tooltip logic, and layer handling in both map
  pages. Replaced repeated form styles with CSS classes.
- Replaced the shared-state `one_departure_station()` calculation with the
  isolated-state version that matched RAPTOR in validation. The original
  implementation was retained as comments.

## Alternatives rejected

- Keeping the full OSRM pedestrian graph was rejected because it occupied
  about 17 GiB including its `ways` extract and was expensive to build.
- Keeping Redis and Addok was rejected because of the local installation,
  Redis dependency, and roughly 3.1 GB of generated data.
- Enforcing Python through `requirements.txt` alone was rejected because pip
  requirements cannot define a project-level Python constraint.
- Using OpenTripPlanner 2 as a drop-in isochrone engine was rejected. OTP2 is a
  point-to-point journey planner, and its public API does not expose a stable
  national matrix or isochrone/travel-time-surface operation.
- Filling the matrix through many OTP point-to-point requests was rejected as
  impractical. The measured national grid had 22,108 routable cells and
  488,763,664 origin-destination pairs.
- Replacing the matrix with a full multi-criteria Range RAPTOR implementation
  was not attempted because it is substantially more complex than the required
  minimum-duration calculation.

## Tests and comparisons performed

### Geocoder and infrastructure

- Tested Geoplateforme search and reverse-geocode requests through the local
  server; both returned valid address results.
- Ran `data/build.py` in reuse mode; it completed the four car-only steps.
- Verified that the pedestrian OSRM port was no longer listening.
- Removed local pedestrian, Redis, and Addok artifacts after validation.

### Individual isochrone and web pages

- Ran an end-to-end individual isochrone over a small grid using only the car
  OSRM server.
- Checked the 3 km/h walking calculation with an assertion: one kilometre takes
  1,200 seconds.
- Tested the isolated-coordinate path and replaced its traceback with the short
  message `Coordonnées trop isolées`.
- Extracted and syntax-checked the JavaScript from both map pages.
- Loaded both pages in Chromium and exercised palette changes, administrative
  layers, mode display, tooltip handling, average-duration display, geocoding,
  and a real car itinerary.
- Compared screenshots of the control areas before and after the CSS-class
  refactor. Both pages had zero differing pixels in those regions.

### Weekly RAPTOR comparison

The temporary RAPTOR implementation:

- used the seven service days already present in the project;
- enumerated every unique departure from each tested origin;
- preserved actual transfer times;
- kept each candidate journey within one day;
- took the minimum `arrival - departure` for each origin-destination pair after
  comparing complete journeys.

The validation exposed and corrected several RAPTOR errors:

- boarding time was initially confused with arrival time at the boarding stop;
- initial station-to-station walking access was initially omitted;
- a route scan that assumed no overtaking was replaced with an exact scan of all
  trips sharing a station pattern;
- an artificial maximum number of rounds initially hid valid longer journeys;
- shared search state in the original algorithm produced suboptimal results on
  dense hubs.

The final test script was removed at the user's request. The corrected
`one_departure_station()` remains in production code.

## Results

### Storage and dependencies

- Removed approximately 17 GiB of pedestrian OSRM data.
- Removed approximately 3.1 GB of Redis and Addok artifacts.
- Removed the Redis, Addok, and Python Addok package dependencies.
- Reduced the two map files from 881 to 826 lines in total at the point measured.

### RAPTOR accuracy and speed

On 20 random origins with seed 0:

| Method | Search time | Differences from RAPTOR |
|---|---:|---:|
| Original shared-state algorithm | 5.412 s | 327 of 55,814 |
| Corrected isolated-state algorithm | 23.633 s | 0 of 55,814 |
| RAPTOR | 77.044 s | reference |

All 327 differences made the original algorithm slower than RAPTOR.

For Paris Gare de Lyon, with 1,112 weekly departures:

| Method | Search time | Differences from RAPTOR |
|---|---:|---:|
| Original shared-state algorithm | 0.727 s | 44 of 2,853 |
| Corrected isolated-state algorithm | 12.581 s | 0 of 2,853 |
| RAPTOR | 30.092 s | reference |

A second validation covered 20 different random origins plus Strasbourg and
Lille Flandres. It produced 58,712 comparisons with zero differences between
the corrected production function and RAPTOR.

Across the three validation runs, 117,379 origin-destination comparisons were
made over 43 origin runs. The corrected function matched RAPTOR in all of them.

The corrected implementation is therefore accurate on the tested data but
approximately four times slower than the original random-station calculation
and considerably slower on dense hubs.

## Errors and corrections

- A global OSRM-foot assumption was corrected after tracing the actual station
  and isochrone call paths.
- The first OTP comparison corrected an overstatement: OTP is not a direct
  replacement for a national isochrone matrix.
- A browser click outside the available matrix initially crashed because the
  nearest-cell lookup returned `null`; a guard was added. The visible message
  was later removed at the user's request.
- The CSS refactor was verified against screenshots to avoid accidental
  appearance changes.
- RAPTOR results initially differed because of the algorithm defects listed
  above. After corrections, it became the reference for validating the
  production function.

## Uncertain or not tested

- The full 3,425-origin national matrix was not recomputed.
- Existing generated transit and isochrone datasets were not rebuilt after the
  corrected transit function was installed.
- A complete national RAPTOR runtime was not measured; the earlier estimate for
  the temporary implementation was about 3 h 40.
- The corrected implementation's national runtime was not measured; the
  20-origin extrapolation was about 68 minutes, with dense hubs expected to
  take longer.
- OTP was not deployed with the French GTFS and OSM data, so its France-wide
  memory use, graph-build time, and response time were not measured.
- Native Windows installation was discussed but not implemented or tested.
- Exhaustive midnight, international, ferry, and exceptionally long-chain
  journey coverage was not performed.
- Concurrent web-server load and production deployment were not tested.

## Not discussed

- Prior project ownership, commit history, and rationale before this
  conversation.
- Production hosting, monitoring, access control beyond binding to localhost,
  and privacy policy.
- Licensing implications of adopting OTP or another routing engine.
