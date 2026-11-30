# Literature review

### GAMPER et al., Defining isochrones in multimodal spatial networks
https://dl.acm.org/doi/10.1145/2063576.2063972

"*An isochrone in a spatial network is the minimal, possibly disconnected subgraph that covers all locations from where a query point is reachable within a given time span and by a given arrival time.*"

Ils étudient des isochrones avec horaire de départ fixe.

"*Reachability analyses are important in many applications of spatial network databases.*"

"*Spatial networks can be classified as continuous or discrete along, respectively, the space and the time dimension. Continuous space means that all points on an edge are accessible, whereas in a discrete space network only the vertices can be accessed Continuous time networks can be traversed at any point in time, discrete time networks follow an associated schedule. For instance, the pedestrian network is continuous in time and space, whereas public transport systems are discrete in both dimensions.*"

"*Most of the past research work in spatial network databases is on shortest path (SP), nearest neighbor (NN), and range queries, predominantly in continuous road networks, e.g.. Dijkstra’s incremental network expansion algorithm is the most basic solution to the SP problem and inﬂuenced much of the later works. The A∗ algorithm uses a lower bound estimate of the SP to get a more directed search with less vertex expansions. Papadias et al. present two disk-based frameworks for different network queries: Incremental Euclidean Restriction (IER) repeatedly uses the Euclidean distance to reduce the number of objects for which the network distance is computed; Incremental Network Expansion (INE) is an adaptation of Dijkstra’s SP algorithm. Deng et al. improve over Papadias et al. by exploiting the incremental nature of the lower bound to limit the number of distance calculations to only vertices in the ﬁnal result set*"

"*For traffic networks that are too large for exact solutions in reasonable time, efficient approximation techniques have been proposed, most prominently based on the landmark embedding technique and sketch-based frameworks, e.g.. While most of the works assume a fixed cost value associated with each edge, only a few models support time-varying edge costs. There is far less work on schedule-based transportation networks and networks that support different transportation modalities*."

"*Isochrones have been introduced informally by Bauer et al. together with a main memory evaluation algorithm that suffers from a high initial loading cost and is limited by the available memory since the entire network is loaded.*"

Intéressant, mais le but est de ne pas charger tout le network dans la mémoire. C'est quelle portion de notre algorithme ? Nous ce qui nous pose problème ce sont les nombreuses requêtes OSRM. J'ai l'impression que ce n'est pas très utile.

### DIJKSTRA, A note on two problems in connexion with graphs

### HART et al., A formal basis for the heuristic determination of minimum cost paths 
A*


### PAPADIAS et al., Query processing in spatial network databases
two disk-based frameworks for different network queries: Incremental Euclidean Restriction (IER) repeatedly uses the Euclidean distance to reduce the number of objects for which the network distance is computed; Incremental Network Expansion (INE) is an adaptation of Dijkstra’s SP algorithm

Intéressant, à regarder

### DENG et al., Instance optimal query processing in spatial networks

### GUBICHEV et al., Fast and accurate estimation of shortest paths in large graphs

### POTAMIAS et al., Fast shortest path distance estimation in large networks

### DING et al., Finding time-dependent shortest paths over large graphs

### KANOULAS et al., Finding fastest paths on a road network with speed patterns

### HUANG, A schedule-based pathfinding algorithm for transit networks using pattern first search

### FORSCH et al., Multimodal travel-time maps with formally correct and schematic isochrones
https://onlinelibrary.wiley.com/doi/full/10.1111/tgis.12821

Utilisation de octilinear polygons. They take into account natural barriers.

Pas à l'échelle macro. Il faut analyser le papier.


### GARAU et al., Uncovering hidden inequities in access to urban public spaces: A multimodal and configurational accessibility in island cities
https://www.sciencedirect.com/science/article/pii/S0264275126007377

C'est pour de l'inclusion, ils considèrent les modes de transport, fauteuil roulant, etc.

Pas à propos pour nous.

Exemple d'isochrones utiles, mais pas ce que l'on fait. Mais on pourrait facileemnt faire cela car il suffit de considérer ce que OSM dit sur les accès handicapés.

Il faut définir multimodal : pour eux, comparer différents modes de transports ça suffit. Pour nous, on considère que multimodal c'est mêler différents modes de transport.

Pas intéressant techniquement, mais permet de comprendre l'univers dans lequel on évolue.



