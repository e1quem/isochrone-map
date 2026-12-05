# Visualizing multimodal isochrones

<br>
<p align="center"><img src="data/figures/Fig1A.png" width="50%"><img src="data/figures/Fig1B.png" width="50%"></p>

*Figure 1: Annecy–Angoulême multimodal isochrone. Left side: the color gradient indicates space-time proximity. Right side: red indicates an optimal route using train and car, green indicates car, and purple indicates that both are equivalent within five minutes.*

## Introduction

Maps tell us a story about physical crow-fly distances. Yet, day-to-day accessibility remains hidden beneath roads, pedestrian paths and public transport networks. Natural elements — rivers, mountains — and urban ones — mere absence of a station — might hinder a journey between two nearby places, while a railway may connect distant cities in a more timely manner than that suggested by physical distance alone. This asymmetry is the scope of this project: producing multimodal isochrones to shed light on current space-time of metropolitan France using GTFS and OSRM. Our pipeline produces (1) a precomputed, 5-kilometer-granularity train-car national isochrone to instantly visualize shortest multimodal routes to any cell of the country, and (2) on-demand 200-meter-granularity car-train-foot isochrones for a 60-minute budget.

We define *multimodal* as the combination of transport modes within a given journey: we use train-car-foot, the most widely used modes in France. Bicycles are excluded, as this efficient way of light and solo travel isn't suitable for groups or luggage. Our definition follows that of Gamper et al. (2011) and Pfertner et al. (2023), whereas other isochrone approaches defined as multimodal are actually comparisons of unimodal maps (Bonsu and Bonin (2025) and Garau et al. (2026)). We maintain an analytical perspective, focusing on optimal travel time, but our pipeline and its compatibility with INSEE data pave the way for various research themes that can be tackled from a space-time approach.

Our contribution is a simple and concrete data visualization pipeline of multimodal isochrones. Maps are visually striking and previous similar studies (Kim et al., 2026; Pfertner et al., 2023; Zacher et al., 2026) do not provide public-oriented interfaces. Isochrones are relevant for policy makers willing to analyse transportation networks, for individuals looking for where to move, where to study or where to go on holidays, and for researchers willing to visualize local accessibility.


## Literature review

Gamper et al. (2011) define an isochrone as *the minimal, possibly disconnected subgraph containing every location that can reach the query point within a duration and by an arrival time*. We diverge from this definition by relaxing the set arrival time condition. Discontinuity is also described by Chapelon (2018) as a "tunnel effect" that we similarly observe in our results. In a multimodal isochrone, walking is by nature continuous in space and time while driving is continuous in time but bounded in space, and public transport is discrete in both.

Dijkstra's (1959) algorithm introduced shortest path finding, followed by the A* algorithm (Hart et al., 1968) that follows a destination-oriented logic. Papadias et al. (2003) extended this work, filtering candidates using straight-line distance before calculating network paths. Deng et al. (2009) work in a similar direction using incremental lower-bounds, and Potamias et al. (2009) as well as Gubichev et al. (2010) accelerate queries using approximation techniques. Algorithms for multimodal isochrones exist: MINE (Gamper et al., 2011), MINEX (Gamper et al., 2012) and MINET/MINETX (Krismer et al., 2017) progressively improved ressource efficient computation of network paths. For GTFS data, RAPTOR (Delling et al., 2015) obtains earliest arrival time given a departure timestamp, and Range RAPTOR extends this method to a departure window. For example, Kim et al. (2026) derive continuous isochrones of reachable stops in South Korea using an optimized RAPTOR. We do not use those algorithms as they rely on a set departure or arrival time and/or are query-oriented: we instead minimise travel times over a representative week of train schedules.

