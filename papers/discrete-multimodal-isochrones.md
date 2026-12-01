# Discrete Multimodal Isochrones: Measuring Car–Train Accessibility in France

## 1. Introduction

Isochrone maps describe a geography of time rather than straight-line distance. They are useful for planning because roads, stations, schedules and local access do not transform space uniformly: two nearby places may be separated by a river, a motorway or the absence of a station, while two distant places may be connected by a fast rail service. Chapelon (2018) therefore argues that accessibility maps must state where, when and with which transport systems a measurement is made. A map that omits these choices can suggest continuous accessibility across spaces that are not actually served.

This paper presents a discrete method for measuring car–train accessibility in metropolitan France. The purpose is not to replace itinerary planners. It is to produce a reusable travel-time field that answers a different question: which places can be reached within a time budget when car, walking and the SNCF timetable may be combined? The national dataset is computed at a 5 km grid step; a local pipeline uses the same register at 250 m for inspection around one origin.

We use *multimodal* to mean the use of more than one transport mode along a journey, rather than the simple presentation of several unimodal maps. This distinction follows Gamper et al. (2011), who represent continuous pedestrian and road edges and discrete, scheduled transit edges in one network. Applied studies use both conventions: Pfertner et al. (2023) explicitly distinguish multimodal and intermodal chains, whereas Bonsu and Bonin (2025) and Garau et al. (2026) largely compare modes while combining their resulting indicators. Our output records the modal set that produces the fastest measured journey.

The project makes a deliberately limited contribution. RAPTOR-based national analysis, regional intermodal grids and country-scale accessibility fields already exist (Kim et al., 2026; Pfertner et al., 2023; Zacher et al., 2026). We do not propose a new general shortest-path algorithm. The contribution is a reproducible pipeline and a particular representation of accessibility: a regular cell grid in which every routable cell receives a minimum car or car–train journey time and a coarse modal label. Nationally, the current build contains 3,425 parent stations, 47,524 candidate grid cells and 22,108 routable origins. With 5 km cells, all routable origin–destination pairs amount to 488,763,664 entries. The purpose of precomputation is to make this exhaustive object tractable and reusable.

Two qualifications frame the claims below. First, we measure travel-time reachability, not access to opportunities. Unlike MAPPER or census-based studies, the present field does not yet count hospitals, jobs or residents reachable from each cell. Second, the car matrix is a static, uncongested OSRM baseline and the train matrix represents one complete timetable week. The results are therefore analytical estimates, not observations of realised journeys.

## 2. Literature Review

This is a targeted review of the 24 documents in `papers/`, supplemented by official documentation for the cited services. It is not a systematic review, and statements of novelty below refer only to this corpus.

### 2.1 From shortest paths to reachable subgraphs

Dijkstra (1959) defines shortest paths by expanding nodes in increasing cost from a source. A* (Hart et al., 1968) instead orders expansion with a lower-bound estimate towards a chosen destination. Both preserve exactness under their stated conditions, but A* is intrinsically goal-directed and is therefore a natural point-to-point router rather than an exhaustive all-destination enumerator.

Papadias et al. (2003) couple spatial filtering with network distance. Incremental Euclidean Restriction removes candidates using straight-line distance before calculating network distance, while Incremental Network Expansion traverses the network from the query point. Deng et al. (2009) tighten this idea with an incremental lower-bound framework and prove instance-optimal data access. Potamias et al. (2009) and Gubichev et al. (2010) accelerate point-to-point queries through landmarks and path sketches, but accept approximation. We use spatial bounds for pruning while retaining exact OSRM values; approximate distances can change a cell's class near a time threshold.

An isochrone is a reachability relation, not one shortest path. Gamper et al. (2011) define it as the minimal, possibly disconnected subgraph containing every location that can reach the query point within a duration and by an arrival time. Walking and road travel are continuous in space and time; public transport is discrete in both. Their MINE algorithm expands only relevant network portions. MINEX adds vertex expiration to reduce memory (Gamper et al., 2012), subsequent work reuses prior isochrones across durations (Krismer et al., 2014), and MINET/MINETX loads chunks as tile regions to reduce I/O (Krismer et al., 2017). Krismer's (2017) thesis extends this programme with averaged and time-invariant isochrones, elevation and user profiles, dataset construction and the IsoMap interface.

