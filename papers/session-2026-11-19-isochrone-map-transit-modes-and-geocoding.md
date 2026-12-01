# IsochroneMap Session: Transit Modes, Local Geocoding, and Runtime Improvements

Session date: 2026-11-19. The environment date supplied at the start of the conversation was 2026-11-19; the same thread continued on later dates.

## Objective

The session covered several related questions about the existing IsochroneMap project:

- explain and validate the precomputed travel-time matrix;
- add provenance for car-only versus train-assisted optimal trips;
- add a third mode category for trips whose car and train times are close;
- replace the unreliable public Nominatim address service with a local geocoder;
- review `mainIndividual` and the general pipeline for calculation errors and performance problems;
- assess whether a transit-RAPTOR research paper could improve the current implementation.

## Decisions Taken

- Keep `full.npy` as the duration matrix and add provenance in a separate `uint8` file, `full_modes.npy`, instead of turning `full.npy` into a three-dimensional array.
- Use mode `0` for car-only trips and `1` for trips using a real train segment. A car route that merely passes through a station without taking a train remains `0`.
- On ties in displayed minutes, prefer train (`1`).
- Later add mode `2` for an absolute car-versus-train difference strictly below five minutes. Use the intermediate color `#69a5cd` between the existing car and train colors.
- Use Addok with French BAN data as the local geocoder. Expose it through the existing local web server as a same-origin proxy and start Addok automatically when the server starts.
- Use the existing `access.npz` car matrix as a 5 km coarse filter for `mainIndividual`, followed by the requested fine car and pedestrian OSRM pass.
- Reuse `MAX_CAR_KMH = 150` from `stations.py` rather than leaving a separate 100 km/h limit in the isochrone generator.
- Do not adopt RAPTOR in this session. Its transit routing gains do not address the observed road-routing bottleneck.

## Alternatives Rejected and Reasons

- A `full.npy` with a third dimension was rejected because separating modes into a byte matrix is much smaller and simpler to query.
- Using local OSRM as a geocoder was rejected because OSRM provides routing and nearest-road information, not forward or reverse postal-address geocoding.
- Nominatim was removed because the public service returned HTTP 429 for both search and reverse requests.
- Photon, Pelias, and local Nominatim were considered but judged heavier than Addok for French addresses only.
- A global fine station-to-cell matrix was rejected because its size becomes prohibitive. The selected design is a coarse national 5 km matrix plus local fine routing.
- Using RAPTOR directly was deferred because the measured `mainIndividual` bottleneck was OSRM road-table traffic, not GTFS transit search.
- Treating the research paper's pedestrian-buffer isochrone as a replacement for the current car/train/car calculation was rejected because it would remove road-network access realism.

## Tests and Comparisons

- Compared `full.npy`, `full_modes.npy`, access, transit, and direct matrices against the manifest hashes; all hashes matched at the time checked.
- Recalculated representative `minplus_block` rows and compared them with the stored matrices; durations and modes matched.
- Tested mode assignments for car faster, train faster, exact ties, rounded ties, mode-2 boundaries, five-minute non-equivalence, unreachable cases, and station-only car detours.
- Added and ran synthetic duplicate-station tests after changing source grouping from station name to `stop_id`.
- Ran a complete five-minute `mainIndividual` pipeline for Lyon and compared its four resulting points with OSRM car and pedestrian times; the published times matched the direct OSRM tables.
- Tested Addok search for `Paris`, reverse geocoding for Paris and Lille coordinates, and the same-origin web proxy. All returned HTTP 200 after local setup.
- Benchmarked the same Lyon, 60-minute, 10 km `mainIndividual` case before and after the 5 km matrix prefilter.
- The temporary automated test directory created during the session was later deleted at the user's request.

## Results

- The current precomputed mode matrix was structurally and semantically consistent on sampled rows at the time audited.
- Car/train near-ties explain the visually isolated mode cells: one audited row had 4,584 car cells and 8,442 mode-2 equivalent cells after the new threshold was tested.
- The Lyon 60-minute, 10 km benchmark improved from approximately 399.6 seconds to 65 seconds after replacing the coarse OSRM pass with the 5 km matrix filter.
- Both benchmark versions retained 118 output points.
- The matrix-backed version selected 635 coarse cells and still performed the final car and pedestrian OSRM refinement.
- Addok provides local French address search and reverse geocoding without public Nominatim rate limits.

## Errors and Corrections

- Nominatim rate limiting caused raw coordinates to remain in the address box and searches to report no address. The session replaced it with local Addok.
- Addok initially returned no results because the archive documents are stored in SQLite but `DOCUMENT_STORE_PYPATH` was not enabled. The configuration line was added.
- Addok was considered ready while Redis was still loading the BAN dump. A Redis `PING` readiness check was added.
- The first Addok integration did not match its label-only address response; address-label handling in the map was corrected.
- The original `mainIndividual` source grouping merged homonymous physical stations. Grouping was changed to `stop_id`.
- The first matrix-backed benchmark showed zero coarse cells because train CSV platform IDs did not directly match access-matrix parent-station IDs. A platform-to-parent-station mapping fixed this and produced 635 coarse cells.
- The fixed 100 km/h candidate radius in `mainIndividual` was replaced with the shared 150 km/h maximum.
- The data format version was raised so an old `0/1` mode matrix is not accepted as already containing the new `0/1/2` semantics.

## Uncertainties and Work Not Completed

- The full national `full_modes.npy` was not regenerated after adding mode `2` during the session. It required rerunning the final dataset stage.
- The visual browser behavior of mode `2` and the local geocoder was not tested end to end in a browser.
- Very fine `mainIndividual` grids were not benchmarked after the matrix prefilter.
- The remaining fine phase still made hundreds of small OSRM requests and remained the next performance bottleneck.
- The five-kilometer prefilter uses one coarse cell of margin; exhaustive boundary correctness was not proven.
- A discovered `mainIndividual` bug where an origin with no reachable train station aborts the whole car/pedestrian isochrone was reported but not fixed.
- General-pipeline input staleness and semantic mode validation weaknesses were reported but not fully fixed.
- The railway calculation remains tied to a fixed service week and mixes date-optimal results across destinations without displaying the date.
- RAPTOR, GTFS normalization, and polygon-buffer isochrones from the paper were analyzed but not implemented.
