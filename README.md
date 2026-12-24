# Maps for Road Ahead

Maps and roads of the states, provinces and territories of the USA and Canada, one of each per region, for navigation without a connection in the [Road Ahead](https://roadaheadwx.github.io) app. The files are in the release [maps](https://github.com/roadaheadwx/maps/releases/tag/maps); `index.json` there lists them.

- `WA.pmtiles`: vector tiles in the [OpenMapTiles](https://openmaptiles.org/) schema to zoom 14, without buildings, house numbers and businesses (Idaho has businesses, as a trial), made with [Planetiler](https://github.com/onthegomap/planetiler).
- `WA.roads`: the net of roads for finding routes. The format is described in `roads.py`.

Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under the [Open Database License](https://opendatacommons.org/licenses/odbl/), from the extracts of [Geofabrik](https://download.geofabrik.de/north-america.html). The files here are under the same license. Roads change and the data has mistakes: signs, closures and officials come first.