Our strategy is a different engineering trade-off. We materialise all-cell travel times once and reuse them as a lookup table. Online queries become matrix operations, but measurement points are fixed and routing-engine assumptions are inherited. The result is a spatial data product rather than a general online isochrone engine.

### 2.2 Schedules, time dependence and shortest paths

Huang (2007) shows why static shortest paths fail for transit: route patterns change, waiting and transfers depend on the timetable, and the best journey depends on the requested time. Pattern First Search carries timestamps through active route patterns. Our departure sweep follows the same principle by propagating arrivals through timed trips and transfers rather than assigning each service an average static edge.

Ding et al. (2008) formalise time-dependent shortest paths over a continuous departure interval, and Kanoulas et al. (2006) partition such an interval into subintervals with the same fastest road path. These works define what a congestion-sensitive extension would require. Our OSRM car times use static speeds and therefore describe a network baseline, not peak-hour travel.

RAPTOR scans timetables in rounds, each round adding at most one transfer, and returns earliest arrivals without a time-expanded graph (Delling et al., 2015). Range RAPTOR handles a departure window and Pareto profiles. Kim et al. (2026) apply an optimised version to South Korea's national GTFS, normalise problematic trip patterns, vectorise walking connections and generate continuous isochrones from one-to-all searches. It is the closest national transit comparator. Their polygon construction buffers reachable stops with remaining walking time; we retain a grid and the fastest modal combination per cell.

### 2.3 Applied accessibility and cartographic choices

Pfertner et al. (2023) provide the closest regional precedent. EMMA calculates one OTP isochrone per 1.5 km hexagon in Munich and joins it to a 100 m population grid. It compares car, bicycle, public transport and bike–ride accessibility and demonstrates why mode-specific and intermodal views should coexist. The relevant lesson is the explicit relation between resolution, mode and planning question, not a universal preference for OTP.

Bonsu and Bonin (2025) study Caen on a 200 m INSEE grid with OTP, 15–90 min budgets, facility counts and PCA. Their multimodal synthesis compares mode-specific layers; it does not construct a car–train chain. Garau et al. (2026) combine space syntax with OpenRouteService walking, cycling and wheelchair isochrones for public squares in Sardinia. Their transport dimension is bus-stop density inside catchments rather than routed bus travel. Both studies show the range of questions a time field may serve, including low-emission zones, facility access and inclusion.

Ma et al. (2025) compare monocentric road isochrones over time in Guangzhou and Foshan and derive intensity and equilibrium indicators from their shapes. Their object is road-network performance, but their indicators could later test whether rail produces concentrated or balanced gains. UrbaLyon's 2024 health-access map combines short walking and cycling access, 10–20 min combinations, 20–45 min public transport, and car-dependent or inaccessible areas. It is an application example rather than an algorithm.

Zacher et al. (2026) substantially narrow any claim of national novelty. MAPPER builds walk, bicycle, car and public-transport graphs from open data, computes network-kernel access to over 100 opportunity categories, and exports about 40 million H3 cells for Germany. It treats public transport as a 07:00–09:00 Monday supply estimate and car travel as free-flow. Our field is narrower, but it materialises an explicit car–rail–car relation and records whether the fastest route uses rail. "First national multimodal accessibility" would therefore be indefensible.

### 2.4 What the map is allowed to show

Chapelon (2018) asks that maps specify elapsed versus in-vehicle time, exact measurement points, study extent, sample density and interpolation. His Paris example shows how interpolation can assign rail accessibility to places without rail service. We keep measured values at grid centres and do not interpolate from stations. We still shade whole cells, so a colour denotes a sampled point plus a display footprint, not uniform access over the cell.

Forsch et al. (2021) require a separation property: reachable network locations must lie inside a time zone and unreachable ones outside. Their octilinear polygons preserve holes and disconnected components and are clipped at barriers. This directly criticises station buffers, which can colour both banks of a river. Our grid avoids inventing values from station buffers but gives up the polygon's precise network boundary. Bronner (2021) offers anamorphosis as a complementary way to show time-space deformation; geographical coordinates remain preferable for joining and comparing national data.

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

