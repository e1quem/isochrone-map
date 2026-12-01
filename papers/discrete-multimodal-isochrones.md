# Discrete Multimodal Isochrones: Measuring Car–Train Accessibility in France

## 1. Introduction

Accessibility is not a property of Euclidean distance alone; it is produced by roads, station access, service frequencies and the ways in which these elements can be combined. A river, a motorway or the absence of a station may separate nearby places, while a fast rail service may connect distant ones. Chapelon (2018) therefore argues that maps must state where, when and with which transport systems accessibility is measured; otherwise, a continuous surface may suggest access where none exists.

We develop a discrete method for measuring car–train accessibility in metropolitan France and argue that a reproducible travel-time field can make modal and spatial choices visible without requiring a new routing algorithm. The national dataset uses a 5 km grid, whereas the local pipeline re-evaluates the same model at 200 m around one origin.

We use *multimodal* to mean the combination of transport modes within a journey, not the juxtaposition of unimodal maps; this definition follows Gamper et al. (2011), who represent continuous pedestrian and road edges alongside discrete scheduled transit edges. Pfertner et al. (2023) make a similar distinction, whereas Bonsu and Bonin (2025) and Garau et al. (2026) compare modal outcomes more than they construct intermodal chains.

The contribution is necessarily limited because RAPTOR-based national analysis, regional intermodal grids and country-scale accessibility fields already exist (Kim et al., 2026; Pfertner et al., 2023; Zacher et al., 2026). We therefore produce a reusable table in which every routable cell receives a minimum car or car–train duration and a coarse modal label. The current national build contains 3,425 parent stations and 21,626 candidate cells, with OSRM snapping determining which cells enter the routable subset.

Two qualifications frame the interpretation: we measure travel-time reachability rather than access to jobs, services or residents, and we use a static car field with one representative timetable week. These choices yield an analytical estimate of network accessibility rather than an observation of realised journeys.

## 2. Literature Review

This is a targeted review of the 24 documents in `papers/`, supplemented by official documentation for the cited services. It is not a systematic review, and statements of novelty below refer only to this corpus.

### 2.1 From shortest paths to reachable subgraphs

Dijkstra (1959) expands nodes in increasing cost from a source, whereas A* (Hart et al., 1968) uses a lower-bound estimate to direct the search towards a chosen destination. Both methods preserve exactness under their stated conditions, but A* is goal-directed and therefore better suited to point-to-point routing than to an exhaustive field.

Papadias et al. (2003) couple spatial filtering with network distance: Euclidean restriction prunes candidates before network evaluation, while network expansion follows connectivity from the query point. Deng et al. (2009) strengthen this logic with incremental lower bounds, and Potamias et al. (2009) and Gubichev et al. (2010) accelerate queries through landmarks and path sketches. Spatial bounds can thus remove work, although approximate distances may alter a cell's classification near a time threshold.

An isochrone is a reachability relation rather than a single path. Gamper et al. (2011) define it as the minimal, possibly disconnected subgraph containing every location that can reach the query point within a duration and by a given arrival time; walking and roads are continuous in space and time, whereas public transport is discrete in both. Several algorithms implement this definition: MINE expands only relevant network portions, MINEX expires vertices to reduce memory (Gamper et al., 2012), MINET/MINETX loads tile regions to reduce I/O (Krismer et al., 2017), and incremental work reuses results across durations (Krismer et al., 2014). Krismer's (2017) thesis extends this programme with averaged isochrones, elevation, user profiles and the IsoMap interface.

We take a different engineering trade-off: instead of expanding one network for each query, we materialise all-cell travel times once and reuse them as a lookup table. This reduces online computation and supports cross-modal composition, but fixes the sampling points and inherits every assumption of the routing engine. The output is consequently a spatial data product rather than a general online isochrone engine.

### 2.2 Schedules, time dependence and shortest paths