### KRISMER et al., Computing isochrones in multimodal spatial networks using tile regions

https://dl.acm.org/doi/epdf/10.1145/3085504.3085538

They tackle multimodal isochrones, to find a trade-off between memory usage and runtime. They tackle the ones for which "the entire network does fit in the initial memory" when we use the basic Dijkstra. Is that our issue? Do we use Dijkstra ? 

"There are essentially two diﬀerent strategies: Algorithms either perform the computation in main memory after loading the entire network, or they load the network incrementally one vertex at a time during the computation of the isochrone. The former approach incurs high memory costs, whereas the latter one requires many disk accesses and hence has a high query time."

"Although unimodal isochrones can be computed this way as well, the rest of this paper will focus on isochrones in multimodal spatial networks, which can be classified as continuous or discrete along, respectively, the space and the time dimension"


### PFERTNER et al., An Open-Source Modelling Methodology for Multimodal and Intermodal Accessibility Analysis of Workplace Locations

https://www.mdpi.com/2071-1050/15/3/1947

Multimodal at a regional level only. They use hexagon grid cells as well. Amateur pipeline. 1.5km grid. Similar to ours.

Similaire au notre, à regarder.

### KRISMER et al., Incremental Calculation of Isochrones Regarding Duration

https://bia.unibz.it/esploro/outputs/conferenceProceeding/Incremental-Calculation-of-Isochrones-Regarding-Duration/991006492896201241

??? same as before


### ZHANG et al., A multimodal approach to assessing accessibility of a high-speed railway station
https://www.sciencedirect.com/science/article/abs/pii/S0966692316302447

No access

### SLESZYNSKY et al., The ideal isochrone: Assessing the efficiency of transport systems
https://www.sciencedirect.com/science/article/abs/pii/S2210539521001620

No access yet.

### MA et al., Dynamic isochrones development and analysis for the time-effective performances evaluation of road networks
https://www.sciencedirect.com/science/article/pii/S2226585625000585

Analyse des réseaux routiers en real time. Si je comprends bien c'est isochrones de routes dans le temps à l'échelle de la ville. Cool comme idée, mais pas notre projet.

### BONSU & BONIN, Spatial Equity in Urban Mobility: A PCA-Based Analysis of Multimodal Accessibility in Caen, France
https://www.sciencedirect.com/org/science/article/pii/S1260587525000295

Comparaison à l'échelle locale.

### KIM et al., Efficient Computation of Transit Isochrones Using Optimized RAPTOR for Large-Scale Networks
https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6502088

Ils font une isochrone multimodale je crois ? Max 300min en revanche.

### Scalable Computation of Isochrones with Network Expiration
https://link.springer.com/chapter/10.1007/978-3-642-31235-9_35

Encore sur les algo : MINE, MINEX, tout ça ça sert à quoi, ça nous intéresse ? On fait quoi actuellement nous ?

### ALLEN, Using Network Segments in the Visualization of Urban Isochrones
https://utppublishing.com/doi/abs/10.3138/cart.53.4.2018-0013

No access yet


### KRISMER, Enhancing Isochrones in Multimodal Spatial Networks
https://dbis-isochrone.uibk.ac.at/wp-content/uploads/20171103_krismer_thesis_compressed.pdf

Thèse sur les isochrones; long. J'aime bien page 26 la représentation graphique des nodes. On pourrait faire ça uniquement avec nos gares, en mode anamorphose ou autre.

### CHAPELON, Cartographier l'espace-temps : contraintes et influence des choix méthodologiques
https://www.lecfc.fr/new/articles/235-article-4.pdf

Intéressante réflexion sur les isochrones, peut-être même le cœur de notre approche : on ne veut pas interpoler, on veut mesurer : 

"*La force des « cartes isochrones » réside dans la couverture continue de l’espace géographique, ce qui leur confère une grande lisibilité. L’interpolation réintroduit de la continuité dans un espace de mesure discret. Elles présentent cependant l’inconvénient de produire des valeurs calculées mathématiquement déconnectées, volontairement ou non, de la réalité géographique. Par exemple, l’interpolation permet d’affecter une valeur d’accessibilité à chaque pixel sans se soucier s’il est effectivement desservi par le ou les modes de transport étudiés.*"


### BRONNER, Tribute to Tobler. L'accessibilité aux lieux : isochrones versus anamorphose
https://hal.science/hal-03771488v1#1

Intéressant, on parle de l'anamorphose.