A* is effective when both endpoints are known and a useful lower bound toward the destination exists. A national isochrone instead asks for all destinations, or a dense subset of them, at many origins. Running A* separately for every destination would repeatedly explore overlapping networks. A one-to-all search does not have a single destination toward which a heuristic can point. For the local itinerary reconstruction in our viewer, a directed route is again useful, but the exhaustive field is produced before that point-to-point request.

We consequently use OSRM's preprocessed routing engine for car travel. OSRM builds an MLD hierarchy from OpenStreetMap and its Table service returns many-to-many duration matrices (OSRM, n.d.). The output contains the OSRM shortest-route duration between snapped coordinates; we do not claim to recompute the internal search with our own Dijkstra implementation.

### 3.2 RAPTOR, Range RAPTOR and OpenTripPlanner

OTP is a mature application for multimodal itinerary planning. Its current architecture uses RAPTOR for transit routing (OpenTripPlanner, n.d.), and RAPTOR was introduced specifically as a round-based, timetable-array algorithm (Delling et al., 2015). Range RAPTOR extends a query to a departure window and supports profile searches suitable for "what journeys are available between 08:00 and 09:00?" The approach is used in operational accessibility workflows; Pfertner et al. (2023) use OTP for a regional grid, and Kim et al. (2026) rely on both RAPTOR and Range RAPTOR at national scale.

We do not use Range RAPTOR as the core of this pipeline for three connected reasons:

1. Our query is not tied to one departure clock. We want a station-to-station duration that is minimised over every relevant departure in a complete week.
2. A Range RAPTOR profile is usually attached to an origin and a bounded time range. We need a reusable all-station duration matrix that can later be composed with car access and egress matrices.
3. The final search includes a direct-car alternative and two static road legs. Materialising the minimum train duration makes the cross-modal composition a min-plus operation rather than an online combination of heterogeneous routing timetables.

This is an engineering choice, not a claim that Range RAPTOR cannot represent the problem. A Range RAPTOR implementation could be compared with our departure sweep, and Kim et al.'s results provide a sound benchmark. The distinction is that our matrix answers "what is the minimum scheduled train time between two stations anywhere in the timetable week?", whereas a conventional routing request usually asks "what is the best journey from this station at or near this time?"

### 3.3 Existing services

OpenRouteService and GraphHopper can calculate isochrones around one or more points, but they are general routing products rather than national car–train accessibility fields (OpenRouteService, n.d.; GraphHopper, n.d.). Navitia exposes public-transport journey and isochrone services for configured coverage areas (Navitia, n.d.). Smappen presents a commercial interface organised around selecting a travel mode; its public-transport coverage is necessarily bounded by available network data (Smappen, n.d.). Atelier01's Paris map is closely related but explicitly excludes buses and uses no departure-dependent schedules (Atelier01, n.d.). DRIEAT's Isochrones Modus application compares travel times by mode and horizon in Île-de-France (DRIEAT, n.d.). Mapnificent popularised lightweight public-transport isochrone exploration on the web (Wehrmeyer, 2017).

These services demonstrate demand for legible accessibility maps. They do not supply the same research object: a reproducible, all-France, cell-indexed result that allows direct inspection of the fastest mode and can be regenerated from open inputs.

## 4. Method

### 4.1 Measurement units: squares rather than hexagons

The map uses a regular latitude–longitude grid whose north–south spacing is converted to kilometres at mean French latitude; east–west spacing is adjusted by the cosine of that reference latitude. Each cell is indexed by integer coordinates \((i,j)\) and represented by its centre. The national grid has 47,524 cells inside the French bounding box, of which 22,108 can be snapped to the road network. This distinction is important: the project does not cover every square kilometre of France with an equally reliable sample.

Hexagons have real advantages. Pfertner et al. (2023) prefer 1.5 km hexagons because they achieve comparable sampling detail with about 30% fewer cells and because the distance from a centre to its boundary is more even than for squares. Bonsu and Bonin (2025) instead use a 200 m square INSEE grid, while Zacher et al. (2026) use H3 cells. There is therefore no universal correct tessellation.