Huang (2007) shows why static shortest paths are insufficient for transit: route patterns change, transfers depend on available services, and the best journey varies with the requested time. Pattern First Search carries timestamps through active patterns; our departure sweep similarly propagates arrivals through timed trips and transfers rather than replacing services with average static edges.

Ding et al. (2008) formalise time-dependent shortest paths over continuous departure intervals, while Kanoulas et al. (2006) partition such intervals into road paths with constant optima. Both works define what a congestion-sensitive model requires; by contrast, our OSRM times use static speeds and describe an uncongested network baseline rather than peak-hour travel.

RAPTOR scans timetables in rounds, each round adding at most one transfer, and obtains earliest arrivals without constructing a time-expanded graph; Range RAPTOR extends this method to departure windows and Pareto profiles (Delling et al., 2015). Kim et al. (2026) apply an optimised national version to South Korea, normalise problematic GTFS patterns and derive continuous isochrones from one-to-all searches. Their polygons buffer reachable stops, whereas we retain a grid and record the fastest modal combination for each cell.

### 2.3 Applied accessibility and cartographic choices

Pfertner et al. (2023) provide the closest regional precedent: their EMMA workflow calculates one OTP isochrone per 1.5 km hexagon in Munich, joins it to a 100 m population grid and compares car, bicycle, public transport and bike–ride access. The relevant lesson is not that OTP should be used universally, but that resolution, mode and planning question must be chosen together.

Bonsu and Bonin (2025) study Caen on a 200 m INSEE grid with 15–90 min budgets and PCA, producing a synthesis of modal layers without a car–train chain. Garau et al. (2026) combine space syntax with walking, cycling and wheelchair isochrones, but represent public transport through bus-stop density rather than routed services. These studies show how time fields support questions about low-emission zones, facilities and inclusion, while leaving route composition outside their scope.

Ma et al. (2025) analyse how monocentric road isochrones vary over time and derive intensity and equilibrium indicators from their geometry; their indicators could later reveal whether rail produces concentrated or balanced gains. UrbaLyon's 2024 health-access map performs a complementary applied exercise by combining short walking and cycling access with longer public-transport and car-dependent categories.

Zacher et al. (2026) substantially narrow any claim of national novelty: MAPPER builds open-data graphs, computes network-kernel access to more than 100 opportunity categories and exports about 40 million H3 cells for Germany. It treats public transport as a Monday-morning supply estimate and car travel as free-flow. Our field is narrower, but it makes the car–rail–car relation and the fastest mode explicit; a claim to be the first national multimodal accessibility model would therefore be indefensible.

### 2.4 What the map is allowed to show

Chapelon (2018) requires maps to specify elapsed versus in-vehicle time, measurement locations, study extent, sample density and interpolation. His Paris example shows how interpolation can attribute rail service to places without a station. We measure grid centres and avoid interpolation from stations, although shading whole cells still represents each point as a display footprint rather than uniform access.

Forsch et al. (2021) formalise a separation property: reachable network locations must fall inside a time zone and unreachable ones outside. Their octilinear polygons preserve holes, disconnected components and barriers, thereby avoiding buffers that colour both banks of a river. Our grid avoids station buffers but loses the polygon's precise network boundary. Bronner (2021) proposes anamorphosis as a complementary representation; geographical coordinates remain more suitable for joining and comparing national data.

### 2.5 Corpus map

