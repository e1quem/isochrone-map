# Discrete Multimodal Isochrones

## Introduction

Maps show physical crow-fly distances of our environment. Yet, day-to-day accessibility remains hidden beneath roads, pedestrian paths and public transport network. Natural elements — rivers, mountains — and urban ones — mere absence of a station — might hinder a journey between two nearby places, while a railway may connect distant cities in a more timely manner than that suggested by physical distance alone. That is the scope of this project: producing multimodal isochrones to grasp a concrete understanding of current time-space in metropolitan France using GTFS and OSRM. Our pipeline produces (1) a pre-computed, 5km granularity train-car national isochrone to instantly visualize shortest path combos to any cell of the country, and (2) on-demand 200m granularity car-train-foot isochrones for 60 minutes visualization. 

We define multimodal as the combination of transport modes within a unique journey : we use train-car-foot, the most democratized techniques in France. Bicycles are excluded, as this excellent way of light and solo travel isn't suitable for groups or luggage. Our definition follows that of Gamper et al. (2011) and Pfertner et al. (2023), whereas other isochrone approaches defined as multimodal are actually comparisons of unimodal maps (Bonsu and Bonin (2025) and Garau et al. (2026)). We maintain an analytical perspective, focusing on optimal travel times, but our pipeline and its compatibility with INSEE data paves the way for various research thematics that can be tackled from a space-time approach.

Our contribution is a simple and concrete data visualization pipeline of multimodal isochrones. Maps are visually striking and previous similar studies (Kim et al., 2026; Pfertner et al., 2023; Zacher et al., 2026) provide less direct public-facing interfaces. Such isochrones are useful for policy makers willing to analyze transportation networks, for private individuals looking for where to move, where to study or where to go on holidays, or for researchers willing to visualize isochrones.




## Literature Review


Gamper et al. (2011) define an isochrone as *the minimal, possibly disconnected subgraph containing every location that can reach the query point within a duration and by an arrival time*. We diverge from this definition by relaxing the set departure or arrival time condition. Discontinuity is also described by Chapelon (2018) as a "tunnel effect" that we similarly observe in our results. In a multimodal isochrone, walking is per nature continuous in space and time while driving is continuous in time but bounded in space and public transport is discrete in both.

Dijkstra's (1959) algorithm introduced shortest path finding, followed by A* (Hart et al., 1968) in a destination-oriented logic. Papadias et al. (2003) extended this work, filtering candidates using straight-line distance before calculating network paths. Deng et al. (2009) work in a similar direction using incremental lower-bounds, and Potamias et al. (2009) and Gubichev et al. (2010) accelerate queries using approximation techniques. Algorithms for multimodal isochrones exist : MINE (Gamper et al., 2011), MINEX (Gamper et al., 2012) and MINET/MINETX (Krismer et al., 2017) progressively improved how network paths were computed. For GTFS data, RAPTOR (Delling et al., 2012, journal version 2015) obtains earliest arrival time given a departure timestamp, and Range RAPTOR extends this method to departure windows. For example, Kim et al. (2026) derive continuous isochrones of reachable stops in South Korea using an optimized RAPTOR. We do not use those algorithms as they rely on a set departure or arrival time and/or are query-oriented: we instead minimise travel times over a representative week.


Zacher et al. (2026) provide the closest example to our approach: they build a national scale isochrone for Germany. Pfertner et al. (2023) also calculate isochrones per 1.5km hexagon in Munich, linked to a 100m population grid and compare car, bicycle and public transport access. Bonsu and Bonin (2025) study Caen with a 200m INSEE grid with 15-90min budgets, but do not use a car-train approach: we use their 200m grid for its compatibility with national statistical data. UrbaLyon's 2024 health-access map combines walking, cycling and public-transport in a local multimodal isochrone. For Île-de-France, the French government produced Isochrones Modus, for public transport isochrone in the area with a maximum budget of 120 minutes. Traffic-sensitive models (Ding et al., 2008; Kanoulas et al., 2006, Ma et al., 2025) exist: for the moment, we use static travel speeds.


## Existing methods

A national pre-computed isochrone needs exhaustive destinations-source combos : up to half a billion in our case. Hence why we do not use A*, as repeating the algorithm for each pair would be suboptimal as parts of the network overlap. We therefore use OSRM's preprocessed Multi-Level Dijkstra (MLD) for car travel, fetching shortest-route durations for a realistic road network. 

We do not use existing services such as OpenTripPlanner (OTP), as this accurate tool is query oriented and our exhaustive sweep doesn't match its scope. We nevertheless retain it as a comparison target. We do not use the Range RAPTOR used by OTP, as our goal is to find the minimum scheduled rail duration between two stations anywhere during our reference week.

