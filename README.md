# Discrete Multimodal Isochrones

##  Introduction
Most maps tell us a story about physical space. Isochrones shed light on space-time, the one experienced in daily accessibilty and one that relies on pedestrian ways, roads, and public transportation networks.

## Literature review






### Data
For train schedules, most needed for a train/car multimodal isochrone map, we rely on the [transport.data.gouv.fr SNCF timetables](https://transport.data.gouv.fr/datasets/horaires-sncf). As for the geographical data, we use the latest Open Street Map release of France, available thanks to the efforts of the OSM community [here](https://download.geofabrik.de/europe/index.html). 

### Replication
Replication follows a few easy steps in order to obtain all necessary data. Total size of the final folder will be 13 GB, most of this coming from heavy OSM files that can be deleted and regenerated whenever needed. 16 GB of RAM is sufficient to build all the required files.
  
1. Clone this repository.
2. Make sure you have Python 3.14.5 installed.  
3. In your terminal, ``cd`` in the path of your clone and install the requirements with :
```bash
pip install requirements.txt
```
4. Run the building script, that will automatically (1) download the latest OSM release from [geofabrik.de](https://www.geofabrik.de) (5.1 GB), (2) extract all needed routes from the file using Osmium (RAM intensive, will produce a 680 MB file), (3) delete the initial 5 GB OSM file and (4) build ``/data/osrm/car`` (RAM intensive, will produce a 9.9 GB file).
```bash  
python data/build.py
```

### Use
Once the replication process is over, you can start generating individual isochrones. ``scripts/main-individual.py`` is a pipeline that produces high granularity (250 meters) and low budget (60 minutes) isochrones, meant for local vizualisation.  
It is used using:  
```bash  
python scripts/main-individual.py --nom {Name} --coord {xx.xxxxx,yy.yyyyy}
```
Run time is about 3 to 6 minutes, using the default 6 workers. Additional arguments include --pas, which takes granularity values (minimum is 0.25km), --budget {} which is by default set to 60, --workers {} that sets the amount of workers, and --debug to check the process.  
You'll be ablet to find the resulting HTML file in ``maps/output``. 

For a general map of France, we basically pre-calculate map such as the one produced by ``main-individual``, only changing the initial coordinates to cover the entirety of France. This process would be extremely long with a granularity of 250m, we hence set it to 5km. Using :
```bash
python scripts/main-general 5
```
You will be able to pre-compute and generate an isochrone covering the entirety of France at the 5km granularity. This process is long, taking about 10 hours of computations : it is ideal for an overnight computation. To see the result, use :
```bash
python scripts/main-general 5 --serve
```
Which will start a local server at http://127.0.0.1:8000/maps/map.html that you will be able to access locally from your browser in order to discover the map you've just created.
 