| Work | Contribution and use |
|---|---|
| Dijkstra (1959) | Exact one-to-all shortest paths; foundation for network expansion |
| Hart et al. (1968) | A* heuristic search; point-to-point orientation |
| Papadias et al. (2003) | IER and INE; spatial pruning before network calculation |
| Deng et al. (2009) | Incremental lower bounds and instance-optimal network queries |
| Potamias et al. (2009) | Landmark distance estimates; approximate acceleration |
| Gubichev et al. (2010) | Path sketches; approximate distance and path reconstruction |
| Ding et al. (2008) | Continuous time-dependent shortest paths |
| Kanoulas et al. (2006) | Fastest paths across speed-pattern intervals |
| Huang (2007) | Pattern-based scheduled-transit routing |
| Gamper et al. (2011) | Formal multimodal isochrone and MINE |
| Gamper et al. (2012) | MINEX; scalable expansion with vertex expiration |
| Krismer et al. (2014) | Incremental isochrones across time budgets |
| Krismer et al. (2017) | MINET/MINETX; tile-region loading |
| Krismer (2017) | Algorithms, data, elevation, averaged isochrones and IsoMap |
| Forsch et al. (2021) | Formally correct schematic isochrones and barriers |
| Chapelon (2018) | Methodological critique of time-space measurement |
| Bronner (2021) | Isochrone versus anamorphosis |
| Bonsu and Bonin (2025) | Fine-grid Caen study; mode-specific accessibility and PCA |
| Garau et al. (2026) | Inclusive and configurational public-space accessibility |
| Ma et al. (2025) | Dynamic road-isochrone indicators |
| Pfertner et al. (2023) | OTP regional hexagon workflow; multimodal and intermodal comparison |
| Kim et al. (2026) | National optimised RAPTOR and continuous transit isochrones |
| Zacher et al. (2026) | National multimodal accessibility fields with opportunity layers |
| UrbaLyon (2024) | Policy-facing regional health-access map |

## 3. Why These Algorithms, and Why Not Others

### 3.1 A* and goal-directed search

A* works well when both endpoints are known and a reliable lower bound can direct the search, but a national isochrone asks for many destinations from many origins. Repeating A* for each origin–destination pair would revisit overlapping parts of the network, so the field requires a different decomposition. The local viewer can reconstruct a directed itinerary after the exhaustive field has been produced.

We therefore use OSRM's preprocessed MLD engine and its Table service for car travel (OSRM, n.d.). The resulting matrices contain shortest-route durations between snapped coordinates, and we do not claim to reproduce OSRM's internal search with our own Dijkstra implementation.

### 3.2 RAPTOR, Range RAPTOR and OpenTripPlanner

OTP is a mature multimodal itinerary planner whose transit routing relies on RAPTOR, which scans timetable arrays in rounds (Delling et al., 2015; OpenTripPlanner, n.d.). Range RAPTOR extends this search to a departure window and Pareto profiles. Pfertner et al. (2023) use OTP for a regional grid, and Kim et al. (2026) apply both RAPTOR and Range RAPTOR at national scale.

We do not use Range RAPTOR as the production core because our unit of analysis is different. We need a reusable station-to-station duration minimised over every departure in the week, not a journey attached to one origin and a bounded departure window. Materialising this minimum also allows the rail matrix to be composed directly with car access and egress through a min-plus operation.

This is an engineering choice, not a claim that Range RAPTOR cannot represent the problem. A Range RAPTOR implementation could reproduce our train matrix, and Kim et al.'s work provides a relevant benchmark. The distinction is that our matrix answers a timetable-wide question: what is the minimum scheduled rail duration between two stations anywhere in the week?

### 3.3 Existing services

OpenRouteService and GraphHopper calculate isochrones around selected points, but they are general routing products rather than national car–train accessibility fields (OpenRouteService, n.d.; GraphHopper, n.d.). Navitia exposes transit journeys and isochrones for configured coverage areas, while Smappen organises access around a selected mode (Navitia, n.d.; Smappen, n.d.). Atelier01's Paris map excludes buses and uses schedules that do not depend on departure time (Atelier01, n.d.). DRIEAT compares mode-specific horizons in Île-de-France, and Mapnificent popularised lightweight web-based transit isochrones (DRIEAT, n.d.; Wehrmeyer, 2017).

These services demonstrate a demand for legible accessibility maps without supplying the same research object. None offers a reproducible, cell-indexed national field that records the fastest car–train combination and can be regenerated from open inputs.

## 4. Method

### 4.1 Measurement units: squares rather than hexagons