Zacher et al. (2026) provide the closest example to our approach: they build a national-scale isochrone for Germany. Pfertner et al. (2023) also calculate isochrones per 1.5-kilometer hexagon in Munich, linked to a 100-meter population grid, and compare car, bicycle and public transport access. Bonsu and Bonin (2025) study Caen with a 200-meter INSEE grid and 15–90-minute budgets, but do not use a car-train approach: we nevertheless draw inspiration from their 200-meter grid idea for its compatibility with national statistical data. UrbaLyon's 2024 health-access map combines walking, cycling and public transport in a local multimodal isochrone. For the Île-de-France region, the French government produced *Isochrones Modus*, a local public-transport isochrone with a maximum budget of 120 minutes. Traffic-sensitive models (Ding et al., 2008; Kanoulas et al., 2006, Ma et al., 2025) exist: for the moment, we do not use such congestion-aware approaches. Our main contribution is a data visualization one, as current literature supplies sufficient algorithmic material.


### Existing methods

A national precomputed isochrone needs an exhaustive set of origin-destination combinations: approximately half a billion in our national, 5-kilometer granularity case. Hence why we do not use A*, as repeating the algorithm for each pair would be suboptimal whenever parts of the network overlap. We therefore use OSRM's preprocessed Multi-Level Dijkstra (MLD) algorithm to simulate shortest-duration car travel, taking into account road texture, as well as twists and turns of the network.

We do not use existing services such as OpenTripPlanner (OTP), since this accurate tool is query oriented and our exhaustive sweep doesn't match its scope. We do not use the Range RAPTOR used by OTP: our goal is to find the minimum scheduled rail duration between two stations anywhere during our reference week, not to limit ourselves to a singular time window.

Many existing services (OpenRouteService, GraphHopper, Navitia, Smappen, Atelier°1, DRIEAT, Mapnificent) offer isochrone calculations, but are either limited in budget and/or do not offer multimodal isochrones. It's the lack of a high-time-budget multimodal isochrone tool that initially drove this project.

Previous isochrones, such as the rail one presented by Chapelon and Leclerc (2007) [Figure 2], present data as continuous, while train stops are in reality discrete. Chapelon (2018) criticises this interpolation approach. We try to fill this gap by discretizing isochrones using train, car and pedestrian data.

<p align="center"><img src="data/figures/Fig2A.png" width="50%"><img src="data/figures/Fig2B.png" width="50%"></p>

*Figure 2: Comparison of continuous and discrete national isochrones from Paris. Left: Chapelon and Leclerc train isochrone, using interpolation. Right: our multimodal isochrone, with discrete results. Similar trends are observed.*


## Method

In this section, we describe how we achieve our two goals: (1) building a precomputed, 5-kilometer-granularity train-car isochrone map, where users can instantly visualize shortest-path isochrones for any cell in the territory, and (2) building on-demand, 200-meter-granularity train-car-foot isochrones for local visualization with a maximum budget of 60 minutes. We consider a flexible and unconstrained passenger, with no scheduled constraints, who is free to choose the best departure time of the week in order to set optimal lower bounds. Any additional constraint (luggage, reduced mobility, schedule) would be arbitrary, as passenger profiles are highly heterogeneous for a single one to being representative for all users. 

### Data