Many existing services (OpenRouteService, GraphHopper, Navitia, Smappen, Atelier°1, DRIEAT, Mapnificent) offer isochrone calculations, but are either limited in budget and/or do not offer multimodal isochrones. It's the lack of a high time-budget multimodal isochrone tools that initially drove this project.


## Method

In this section, we describe how we achieve our two goals : (1) building a pre-computed 5km granularity train-car isochrone map, where users can instantly visualize shortest-path isochrones for any cell of territory and (2) building on-demand 200m granularity train-car-foot isochrones for local visualisation with a maximum budget of 60 minutes.

Our maps uses the LAEA projection used by INSEE in its 200m grid: we can scale this reference for any granularity. We focus on metropolitan France, excluding Corsica (ferry times will be added in an improved GTFS file).

### Data

GTFS data comes from [transport.data.gouv.fr](https://transport.data.gouv.fr/datasets/horaires-sncf)and we use the second week of January as our reference week. For road geometry, with use the latest [Geofabrik OpenStreetMap release for France](https://download.geofabrik.de/europe/index.html), from which we use Osmium to extract relevant features. For Parisian stations transfer times, we use transfer times given by Google Maps public transport routing with a 10min buffer. Transfers to nearby stations receive a walking penalty and a fixed transfer buffer. 


### National isochrones

The 5km granularity choice of the national map stems from the exponential nature of the computations, in a trade-off between accuracy and computation time: 21,626 5km cells give $21,626^2$ cell combos to compute. We retain the square shape instead of hexagonal cells for INSEE compatibility.


### Train approach

Using our GTFS data, we create a train matrix \(G\), station-to-cell times \(M\), cell-to-station times \(V\), a direct car matrix \(D\), and the merged time and mode matrices. Separating \(M\) and \(V\) is necessary because one-way streets make road access asymmetric. 

Using GTFS stations as nodes, let \(S\) be the set of parent stations. For every ordered pair \(s,t\in S\), the train matrix is

\[
G_{s,t}=\min_{r\in\mathcal{R}_{s}} \left(\operatorname{arrival}_t(r)-\operatorname{departure}_s(r)\right),
\]

where \(\mathcal{R}_{s}\) contains every trip departure from \(s\) in the representative week. For each departure, a schedule-aware earliest-arrival search expands along remaining stops of the current trip and may transfer to a later trip after the required waiting time and transfer buffer. The minimum elapsed time over all departures and service days becomes \(G_{s,t}\).

This train sweep was compared against RAPTOR on 8,571 origin–destination pairs, and no differences were observed. This is the departure sweep previously mentioned: we impose no arbitrary start and instead search the shortest time across the entire week, even if this connection might be available only once in our reference week: here lies the weakness of our optimal approach. We could instead use the average of top $x$ times, but we for the moment focus on a single optimal time rather than on a representative result. 

### Car matrix

For the car matrix, for each routable cell \(c\) and station \(s\), OSRM supplies \(V_{c,s}\) from cell to station, \(M_{s,c}\) from station to cell, and \(D_{c,d}\) for direct car travel. Our snapping logic rejects any coordinate farther than 5km from the extracted road network. At the 200 m local resolution, this snap threshold falls to 400 m.

Given the 5km scale of the national scale, walking is ignored as it is never faster than driving on such lengths. The car matrices do not take into account congestion, they simply describe empty roads driving conditions as computed by OSRM, not peak hour commuting times. 

When combining our car and train matrices, the fastest national journey from cell \(c\) to cell \(d\) is computed as

\[
T_{c,d}=\min\left(D_{c,d},\ \min_{s,t\in S}
\left(V_{c,s}+G_{s,t}+M_{t,d}\right)\right).
\]

The second term is a min-plus product: a car leg to a boarding station, a scheduled train journey, and a car leg from the alighting station. Missing routes are represented by infinity and eliminated by the minimum. This is a choice among complete journeys: we never fusion two independent geometries to stick to realistic and doable paths. 

We distinguish the mode of the fastest time obtained for each cell: car-only routes (`0`), routes where rail is strictly faster (`1`), and cases where car and rail differ by less than five minutes (`2`). The label describes the fastest combination 

For local paths, we use the precomputed national 5km matrix to have a raw filter of reachable locations from the departure point. We then compute a finer 200m field. At this scale, we introduce the walking option. Adding an OSRM of foot path was extremely heavy and extremely computation intensive: we observe that a crow-fly, 3 km/h walking simulation obtained almost exactly similar results. This is our tradeoff, where we move away from OSRM accuracy to go into approximate territories. Crow-fly walking simulation is hindered by obstacles: a railway or a river might not be reachable. However, it also fills a major bias of OSRM: individual do not need to stick to defined paths, walking is continuous and not limited to map paths. Introduction of pedestrian transport mode distinguishes more transport modes. 

Our main contribution is a data visualization one, as current literature supplies with sufficient algorithmic material. 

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