The map uses the equal-area LAEA projection in EPSG:3035, from which INSEE constructs its 200 m grid. A 5 km cell is exactly a \(25 \times 25\) block of 200 m cells because both scales share one origin. A department polygon mask restricts the lattice to metropolitan France and excludes Corsica; the national lattice contains 21,626 candidate centres before OSRM snapping.

Hexagons have real advantages: Pfertner et al. (2023) prefer 1.5 km hexagons because they provide comparable sampling with fewer cells and a more even centre-to-edge distance. Bonsu and Bonin (2025) use a 200 m square INSEE grid, while Zacher et al. (2026) use H3 cells, so no tessellation is universally correct.

We retain squares because the analytical unit is a sampled point, not an administrative polygon. Integer row and column indices map directly to dense arrays and raster display, and the same indexing scheme serves OSRM batches, durations and modes. A hexagonal hierarchy would add conversion and aggregation without improving the underlying road or train calculation.

This choice has costs: a square lattice introduces directional sampling bias, and filling an entire cell with one colour implies more uniformity than a centre-point measurement establishes. Hexagonal or overlapping samples should therefore be tested before drawing conclusions from one or two local cells.

### 4.2 Data construction

The road and path geometry is extracted from the Geofabrik OpenStreetMap release for France, and `build.py` filters relevant road classes and ferry or shuttle edges with Osmium before building an OSRM MLD profile (Geofabrik, n.d.). The transit input is the SNCF GTFS feed, whose parent stations form the nodes of the train matrix, while individual stop platforms are mapped to their parent station (transport.data.gouv.fr, n.d.). The current implementation treats the complete timetable for seven consecutive service dates, 11–17 January 2027, as a representative week, so it is exhaustive within that week rather than across the full year. Paris cross-station transfers use an explicit transfer table with a ten-minute buffer; other nearby stations receive a walking penalty and a fixed transfer allowance.

The build creates a train matrix \(G\), station-to-cell times \(M\), cell-to-station times \(V\), a direct car matrix \(D\), and the merged time and mode matrices. Separating \(M\) and \(V\) is necessary because one-way streets make road access asymmetric. All train and car matrices are directed, and merged values are stored in whole minutes.

### 4.3 Train matrix

Let \(S\) be the set of parent stations. For every ordered pair \(s,t\in S\), the train matrix is

\[
G_{s,t}=\min_{r\in\mathcal{R}_{s}} \left(\operatorname{arrival}_t(r)-\operatorname{departure}_s(r)\right),
\]

where \(\mathcal{R}_{s}\) contains every trip departure from \(s\) in the representative week. For each departure, a schedule-aware earliest-arrival search expands along remaining stops of the current trip and may transfer to a later trip after the required waiting time and transfer buffer. The minimum elapsed time over all departures and service days becomes \(G_{s,t}\).

This is a departure sweep rather than a fixed-departure query, so it imposes no arbitrary 08:00 or 09:00 start and selects no "representative" journey per station pair. It nonetheless collapses time into a single minimum duration, which cannot reveal whether a connection is available once a day or every ten minutes. That variability would require a profile or an averaged-isochrone procedure such as those discussed by Krismer (2017).

### 4.4 Car matrices

For each routable cell \(c\) and station \(s\), OSRM supplies \(V_{c,s}\) from cell to station, \(M_{s,c}\) from station to cell, and \(D_{c,d}\) for direct car travel. Coordinates farther than 5 km from the national road network are rejected, which prevents a remote cell from inheriting a route through an unrelated road. At the 200 m local resolution, the snap threshold falls to 400 m, so snapping remains part of the measurement rather than an invisible preprocessing step.

In the national field, walking appears only in station transfers, and the first and last road legs are car legs, whereas the local pipeline adds general walking access and egress. The car matrices represent free-flow travel under the configured OSRM profile and do not model congestion, tolls, parking or hourly changes in road speed. They therefore describe network accessibility rather than observed car commuting time.