We retain squares for four reasons:

- the analytical unit is a sampled point inside a network, not an administrative or population polygon;
- integer row/column indices map directly to dense NumPy matrices and raster display;
- OSRM batches, direct arrays, modal arrays and map tiles share the same indexing scheme;
- conversion to a hexagonal hierarchy adds an indexing and reaggregation step that does not improve the underlying road or train calculation.

This choice has costs. A square grid introduces directional sampling bias, and a nominal kilometre spacing is not an exact metric square throughout France. Moreover, filling an entire cell with one colour may imply a uniformity that the centre-point measurement does not establish. Hexagonal or overlapping samples should be tested in a sensitivity analysis before making local claims at the scale of one or two cells.

### 4.2 Data construction

The road and path geometry is extracted from the Geofabrik OpenStreetMap release for France (Geofabrik, n.d.). `build.py` filters relevant road classes and ferry or shuttle edges with Osmium, then builds an OSRM MLD profile. The transit input is the SNCF GTFS feed (transport.data.gouv.fr, n.d.). Parent stations are the nodes of the train matrix; individual stop platforms are mapped to their parent station. The current implementation treats the complete timetable for seven consecutive service dates, 11–17 January 2027, as a representative week. It is therefore exhaustive within that week, not across the full year. Paris cross-station transfers use an explicit transfer table with a ten-minute buffer; other nearby stations receive a walking penalty and a fixed transfer allowance.

The build creates five main artefacts: a train matrix \(G\), station-to-cell car times \(M\), cell-to-station car times \(V\), a direct cell-to-cell car matrix \(D\), and the merged time and mode matrices. Separating \(M\) and \(V\) is necessary because one-way streets make road access asymmetric. The train and car matrices are directed, and all merged values are stored in whole minutes.

### 4.3 Train matrix

Let \(S\) be the set of parent stations. For every ordered pair \(s,t\in S\), the train matrix is

\[
G_{s,t}=\min_{r\in\mathcal{R}_{s}} \left(\operatorname{arrival}_t(r)-\operatorname{departure}_s(r)\right),
\]

where \(\mathcal{R}_{s}\) contains every trip departure from \(s\) in the representative week. For each departure, a schedule-aware earliest-arrival search expands along remaining stops of the current trip and may transfer to a later trip after the required waiting time and transfer buffer. The minimum elapsed time over all departures and service days becomes \(G_{s,t}\).

This is a departure sweep rather than a fixed-departure query. It does not impose an arbitrary 08:00 or 09:00 start and it does not select one "representative" journey per station pair. It does, however, collapse time into a single minimum duration. The matrix consequently cannot reveal whether that duration is available once a day or every ten minutes; that temporal variability requires a profile or an averaged-isochrone procedure such as those discussed by Krismer (2017).

### 4.4 Car matrices

For each routable cell \(c\) and station \(s\), OSRM returns shortest-route durations in a static network:

- \(V_{c,s}\): car time from cell centre \(c\) to station \(s\);
- \(M_{s,c}\): car time from station \(s\) to cell centre \(c\);
- \(D_{c,d}\): direct car time from cell \(c\) to cell \(d\).

Coordinates farther than 5 km from the routable network are rejected at the national resolution. This prevents a remote cell from inheriting a misleading route through a distant road. At 250 m local resolution, the corresponding snap threshold is 500 m. These thresholds make snapping part of the measurement, not an invisible preprocessing detail.

In the national field, walking appears only in station transfers; the first and last road legs are car legs. The local pipeline adds general walking access and egress. The car matrices represent free-flow travel under the configured OSRM profile. They do not model congestion, tolls, parking, or changes in road speed by hour. They are therefore closer to network accessibility than to observed car commuting time.

### 4.5 Combining car and train

The fastest national journey from cell \(c\) to cell \(d\) is computed as

\[
T_{c,d}=\min\left(D_{c,d},\ \min_{s,t\in S}
\left(V_{c,s}+G_{s,t}+M_{t,d}\right)\right).
\]