We use OpenStreetMap community data and the LAEA projection used by INSEE in its 200-meter grid: we can scale this reference using integer multipliers. We focus on metropolitan France, excluding Corsica (ferry times will be added in a future GTFS file). GTFS data comes from [transport.data.gouv.fr](https://transport.data.gouv.fr/datasets/horaires-sncf): the reference week is 11–17 January 2027, a standard Monday to Sunday window. The latest [Geofabrik OpenStreetMap release for France](https://download.geofabrik.de/europe/index.html) is used for road geometry, and Osmium is used to extract relevant features. For Parisian station transfer times, we use values from Google Maps with a 10-minute buffer.

### National scale

The 5-kilometer granularity results from the quadratic cost of computations, in a trade-off with accuracy. At this scale, the grid contains 21,626 cells, of which 21,584 are routable. The precomputed time matrix therefore contains $21{,}584^2=465{,}869{,}056$ cell pairs. While hexagonal cells allow for a more accurate map and are extensively used in the literature, we retain square-shaped cells to ensure INSEE compatibility. Each square is represented by its center: its reference point. It is the latter that is snapped to the closest available road, and a cell is rejected if this dot lies outside of France's borders, or is farther than 5 kilometers from the extracted road network, explaining empty squares in the Alps. We lower this snapping threshold to 400m at the 200-meter resolution.

Using GTFS data, we extract 3,425 parent stations as nodes, of which 3,277 lie within the national borders [Figure 3]. Our reference week covers 15,096 distinct trips, with 9,300 to 9,500 trips being on weekdays, 5,713 on Saturday and 4,964 on Sunday. Trains are mostly regional trains: TER account for 74% of trips, and TGV InOui, Ouigo and Intercités account for 11%. 1,097 coach trips and 384 tram trips are taken into account.

<p align="center">
  <img src="data/figures/Fig3.png" alt="Figure 3 - Stations and direct rail links within the mapped national perimeter" width="50%">
</p>

*Figure 3: Stations and direct rail links within the metropolitan France borders, excluding Corsica.*


Since cells, stations and trips are all finite at the 5-kilometer granularity over our reference week, we follow an exhaustive – almost brute-force – approach to compute the shortest-path between all cells pairs. We compute a $3{,}425 \times 3{,}425$ station-to-station time matrix $G$, station-to-arrival-cell times $M$ ($3{,}425 \times 21{,}584$), origin-cell-to-station times $V$ ($21{,}584 \times 3{,}425$), a direct cell-to-cell car matrix $D$ ($21{,}584 \times 21{,}584$), and the merged time and mode matrices. Let $S$ be the set of parent stations. For every ordered pair $s,t\in S$, the train matrix is

$$
G_{s,t}=\min_{\tau\in\mathcal{D}_{s}}
\left(A_{s,t}(\tau)-\tau\right),
$$

where $D_s$ contains every departure timestamp from $s$ during the reference week, and $A_{s,t}(\tau)$ is the earliest arrival timestamp at station $t$ after departing from $s$ at $\tau$. We set $A_{s,t}(\tau)=+\infty$ when no journey exists. For each departure, our search expands along the remaining stops of the current trip and through later transfers. The minimum elapsed time over all departures and service days becomes $G_{s,t}$. This approach imposes no arbitrary start or arrival time: its goal is to find the shortest possible journey across the reference week. This is also its weakness: an optimal but rare time isn't realistic; we could instead use the average of $x$ fastest train times, or exclude the $y$ fastest train time, as the top finds could be *too* optimal: this would mean departing from our flexible passenger hypothesis. This train sweep was compared against RAPTOR on 8,571 origin–destination pairs, and no differences were observed.

We add a five-minute boarding buffer to account for boarding time before the first train of the journey. The GTFS sweep allows boarding and alighting from the train only in station where GTFS data indicates that those actions are possible and legal. Within $G$, a transfer between two trains at the same station already includes a fixed five-minute buffer. For national isochrones, walking between distinct stations is considered only when their straight-line distance is below 1.5 km; the transfer then costs five minutes plus walking at 3 km/h over 1.3 times that distance.

For the car matrix, for each routable cell $c$ and station $s$, OSRM table queries provide us with $V_{c,s}$ from cell to station, $M_{s,c}$ from station to cell, and $D_{c,d}$ for direct car travel. At the national scale, walking is ignored as it is never faster than driving across a 5-kilometer cell.

When combining our car and train matrices, the fastest national journey from cell $c$ to cell $d$ is computed as

$$
T_{c,d}=\min\left(D_{c,d},\ \min_{\substack{s,t\in S\\ G_{s,t}<+\infty}}
\left(V_{c,s}+G_{s,t}+M_{t,d}+5\right)\right).
$$

The second term is a min-plus product between a car time to a train station, a scheduled train itinerary, and a car ride from the arrival station to the final coordinates. The additional five minutes represent boarding before the first train; they are included in the total journey time and therefore reduce the time available within a budget. Direct car routes receive no railway buffer. Trips following the format car-train-car-train-car were excluded because having a car ready for a connection was assessed as unrealistic. We save the transport mode used to obtain the final fastest time of each cell pair: car-only routes (0), routes where rail is strictly faster (1), and routes where car and rail differ by less than five minutes (2).

We precompute this for the 21,584 routable origin cells, each yielding one row of 21,584 destination times and modes: the final matrices contain approximately 466 million entries. Our final query selects the row corresponding to the cell the user selected, to instantly display the corresponding isochrone. 

### Local scale

Local isochrones follow a similar logic, with a higher granularity (200-meter) that imposes a lower budget (maximum 60 minutes). We use the precomputed 5-kilometer grid as a raw filter of reachable locations from the departure coordinates. We then compute a finer 200-meter grid, filtering candidate stations for the initial car-train leg by excluding those located outside a crow-fly distance circle assuming a speed of 150 km/h times budget circle surrounding the origin coordinates.

Walking is only introduced at this scale. An OSRM foot-routing extract was very large and computationally intensive: we instead model walking estimate at 3 km/h. The two approaches produce almost identical results in our tests, which is the trade-off we face between realism and computational feasibility. Crow-fly walking ignores obstacles: a river can be crossed even if no bridges exist. These cases are rare because foot coverage is limited compared with car and train, and the crow-fly approach does fill a major limitation of OSRM: walking is per nature continuous, hikers needn't explicitly follow mapped path as long as they avoid cliffs and highways. Computing these local isochrones takes 3–6 minutes on average, against over one hour when OSRM foot path finding is used.


<p align="center"><img src="data/figures/Fig4A.png" width="50%"><img src="data/figures/Fig4B.png" width="50%"></p>

*Figure 4: Sixty-minute multimodal isochrone of Dijon. Left: travel-time representation. Right: transport mode.*


## Results

Figure 1 displays a striking example of "spatial inversion" (Chapelon, 2018), where the fastest path (here the dotted line) isn't the shortest one: it instead follows a longer path, through Paris, that gives access to high speed national channels, indicating slow local networks, might it be train or road.

Setting the budget of the isochrone clearly allows us to visualize a "tunnel effect" (Chapelon, 2018), where using the railway network gives access to "islands" that cannot be reached through driving alone. Figure 5 underlines this phenomenon for Lyon and Marseille, with a budget of 3 and 4 hours respectively: Paris and the area surrounding the capital is an island of accessibility.

<p align="center"><img src="data/figures/Fig5A.png" width="50%"><img src="data/figures/Fig5B.png" width="50%"></p>

*Figure 5: Tunnel effect observed around Paris, from Lyon and Marseille*

Since our national map is based on the fastest time between any two cells in the country, we can filter cells that are reachable within a given time budget from a set origin cell. This allows for an easily understandable answer to the question "Where can I go in $x$ minutes from where I live?", as underlined by the timelapse presented in figure 6.

<p align="center"><img src="data/figures/Fig6.gif" width="60%"></p>

*Figure 6: Reachable cells from Bordeaux, from 0 to 180 minutes*

We can also optimize this approach, finding the origin cell that maximises the amount of reachable cells for any given budget, as underlined in figure 7. Paris's central position is highly noticeable, as well as the isolation of Occitania relative to the capital.

<p align="center"><img src="data/figures/Fig7.gif" width="60%"></p>

*Figure 7: Optimal multimodal isochrone, from a 0 to 400 minutes budget*

Given the fact we computed shortest-path for each cell pairs, we can also compute the average time from any origin cell to all other cells of the country. This gives us a fixed, average map for all of France [Figure 8], where values range from 182 to 482 minutes, with Paris being the most "connected" part of the territory, and areas such as Britany and the Italian border being the most isolated ones. A Parisian living in the 12th arrondissement can hence consider that, if he wants to go to any part of the French metropolitan territory, it will take him, on average, 3 hours and 2 minutes using optimal car and train options.

<p align="center"><img src="data/figures/Fig8.png" width="60%"></p>

*Figure 8: Average duration map, color grading represents average shortest-path duration from the origin to all other cells*

Figure 9 shows 60-minute local isochrones for Paris, Toulouse, Lyon and Bordeaux. Tunnel effects can be noticed, and road networks are clearly noticeable. Transportation modes for Dijon at the 60 minutes scale can be seen in Figure 4. They can be found and explored in ``maps/output``, and opened in a web browser if the repo has been locally downloaded.

<p align="center">
  <img src="data/figures/Fig9A.png" width="48%">
  <img src="data/figures/Fig9B.png" width="48%">
</p>
<p align="center">
  <img src="data/figures/Fig9C.png" width="48%">
  <img src="data/figures/Fig9D.png" width="48%">
</p>

*Figure 9: 60 minutes isochrones : Top left: Paris. Top right: Toulouse. Bottom left : Lyon. Bottom right: Bordeaux.*

## Conclusion

Our approach provides space-time visualization of French metropolitan territory using a national precomputed multimodal isochrone as well as high-granularity local isochrones. Our pipeline aims at being at providing optimal yet realistic lower bounds for traveling times, but concrete improvements remain, including (1) implementation of a congestion-aware road system, (2) OSRM foot routing, and (3) averaging optimal train times across the $x$ best results. The project could be further improved by enhancing our GTFS file, adding local transportation networks: subways, buses, trams and ferries. INSEE data needs to be linked in further works to weigh transportation time with population.

## Replication

### Build

Replication is currently tailored for macOS, with Linux and Windows support coming soon. The final clone folder is 13 GB because of the large OSM files. 16 GB of RAM is more than enough to build all required files. Steps:

**(1)** Clone this repository.

**(2)** Make sure Python 3.14.5 is installed.

**(3)** In the terminal, `cd` into the local clone and install the requirements with:
```bash
pip install -r requirements.txt
```

**(4)** Run:
```bash  
python data/build.py
```
which will (1) download the latest OSM release from [geofabrik.de](https://www.geofabrik.de) (5.1 GB file); (2) extract the required routes using Osmium, which is memory-intensive; (3) produce a 680 MB file; (4) delete the initial 5.1 GB OSM file; and (5) build `data/osrm/car`, a 9.9 GB routing dataset.

**(5)** Run:
 ```bash
python scripts/main-general.py 5
```
to generate the precomputed national multimodal isochrone. This computation takes 12 hours on an Apple M2 MacBook Air with 16 GB of RAM, with 8 hours and 50 minutes spent on local OSRM calculations. These calculations are suitable for overnight sessions and require no active monitoring.

**(6)** All set! It is now possible to visualize national isochrones and generate local ones.

### Usage

For **national isochrones**, start a local server using:
```bash
python scripts/main-general.py 5 --serve
```
This will reuse the `data/france-5km-laea` folder that took 12 hours to generate and will open a local server. Opening http://127.0.0.1:8000/maps/map.html in a web browser now gives access to the national isochrone locally. We use the [Géocodage API](https://data.geopf.fr/geocodage/openapi) for reverse address search. Use `Ctrl+C` in the terminal to close all processes related to the server.

For **local isochrones**, use this command:
 ```bash  
python scripts/main-individual.py --nom {Name} --coord {xx.xxxxx,yy.yyyyy}
```
For example, the map `maps/output/Dijon_1h_0.2km.html` was generated using `python3 scripts/main-individual.py --nom Dijon --coord 47.3220,5.0415`; computation took 4 minutes and 41 seconds. Query options can be displayed using `python3 scripts/main-individual.py --help`.


## References

Atelier01. (n.d.). *Carte isochrone des transports en commun en Île-de-France*. https://www.atelier01.net/metro/paris/isochrone/

Bonsu, K., & Bonin, O. (2025). Spatial equity in urban mobility: A PCA-based analysis of multimodal accessibility in Caen, France. *Revue Internationale de Géomatique, 34*, 639–654. https://doi.org/10.32604/rig.2025.067000

Bronner, A.-C. (2021). *Tribute to Tobler. L'accessibilité aux lieux : isochrones versus anamorphose*. Cartomob, Toulouse. https://hal.science/hal-03771488

Chapelon, L., & Leclerc, R. (Eds.). (2007). *Accessibilité ferroviaire des villes françaises en 2020*. La Documentation française. https://hal.science/hal-03050903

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