### 4.5 Combining car and train

The fastest national journey from cell \(c\) to cell \(d\) is computed as

\[
T_{c,d}=\min\left(D_{c,d},\ \min_{s,t\in S}
\left(V_{c,s}+G_{s,t}+M_{t,d}\right)\right).
\]

The second term is a min-plus product: a car leg to a boarding station, a scheduled train journey, and a car leg from the alighting station. Missing routes are represented by infinity and eliminated by the minimum. This is a choice among complete journeys, not a fusion of two route geometries. The composition is exact with respect to the precomputed durations, but only under the model's assumptions: static car times, station-level transfer rules and one selected timetable week.

The mode matrix separates car-only routes (`0`), routes where rail is strictly faster (`1`), and cases where car and rail differ by less than five minutes (`2`). The label describes the fastest combination retained by the model, not behavioural choice or a complete itinerary. For a displayed route, the application identifies candidate stations and reconstructs the legs with OSRM and the timetable.

### 4.6 From national field to local inspection

The local pipeline uses the national 5 km access table to prune destinations before computing a finer 200 m field from direct car travel, driving or walking access to stations, scheduled rail journeys and car egress. A Dijkstra-style wavefront then extends the reachable area on the grid at 3 km/h from the origin, network boundary and station endpoints.

The local labels distinguish six modal combinations, including car–train and walking–train, but walking ignores rivers, motorways, railway cuttings and other barriers. We accept this shortcut only for exploratory maps, while national train access and car travel come from routed matrices; local interpretations must therefore make the approximation explicit.

### 4.7 Why the representation is useful

The merged matrix supports comparisons that are awkward to perform with one polygon per origin. Every routable cell shares a time unit and modal classification, a station pair can be reused across many journeys, and the local pipeline can apply the same model at 200 m. The field is nevertheless not a continuous surface: a cell centre is a location, whereas the cell is only its display footprint. This distinction follows Chapelon's critique of interpolation and matters for isolated cells or abrupt transitions.

## 5. Discussion and Limits

The main contribution is methodological rather than algorithmic because the literature already supplies exact multimodal isochrone algorithms, scalable timetable routers and national accessibility fields. What this project adds is a transparent articulation of open road, timetable and grid data into one measured object, with reusable national matrices and a consistent local view.

### 5.1 Preliminary validation against RAPTOR

The train sweep was compared with an independent Python RAPTOR implementation over the same GTFS feed, seven service dates, transfer network and all departures for three major stations. For every station reachable in both methods, the minimum weekly travel time was identical:

| Origin | Departures | Current sweep | RAPTOR | Reachable destinations | Different results |
|---|---:|---:|---:|---:|---:|
| Dijon | 1,461 | 24.5 s | 69.7 s | 2,851 | 0 |
| Strasbourg | 3,176 | 60.1 s | 149.5 s | 2,868 | 0 |
| Lyon Part-Dieu | 2,537 | 45.5 s | 119.0 s | 2,852 | 0 |
| Total | 7,174 | 130.1 s | 338.3 s | 8,571 | 0 |

Across these 8,571 origin–destination pairs, we observed no difference in minimum travel time, although the timing comparison concerns our implementation and a non-optimised Python reference RAPTOR rather than RAPTOR engines in general. OTP could not be included because the test environment had no Java runtime or OTP installation, and the car benchmark could not start a local OSRM server.

These results remain conditional because the static car baseline is optimistic during congestion, while one timetable week cannot represent seasonal or disrupted service. Walking is approximated on the local grid and modelled through penalties inside stations, including the ten-minute Paris buffer. The national resolution is too coarse for neighbourhood conclusions, whereas the local map is not a complete national product.

The modal label identifies the fastest retained combination rather than behaviour, reliability or comfort. Square cells can introduce directional and boundary artefacts, and the field measures reachability time rather than the number of accessible opportunities. Further research should therefore compare routing engines, vary the service week, test 200 m, 500 m and 1 km local grids, and assess national sensitivity at 5 km and 10 km.