The second term is a min-plus product: a car leg to a boarding station, a scheduled train journey, and a car leg from the alighting station. Missing routes are represented by infinity and eliminated by the minimum. This is a choice among complete journeys, not a fusion of two route geometries. The composition is exact with respect to the precomputed durations, but only under the model's assumptions: static car times, station-level transfer rules and one selected timetable week.

The mode matrix stores a deliberately simple classification:

- `0`: car-only route;
- `1`: a train route is strictly faster;
- `2`: car and train differ by less than five minutes.

The label describes the fastest combination retained by the model, not the traveller's entire behavioural choice process. It also does not store a route geometry. For a displayed itinerary, the local application identifies candidate stations and reconstructs the detailed legs with OSRM and the timetable.

### 4.6 From national field to local inspection

The local pipeline uses the national 5 km car-access table to prune possible destinations, then computes a finer 250 m field around the selected origin. It combines:

- direct car travel;
- walking or driving from the origin to a station;
- scheduled rail travel;
- driving from an alighting station to a destination;
- a grid-based walking estimate from the origin, from the network boundary and from station endpoints.

The local mode labels distinguish car, walking, car–train, walking–train, walking–car–train and car–walk combinations. The walking estimate is a Dijkstra-style wavefront over grid neighbours at 3 km/h. It currently ignores rivers, motorways, railway cuttings and other barriers. This "shortcut" is accepted only for the exploratory 250 m layer; the national train-access and car matrices still come from routed networks. The limitation must be explicit in any local interpretation.

### 4.7 Why the representation is useful

The merged matrix supports three operations that are awkward to perform with one polygon per origin:

1. **National comparison.** Every routable cell has the same time unit and a comparable modal label.
2. **Reuse.** A station pair is calculated once and may appear in many cell-to-cell journeys.
3. **Articulation of scales.** The local pipeline re-evaluates the same model and data sources at 250 m.

The field is nevertheless not a continuous surface. A cell centre is a location; the cell is its display footprint. This distinction follows Chapelon's critique of interpolation and is essential for interpreting isolated cells or abrupt transitions.

## 5. Discussion and Limits

The main contribution is methodological rather than algorithmic. The literature already supplies exact multimodal isochrone algorithms, scalable timetable routers and national accessibility fields. What this project adds is a transparent articulation of open road, timetable and grid data into one measured object, with reusable national matrices and a consistent local view.

Several limitations constrain interpretation:

- the car baseline is static and therefore optimistic during congestion;
- the timetable is one complete week, not a seasonal or disruption-aware service;
- walking is approximated on a straight grid in the local layer and only inside stations elsewhere;
- transfer penalties are model parameters, including a ten-minute Paris buffer;
- the 5 km national resolution is too coarse for neighbourhood conclusions, while the 250 m local map is not a complete national product;
- the modal label records the fastest retained combination, not actual travel behaviour, reliability or comfort;
- squares can introduce directional and boundary artefacts;
- the field measures reachability time, not the number of accessible opportunities.

The next analytical steps should therefore be validation rather than additional features. A sample of car journeys should be compared across routing engines; train journeys should be checked against an independent RAPTOR/OTP implementation; the representative week should be varied; 250 m, 500 m and 1 km local fields should be compared; and the national grid should be tested at 5 km and 10 km. Such tests would show whether observed discontinuities are network effects or artefacts of discretisation.

## 6. Conclusion

This project treats an isochrone as a measured accessibility field rather than an interpolated boundary. Road and train journeys are represented by their own graphs and combined through a car–train–car min-plus operation. Taking the minimum over all scheduled departures removes the need to prescribe one clock time for the national train matrix, while a static OSRM baseline makes the result reproducible. The same pipeline then allows local inspection at 250 m.

Its claim to originality should remain modest. National multimodal accessibility already exists in the literature. The defensible contribution is a specific, open and explicit combination of timetable-wide train durations, exhaustive car–train composition, cell-level mode identification and multi-scale reading. Whether that combination reveals patterns unavailable in prior work is an empirical question, not something the present method alone can establish.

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
