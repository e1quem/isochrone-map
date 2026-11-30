# Revue de littérature — isochrones multimodales, échelles et mesure discrète

*Synthèse de travail au 27 novembre 2026. Ce document complète `literature-review.md` ; il ne remplace pas les notes de lecture.*

## 0. Périmètre et méthode

Le corpus local contient 22 PDF. J’ai extrait le texte des documents, inventorié leurs contributions, échelles, modes et traitements temporels, puis lu de façon ciblée les introductions, méthodes, résultats et conclusions. Pour la thèse de Krismer (164 pages), j’ai parcouru les chapitres pertinents : définitions, algorithmes, extensions, création des données, application et conclusion. Le papier de Hart et al. est un scan sans couche texte ; sa première page a été contrôlée visuellement.

Une recherche externe ciblée a ensuite été ajoutée pour tester la nouveauté du projet. Deux travaux sont particulièrement importants et devraient rejoindre le corpus :

- Zacher, Stille-Hönig et Lienkamp (2026), *National-Scale Multimodal Accessibility Fields from Open Geospatial Data*, [arXiv:2610.32479](https://arxiv.org/abs/2610.32479), preprint.
- UrbaLyon (2024), *Accessibilité multimodale aux équipements de santé*, [fiche méthodologique](https://www.urbalyon.org/fr/CoutsMobilitesEquipementsSante?from=37&PageSpeed=noscript).

Ce n’est pas une revue systématique. « Original » signifie ici « aucune correspondance exacte trouvée dans ce corpus et lors de cette recherche ciblée », pas « aucun travail comparable n’existe ».

### Convention terminologique à adopter

La littérature utilise souvent :

- **multimodal** pour désigner plusieurs modes considérés séparément ;
- **intermodal** pour désigner leur combinaison dans une même chaîne de déplacement.

Le projet actuel appelle « multimodal » une combinaison effective voiture, marche et train. Pour éviter les ambiguïtés avec Pfertner et al., il faudra écrire explicitement :

> Nous appelons multimodal une chaîne de déplacement pouvant combiner voiture, marche et transport ferroviaire, et non la simple juxtaposition de cartes unimodales.

## 1. Réponse courte

### Où se situe le projet ?

Le projet se situe à l’intersection de quatre littératures :

1. calcul exact d’isochrones dans des réseaux spatiaux multimodaux ;
2. routage dépendant des horaires et des conditions de circulation ;
3. production reproductible d’accessibilité à grande échelle ;
4. cartographie critique de la mesure et des choix de représentation.

Sa géométrie algorithmique n’est pas nouvelle : les isochrones multimodales formelles existent depuis Gamper et al. (2011), et leur calcul scalable a été largement traité par le groupe de Bolzano–Innsbruck. Le projet ne doit donc pas être vendu comme un nouvel algorithme général.

En revanche, le projet a un objet original possible : une **surface discrète de temps d’accès et de mode dominant**, produite à l’échelle nationale puis rejouée localement à 250 m, avec des horaires ferroviaires réels. Le résultat n’est pas seulement une frontière géométrique : chaque cellule porte un temps et une combinaison de modes.

### Est-ce unique ?

Non au niveau des composants :

- les isochrones multimodales exactes existent ;
- les isochrones nationales de transport collectif existent ;
- les grilles urbaines fines existent, y compris en France ;
- les champs d’accessibilité nationaux multimodes existent déjà.

Oui, peut-être, au niveau d’une combinaison précise :

- couverture de toute la France ;
- réseau ferroviaire horodaté ;
- routage routier et pédestre sur données ouvertes ;
- mesure cellulaire plutôt qu’interpolation à partir de gares ;
- deux régimes d’échelle : la France à 5 km et la lecture locale à 250 m ;
- attribution de la combinaison de modes la plus rapide ;
- même infrastructure pour l’analyse nationale et l’inspection locale.

La revendication défendable est donc :

> À notre connaissance, les travaux recensés produisent soit des isochrones multimodales exactes sur des réseaux de taille urbaine ou régionale, soit des accessibilités nationales agrégées ou continues. Notre contribution est un cadre reproductible qui articule une couverture nationale et une lecture locale à 250 m, en conservant pour chaque cellule le temps d’accès et la combinaison modale qui les produit.

Cette revendication devra être réévaluée après une recherche systématique dans les bases bibliographiques.

## 2. Cartographie des 22 papiers

Légende de priorité :

- **A** : à intégrer au cœur de la revue et de la discussion.
- **B** : utile pour situer ou justifier un choix.
- **C** : fondement historique ou connexe, sans usage opérationnel direct.

| Papier | Apport principal | Échelle, temps et modes | Ce qu’il peut apporter au projet | Priorité |
|---|---|---|---|---|
| Dijkstra (1959) | Plus court chemin exact depuis une source ; construction progressive par distance croissante. | Graphe statique, unimodal, sans échelle géographique particulière. | Fondement à citer pour expliquer l’expansion réseau et les bibliothèques de routage. Ne décrit pas les isochrones ni les horaires. | C |
| Hart, Nilsson et Raphael (1968) | A* : heuristique admissible pour orienter la recherche et garantir l’optimalité. | Chemin point à point statique. | Fondement du routage accéléré ; à mentionner brièvement, sans en faire une contribution du projet. | C |
| Papadias et al. (2003) | Architectures IER et INE pour requêtes spatiales sur réseau ; importance de la distance réseau plutôt qu’euclidienne. | Réseaux routiers, requêtes locales, unimodal statique. | Justifie la séparation entre filtrage spatial et calcul réseau ; utile pour la discussion méthodologique. | B |
| Deng et al. (2008) | Requêtes instance-optimales par bornes inférieures incrémentales. | Réseau routier statique, requêtes kNN et range. | Montre comment limiter données et calculs accédés ; peu directement réutilisable dans le pipeline actuel. | C |
| Potamias et al. (2009) | Estimation de distances par landmarks ; sélection de repères et compromis espace/précision. | Très grands graphes, souvent sociaux, non routiers. | Possibilité d’accélération approximative si la génération exhaustive devient le goulot. Ce n’est pas le problème actuel principal. | C |
| Gubichev et al. (2010) | Path sketches : estimation de distance et reconstruction de chemins dans de grands graphes. | Graphes généraux, pas de multimodalité ni d’horaire. | Référence pour indexation de chemins ; éloignée de l’objet du papier. | C |
| Ding, Yu et Qin (2008) | Plus court chemin dépendant du temps et recherche de la meilleure heure de départ sur un intervalle. | Réseau routier dynamique, temps continu, source-destination. | Aide à formuler la sensibilité aux heures de départ et à distinguer temps total, attente et durée de déplacement. | B |
| Kanoulas et al. (2006) | Requête `allFP` : un seul calcul pour trouver les chemins optimaux sur un intervalle temporel. | Réseau routier avec motifs de vitesse ; pas de transport collectif. | Modèle méthodologique pour analyser plusieurs départs ou périodes sans multiplier naïvement les calculs. | B |
| Huang (2007) | Pattern First Search pour réseaux de transport à horaires ; recherche avant/arrière. | Réseau de transport collectif, arrêts et séquences de lignes. | Justifie la nécessité de coordonner correspondances, attentes et horaires ; pas à recoder si OSRM/GTFS restent utilisés. | B |
| Gamper et al. (2011) | Définition formelle d’une isochrone comme sous-graphe minimal, éventuellement déconnecté ; classification espace/temps continu ou discret ; algorithme MINE. | Réseaux multimodaux, horaires, résultats dépendant de l’heure d’arrivée. | Définition de référence du papier : sous-graphe, multimodalité, discontinuité, temps d’arrivée. Le projet doit expliquer comment sa grille remplace cette géométrie continue. | A |
| Gamper et al. (2012) | MINEX : expiration des sommets, mémoire indépendante de la taille du réseau et chargement incrémental. | Grands réseaux multimodaux, principalement urbains dans l’évaluation. | Montre que la difficulté algorithmique classique est mémoire et accès disque. À citer comme solution existante, mais ce n’est pas l’architecture du projet. | A |
| Krismer, Specht et Gamper (2014) | Calcul incrémental pour plusieurs budgets depuis la même origine ; réutilisation d’une isochrone de base. | Réseau multimodal statique ; contribution surtout conceptuelle. | Argument pour mutualiser plusieurs budgets. Correction des notes : ce n’est pas le même papier que MINEX. | B |
| Krismer et al. (2017) | MINET/MINETX : chargement des données par tuiles, compromis mémoire/I/O et expiration des sommets. | Réseaux multimodaux de villes de tailles différentes. | Concurrent algorithmique le plus proche : chargement spatial par tuiles, mais sur base spatiale et non par matrices OSRM précalculées. | A |
| Krismer (2017, thèse) | Synthèse complète : algorithmes, données multimodales, profils d’usagers, altitude, isochrones moyennes ou invariantes dans le temps, application IsoMap. | Villes et réseaux multimodaux ; dimensionnement et évaluation. | Source de concepts et de protocole de construction de données ; chapitre 3 pour la typologie, chapitre 5 pour les accélérations, chapitre 7 pour les données, chapitre 9 pour la validation. | A |
| Kim et al. (2026) | RAPTOR normalisé et vectorisé ; routage public un-vers-tous ; isochrones continus multi-niveaux à l’échelle nationale. | Corée du Sud : environ 212 000 arrêts et 20,9 millions d’événements horaires ; fenêtres de départ et budget allant jusqu’à 24 h. | Concurrent national le plus direct pour la partie transport collectif. À comparer sur le temps de calcul, la géométrie, la résolution, l’incertitude et le traitement des piétons. Correction des notes : le papier mentionne un maximum de 24 h, pas 300 min. | A |
| Forsch et al. (2021) | Isochrones multimodales schématiques, octilinéaires, correctement séparées des zones non atteignables ; prise en compte des barrières. | Villes, piétons et transports collectifs, plusieurs budgets et heures. | Critique directement les tampons autour des gares, qui colorient des zones non desservies. Très utile pour la discussion visuelle et la notion de propriété de séparation. | A |
| Pfertner, Büttner et Wulfhorst (2023) | Pipeline ouvert OpenTripPlanner–PostGIS–R ; une isochrone par cellule hexagonale de 1,5 km ; indicateurs absolus et relatifs. | Région de Munich, 17 208 cellules, arrivée vers 9 h, budget de 30 min ; voiture, vélo, transport collectif et combinaisons vélo–train. | Précédent opérationnel le plus proche pour analyser chaque cellule par isochrone et considérer l’intermodalité. Correction des notes : ce n’est pas une contribution « amateur », mais un comparateur méthodologique important. | A |
| Bonsu et Bonin (2025) | Génération d’isochrones par cellule de 200 m, comptage d’équipements, PCA et classification. | Caen, voiture, vélo et transport collectif séparément ; 15 à 90 min. | Précédent français très proche en résolution spatiale. Il ne produit pas le mode dominant par cellule et ne combine pas les modes en chaîne. | A |
| Garau et al. (2026) | Accessibilité à des places publiques combinant Space Syntax, isochrones et densité d’arrêts de bus. | Trois villes de Sardaigne ; marche, vélo et fauteuil roulant ; 5, 10 et 15 min. | Fournit un cadrage d’équité et d’inclusion. « Multimodal » y signifie surtout comparaison de modes ; le transport collectif n’est pas modélisé par horaires. | B |
| Ma et al. (2025) | Isochrones routières dynamiques et indicateurs géométriques d’intensité et d’équilibre. | Deux réseaux urbains en Chine, routage par API, plusieurs heures. | Peut inspirer des indicateurs de forme et de performance, mais le cas est monomodal routier, monocentrique et local. | B |
| Chapelon (2018) | Réflexion critique sur les choix de mesure et de représentation spatio-temporelle ; limites de l’interpolation. | Exemples nationaux et régionaux français, plusieurs modes. | Justification conceptuelle centrale de l’approche discrète : ne pas attribuer une accessibilité à un lieu non desservi ; documenter point de mesure, heure, aire d’étude et densité des points. | A |
| Bronner (2021) | Comparaison entre isochrones, isolignes et anamorphoses par régression bidimensionnelle. | Accessibilité ferroviaire et routière à Paris, échelle nationale. | Extension possible de visualisation ou de discussion, notamment pour rendre visible la déformation de l’espace-temps. Ce n’est pas un article algorithmique. | B |

## 3. Les lacunes et leur état

| Lacune | Déjà remplie par | Reste ouvert pour le projet |
|---|---|---|
| Définition rigoureuse des isochrones multimodales | Gamper et al. (2011, 2012) | Traduire cette définition en champ de cellules et expliquer les approximations. |
| Calcul efficace ou scalable d’isochrones exactes | MINEX, MINET, thèse de Krismer | Comparer honnêtement la méthode matricielle/précalculée au calcul réseau direct. |
| Routage à horaires et correspondances | Huang, Kim, Krismer | Montrer la qualité du chaînage gare–train–destination et les hypothèses de correspondance. |
| Grande échelle nationale | Kim, Zacher et al. (2026) | France entière n’est pas une nouveauté en soi ; la résolution, la finalité et le mode dominant doivent être la contribution. |
| Grille fine et origine par cellule | Pfertner, Bonsu, UrbaLyon | À 200 m et même à une grille H3 plus fine, des travaux existent. Il faut expliquer ce que 250 m permet de conclure. |
| Mesure sans interpolation abusive | Chapelon, Forsch | Formaliser la cellule comme unité de mesure, pas comme surface réellement parcourue. |
| Visualisation correcte | Forsch, Chapelon | Séparer explicitement cellules atteintes, cellules non atteintes, obstacles et limites administratives. |
| Équité et inclusion | Bonsu, Garau | Le projet mesure un potentiel d’accès, pas encore l’accès des populations ni des groupes vulnérables. |
| Attribut du mode dominant par cellule | Kim fournit des couches par mode ; Pfertner des indicateurs relatifs | Une surface indiquant la chaîne la plus rapide et le temps associé est un angle encore peu explicite. |
| Incertitude, validation, sensibilité | Peu traitée dans le corpus appliqué | Comparer plusieurs moteurs, plusieurs résolutions, plusieurs heures et des points de contrôle externes. |
| Articulation national–local | Souvent séparée dans la littérature | C’est un axe potentiellement fort du projet : mêmes données et mêmes règles, deux régimes de lecture. |

## 4. Ce que le projet fait réellement, et ce qu’il ne fait pas

D’après le code et le README :

- la carte nationale utilise une grille de 5 km ;
- la carte locale utilise une grille de 250 m ;
- la durée par défaut est de 60 min pour les cartes locales ;
- les données ferroviaires proviennent de GTFS SNCF ;
- le réseau routier provient d’OSM et le routage voiture d’OSRM ;
- la marche est actuellement estimée sur la grille à 3 km/h, sans respect des barrières ;
- le calcul combine accès à une gare, trajet ferroviaire et accès depuis la gare ;
- chaque cellule reçoit un temps total et une étiquette parmi plusieurs combinaisons de modes ;
- la carte ne calcule pas le nombre d’équipements, d’emplois ou d’habitants accessibles.

Il faut donc éviter trois formulations inexactes :

1. « carte nationale à 250 m » : le national est à 5 km, le local à 250 m ;
2. « isochrone continue » : la mesure principale est un champ discret de cellules ;
3. « accessibilité aux opportunités » : le projet mesure d’abord un potentiel de déplacement, sans destination ni population.

Cette précision n’affaiblit pas le projet. Au contraire, elle permet de revendiquer une contribution claire : un **champ de temps d’accès multimodal discrétisé**, reproductible à deux régimes d’échelle.

## 5. Termes et concepts à récupérer directement

### Pour la définition

Reprendre de Gamper et al. :

- une isochrone peut être déconnectée ;
- un réseau multimodal mélange des modes continus ou discrets en espace et en temps ;
- le transport collectif rend le résultat dépendant de l’heure ;
- une frontière continue n’est pas équivalente à l’ensemble des lieux réellement atteignables.

Ajouter immédiatement la traduction du projet :

> Dans notre implémentation, l’isochrone n’est pas stockée comme un polygone unique mais comme un sous-ensemble de cellules atteintes, chacune annotée par son temps minimal et sa combinaison modale.

### Pour la méthode

Reprendre de Pfertner :

- analyse cellule par cellule ;
- distinction modes séparés / combinaisons intermodales ;
- indicateurs absolus et relatifs ;
- choix explicite de la résolution et du budget.

Reprendre de Kim :

- recherche un-vers-tous plutôt que matrice origine–destination complète ;
- normalisation des données GTFS ;
- importance des transferts piétons ;
- comparaison des temps de calcul et du nombre d’origines.

Reprendre de Krismer :

- compromis entre calcul réseau, chargement spatial et mémoire ;
- isochrones pour plusieurs budgets ;
- discussion des données et de la reproductibilité.

### Pour la discussion

Reprendre de Chapelon :

- un point de mesure représente un lieu précis, pas toute une zone ;
- l’interpolation peut attribuer une accessibilité à des espaces non desservis ;
- la densité des points et la délimitation de l’étude changent la carte.

Reprendre de Forsch :

- une carte schématique doit rester compatible avec la classification atteignable/non atteignable ;
- les tampons et zones coloriées peuvent masquer des barrières ;
- une isochrone peut contenir des trous et plusieurs composantes.

Reprendre de Bonsu et Garau :

- une carte d’accessibilité n’est pas encore une mesure d’équité ;
- il faut croiser accessibilité et population, équipements ou groupes sociaux pour parler d’inégalité.

## 6. Points faibles à traiter avant un papier

1. **Marche sans réseau** : l’estimation à 3 km/h ignore rivières, autoroutes et voies ferrées infranchissables. C’est la principale faiblesse méthodologique actuelle.
2. **Attribution des modes** : le mode dominant doit être défini comme le minimum temporel, avec une règle explicite en cas d’égalité. Une étiquette n’est pas nécessairement l’itinéraire réellement emprunté.
3. **Granularité nationale** : la carte 5 km ne permet pas de conclusions locales. La carte 250 m ne permet pas encore une couverture nationale dans le même temps de calcul.
4. **Temporalité** : une semaine représentative et un budget fixe ne résument pas la variabilité horaire. Il faut au minimum une analyse de sensibilité.
5. **Couverture ferroviaire** : vérifier ce que couvre exactement le GTFS SNCF et comment les cars, correspondances et gares hors réseau principal sont traités.
6. **Trafic routier** : OSRM avec profil routier statique ne capture probablement pas la congestion dynamique ; ne pas présenter les temps voiture comme temps observés.
7. **Validation** : comparer un échantillon de cellules à OpenTripPlanner, r5 ou à un calcul exact sur réseau, puis quantifier les erreurs de snapping et de grille.
8. **Sensibilité** : reproduire une zone locale à 100 m, 250 m et 500 m, et une carte nationale à 5 km et 10 km, pour montrer ce que la résolution révèle ou masque.
9. **Opportunités** : si le papier parle d’équité, croiser les temps avec population et équipements. Sinon, rester sur « potentiel d’accessibilité ».
10. **Novelty claim** : remplacer « nous proposons une méthode nouvelle de calcul d’isochrones multimodales » par une revendication sur l’articulation d’échelles et la mesure cellulaire du mode dominant.

## 7. Trois cadrages possibles pour le papier

### Option A — recommandée : infrastructure de mesure

**Titre de travail :** *Discrete multimodal accessibility fields at national and local scales: a reproducible train–car–walk application to France.*

Questions :

1. Comment produire une surface reproductible de temps d’accès et de combinaison modale sur toute la France ?
2. Que révèle le passage d’une maille nationale de 5 km à une maille locale de 250 m ?
3. Quels territoires dépendent du train, de la voiture ou d’une combinaison des deux ?
4. Quelles conclusions restent stables sous variation de résolution, d’horaire et de budget ?

Contribution :

- définition opérationnelle d’un champ d’isochrones multimodal discrétisé ;
- pipeline ouvert OSM–OSRM–GTFS ;
- couverture nationale et zoom local ;
- temps et mode dominant par cellule ;
- analyse de sensibilité et limites explicites.

### Option B — papier empirique d’équité territoriale

**Titre de travail :** *Measuring car-independent accessibility in France with discrete multimodal isochrones.*

Il faut ajouter population, équipements ou emplois. L’analyse compare alors :

- zones accessibles en voiture seulement ;
- zones accessibles sans voiture ;
- zones où le train améliore fortement l’accès ;
- populations concernées et éventuelles inégalités.

### Option C — papier cartographique et critique

**Titre de travail :** *From interpolated isochrones to measured accessibility cells: what cartographic choices reveal about multimodal France.*

Le papier compare isochrones interpolées, polygones schématiques et champs de cellules mesurées. Il s’appuie fortement sur Chapelon, Forsch et Bronner. Cette option est intéressante si le résultat visuel est le cœur de la contribution, mais elle nécessite une vraie évaluation cartographique.

## 8. Résumé académique provisoire

> Les études d’accessibilité multimodale font face à un compromis entre exactitude du calcul, couverture géographique et lisibilité cartographique. Les isochrones issues de réseaux multimodaux peuvent être discontinues et dépendantes des horaires, tandis que les cartes interpolées attribuent parfois une accessibilité à des espaces qui ne sont pas effectivement desservis. Nous présentons un cadre reproductible qui transforme des données ouvertes OSM, OSRM et GTFS en un champ discret de temps d’accès pour la France. Chaque cellule est associée au temps minimal de parcours et à la combinaison voiture–marche–train qui le produit. Le même pipeline permet une lecture nationale à 5 km et une lecture locale à 250 m. Nous comparons les surfaces obtenues entre modes et échelles, analysons les territoires où le train modifie la classe d’accessibilité et discutons les choix de résolution, d’attribution modale et d’interpolation. Notre contribution n’est pas un nouvel algorithme général de plus court chemin, mais une infrastructure de mesure et d’analyse d’accessibilité qui rend explicites des choix souvent enfouis dans les cartes d’isochrones.

Le dernier paragraphe est une proposition de positionnement, pas une preuve d’originalité. Il devra être ajusté après une recherche bibliographique systématique.

## 9. Ordre de lecture recommandé pour la suite

1. Gamper et al. (2011, 2012) : définitions et algorithmes de référence.
2. Krismer et al. (2017) et la thèse : état de l’art technique complet.
3. Kim et al. (2026) : concurrent national récent.
4. Pfertner et al. (2023) : précédent direct de grille régionale intermodale.
5. Bonsu et Bonin (2025) : précédent français à 200 m.
6. Chapelon (2018) et Forsch et al. (2021) : validation conceptuelle de la mesure discrète et des limites de visualisation.
7. Zacher et al. (2026) : test indispensable de la revendication de nouveauté nationale.
8. Les autres papiers : compléments historiques, temporels ou applicatifs.

## 10. Conclusion

Le projet n’est pas isolé dans un vide scientifique. Les briques existent, et certaines combinaisons sont déjà très proches. Son intérêt vient de la rencontre entre :

- une infrastructure de calcul reproductible ;
- un résultat national ;
- une inspection locale à 250 m ;
- une mesure explicite du mode dominant ;
- une application française fondée sur des horaires réels ;
- une discussion cartographique sur ce que les surfaces d’accessibilité montrent et cachent.

La priorité n’est donc pas de chercher une originalité algorithmique absolue, mais de démontrer ce que cette combinaison permet de voir qu’un polygone continu, une carte unimodale ou une grille nationale grossière ne montre pas.