## 6. Conclusion

We treat an isochrone as a measured accessibility field rather than an interpolated boundary. Road and rail journeys are represented by separate graphs and combined through a car–train–car min-plus operation. Minimising over all scheduled departures avoids prescribing one clock time for the national train matrix, while the static OSRM baseline makes the field reproducible. The same pipeline then permits local inspection at 200 m.

The claim to originality should remain modest because national multimodal accessibility already exists in the literature. What distinguishes this work is the explicit combination of timetable-wide train durations, exhaustive car–train composition, cell-level mode identification and multi-scale reading. Whether this combination reveals patterns unavailable in prior work is an empirical question that the present method alone cannot settle.

## References

Atelier01. (n.d.). *Carte isochrone des transports en commun en Île-de-France*. https://www.atelier01.net/metro/paris/isochrone/

Bonsu, K., & Bonin, O. (2025). Spatial equity in urban mobility: A PCA-based analysis of multimodal accessibility in Caen, France. *Revue Internationale de Géomatique, 34*, 639–654. https://doi.org/10.32604/rig.2025.067000

Bronner, A.-C. (2021). *Tribute to Tobler. L'accessibilité aux lieux : isochrones versus anamorphose*. Cartomob, Toulouse. https://hal.science/hal-03771488

Chapelon, L. (2018). Cartographier l'espace-temps : contraintes et influence des choix méthodologiques. *CFC, 235–236*, 53–63.

Delling, D., Pajor, T., & Werneck, R. F. (2015). Round-based public transit routing. *Transportation Science, 49*(3), 591–604. https://doi.org/10.1287/trsc.2014.0534

Deng, K., Zhou, X., Shen, H. T., Sadiq, S., & Li, X. (2009). Instance optimal query processing in spatial networks. *The VLDB Journal, 18*(3), 675–693. https://doi.org/10.1007/s00778-008-0115-0

DRIEAT. (n.d.). *Applications, plates-formes mises à votre disposition : Isochrones Modus*. https://www.drieat.ile-de-france.developpement-durable.gouv.fr/applications-plates-formes-mises-a-votre-a12462.html

Dijkstra, E. W. (1959). A note on two problems in connexion with graphs. *Numerische Mathematik, 1*, 269–271. https://doi.org/10.1007/BF01386390

Ding, B., Yu, J. X., & Qin, L. (2008). Finding time-dependent shortest paths over large graphs. In *Proceedings of EDBT 2008* (pp. 205–216). ACM.

Forsch, A., Dehbi, Y., Niedermann, B., Oehrlein, J., Rottmann, P., & Haunert, J.-H. (2021). Multimodal travel-time maps with formally correct and schematic isochrones. *Transactions in GIS, 25*(6), 3233–3256. https://doi.org/10.1111/tgis.12821

Gamper, J., Böhlen, M., Cometti, W., & Innerebner, M. (2011). Defining isochrones in multimodal spatial networks. In *Proceedings of CIKM 2011* (pp. 2381–2384). ACM. https://doi.org/10.1145/2063576.2063972

Gamper, J., Böhlen, M., & Innerebner, M. (2012). Scalable computation of isochrones with network expiration. In *SSDBM 2012*, LNCS 7338 (pp. 526–543). Springer. https://doi.org/10.1007/978-3-642-31235-9_35

Geofabrik. (n.d.). *France OpenStreetMap extract*. https://download.geofabrik.de/europe/france.html

Garau, C., Dastoum, M., & Askarizad, R. (2026). Uncovering hidden inequities in access to urban public spaces: A multimodal and configurational accessibility in island cities. *Cities, 179*, 107505. https://doi.org/10.1016/j.cities.2026.107505

GraphHopper. (n.d.). *Isochrones*. https://docs.graphhopper.com/openapi/isochrones

