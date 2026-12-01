# Session 2026-11-27 — Isochrone Literature and Architecture

## Session objective

Review the supplied isochrone literature, identify what each paper contributes, position the France-wide and 250 m local isochrone project, and clarify which routing and isochrone algorithms it actually uses. A further objective was to decide whether RAPTOR, MINE, MINEX, IER, or INE should be implemented.

## Contributions made

- Reviewed 22 PDFs from the supplied corpus and extracted their abstracts, methods, results, conclusions, scale, transport modes, and temporal assumptions.
- Created a structured literature synthesis with a paper-by-paper matrix, gap analysis, correction of several reading notes, possible paper framings, and an abstract draft.
- Separated foundational shortest-path work, scalable graph-distance methods, time-dependent routing, scheduled transit, multimodal isochrone algorithms, grid-based accessibility applications, and critical cartography.
- Ran a targeted external literature check rather than relying only on the local corpus.
- Identified two important external comparators:
  - MAPPER, *National-Scale Multimodal Accessibility Fields from Open Geospatial Data* (arXiv 2026).
  - UrbaLyon's 200 m multimodal accessibility work.
- Reframed the project as a reproducible accessibility-measurement framework rather than a new isochrone algorithm.

## Decisions

- Do not describe the whole system as Dijkstra.
- Describe the system as a combination of:
  - OSRM MLD for car travel-time matrices;
  - a custom earliest-arrival search over GTFS events for rail travel;
  - min-plus composition of car and rail distance matrices;
  - a multi-source grid Dijkstra for the walking approximation.
- Do not reimplement car routing. Use OSRM's existing routing engine.
- Do not implement MINE or MINEX for the current objective. They compute exact reachable network subgraphs, whereas the project produces a discrete cell surface with time and mode labels.
- Do not implement full RAPTOR unless fixed departure times, departure windows, or transit-headway sensitivity become a central research question.
- Treat RAPTOR as the relevant literature reference for scheduled transit and as a validation or replacement option for the rail component.
- Position the project as an applied GIS/transport measurement method:
  - national coverage at 5 km;
  - local evaluation at 250 m;
  - cell-level travel time and fastest mode combination;
  - open OSM, OSRM, and GTFS inputs.
- Keep square cells for the main measurement grid because they align with the 250 m resolution and French gridded data.
- Treat hexagonal grids as an optional aggregation or comparison.
- Treat octilinear polygons as a visualization method, not as measurement cells.

## Alternatives rejected and reasons

- **Replace the pipeline with IER/INE:** rejected. The project uses OSRM matrices and needs complete cell coverage; IER-style pruning is already conceptually present through Euclidean reach bounds, while INE would require owning and traversing the road graph.
- **Replace the pipeline with MINE/MINEX:** rejected. These methods solve exact network isochrone construction and memory/I/O management, not the same discrete national-grid query.
- **Reimplement RAPTOR from scratch:** rejected as unnecessary for a non-algorithmic paper. The simpler requirement is to make the existing rail search schedule-aware.
- **Use OSRM without explaining its algorithm:** rejected. The method should state that OSRM is configured with MLD, i.e. Multi-Level Dijkstra internally.
- **Use regular octagonal cells:** rejected because regular octagons do not tile without additional shapes. The likely relevant literature concept is octilinear polygon visualization.
- **Claim national fine-scale multimodal accessibility is unique:** rejected after the external search. MAPPER already provides national-scale multimodal fields, and UrbaLyon uses 200 m cells in France.

## Tests and comparisons

- Compared paper scope, scale, resolution, modes, temporal handling, and output type.
- Compared the project architecture with MINE/MINEX and RAPTOR conceptually.
- Checked the project's use of OSRM MLD and distinguished it from the project's own grid-based walking Dijkstra.
- Identified a possible temporal inconsistency: rail travel time and station access time are optimized independently, so station waiting time may not be represented and a train may be combined with an access leg that arrives too late.
- No code was executed, profiled, benchmarked, or modified during this session.

## Results

- The project is not a new general multimodal isochrone algorithm.
- Its strongest positioning is the combination of national coverage, local 250 m inspection, cell-level time, and fastest mode attribution.
- The project is algorithmically less novel than MINE/MINEX or RAPTOR-based work, but potentially useful as a reproducible empirical and cartographic framework.
- The most direct transit comparator is the national RAPTOR preprint by Kim et al.; the most direct grid-based comparators are Pfertner et al. and Bonsu and Bonin.
- The main methodological risks identified were:
  - absent or unclear synchronization between station access and train departure;
  - walking estimated at 3 km/h without barriers;
  - no opportunity or population data for equity claims;
  - no sensitivity analysis for resolution, departure time, or mode ties;
  - no external validation of travel times.

## Errors and corrections

- Corrected the interpretation that the current system is a single Dijkstra implementation.
- Corrected the reading note that Kim et al. stop at 300 minutes; the paper describes a maximum isochrone budget of 24 hours.
- Corrected the reading note that Krismer et al. (2014) is the same work as the earlier isochrone papers; it concerns incremental reuse for different durations.
- Corrected the characterization of Pfertner et al. as an amateur pipeline; it is a direct peer-reviewed methodological comparator.
- Clarified that Garau et al. do not model scheduled public transport; their public-transport measure is bus-stop density within non-transit isochrones.
- Revised the novelty assessment after discovering MAPPER and UrbaLyon.

## Uncertain or not tested

- No systematic database search was performed, so the narrow uniqueness claim remains provisional.
- The practical numerical effect of the station-access/train-departure synchronization issue was not measured.
- No comparison was run against RAPTOR, OpenTripPlanner, r5, MINE, or MINEX.
- The effect of square versus hexagonal cells on results and rankings was not tested.
- The effect of grid resolution and walking-speed assumptions was not tested.
- The exact contribution and suitability of OSRM's routing algorithm in every production dataset were not independently benchmarked.
- Final journal or conference venue selection was not discussed.
- Whether the production data cover all relevant French rail and coach services was not verified.

## Recorded date

The session date is 2026-11-27, as given during the conversation. The record was written on 2026-12-01.