Gubichev, A., Bedathur, S., Seufert, S., & Weikum, G. (2010). Fast and accurate estimation of shortest paths in large graphs. In *Proceedings of CIKM 2010* (pp. 499–508). ACM. https://doi.org/10.1145/1871437.1871501

Hart, P. E., Nilsson, N. J., & Raphael, B. (1968). A formal basis for the heuristic determination of minimum cost paths. *IEEE Transactions on Systems Science and Cybernetics, 4*(2), 100–107. https://doi.org/10.1109/TSSC.1968.300136

Huang, R. (2007). A schedule-based pathfinding algorithm for transit networks using pattern first search. *GeoInformatica, 11*(2), 269–285. https://doi.org/10.1007/s10707-006-0011-y

Kanoulas, E., Du, Y., Xia, T., & Zhang, D. (2006). Finding fastest paths on a road network with speed patterns. In *Proceedings of ICDE 2006*. IEEE.

Kim, S., Cho, H., Lee, S., Yoo, S. M., & Ko, S.-K. (2026). *Efficient computation of transit isochrones using optimized RAPTOR for large-scale networks* [Preprint]. SSRN. https://ssrn.com/abstract=6502088

Krismer, N. (2017). *Enhancing isochrones in multimodal spatial networks* [Doctoral thesis, University of Innsbruck].

Krismer, N., Silbernagl, D., Specht, G., & Gamper, J. (2017). Computing isochrones in multimodal spatial networks using tile regions. In *Proceedings of SSDBM 2017*. ACM. https://doi.org/10.1145/3085504.3085538

Krismer, N., Specht, G., & Gamper, J. (2014). Incremental calculation of isochrones regarding duration. In *Proceedings of the 26th GI-Workshop on Foundations of Databases* (pp. 41–46).

Ma, Y., Xu, M., Qin, X., & Zeng, Y. (2025). Dynamic isochrones development and analysis for the time-effective performances evaluation of road networks. *Journal of Urban Management, 14*, 1311–1327. https://doi.org/10.1016/j.jum.2025.05.001

Navitia. (n.d.). *Navitia mobility APIs*. https://doc.navitia.io/

OpenRouteService. (n.d.). *Isochrones endpoint*. https://giscience.github.io/openrouteservice/api-reference/endpoints/isochrones/

OpenTripPlanner. (n.d.). *OTP architecture: RAPTOR transit routing*. https://github.com/opentripplanner/OpenTripPlanner/blob/dev-2.x/ARCHITECTURE.md

Open Source Routing Machine. (n.d.). *OSRM API documentation*. https://project-osrm.org/docs/

Papadias, D., Zhang, J., Mamoulis, N., & Tao, Y. (2003). Query processing in spatial network databases. In *Proceedings of VLDB 2003* (pp. 802–813).

Pfertner, M., Büttner, B., & Wulfhorst, G. (2023). An open-source modelling methodology for multimodal and intermodal accessibility analysis of workplace locations. *Sustainability, 15*(3), 1947. https://doi.org/10.3390/su15031947

Potamias, M., Bonchi, F., Castillo, C., & Gionis, A. (2009). Fast shortest path distance estimation in large networks. In *Proceedings of CIKM 2009* (pp. 867–876). ACM. https://doi.org/10.1145/1645953.1646033

Smappen. (n.d.). *Tracer une isochrone*. https://www.smappen.fr/documentation/tracer-une-isochrone/

transport.data.gouv.fr. (n.d.). *Horaires SNCF*. https://transport.data.gouv.fr/datasets/horaires-sncf

UrbaLyon. (2024). *Accessibilité aux équipements de santé* [Map].

Wehrmeyer, S. (2017). *Mapnificent* [Public transport travel-time maps]. https://www.mapnificent.net/

Zacher, T., Stille-Hönig, L., & Lienkamp, M. (2026). *National-scale multimodal accessibility fields from open geospatial data* [Preprint]. arXiv:2610.32479. https://arxiv.org/abs/2610.32479
