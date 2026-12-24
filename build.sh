#!/bin/bash
# The two files of a region: ./build.sh WA. Needs osmium-tool, python with requirements.txt, and planetiler in tools/
set -euo pipefail
id=$1; path=$(python3 -c 'import json,sys; print(json.load(open("regions.json"))[sys.argv[1]])' "$id"); from=https://download.geofabrik.de/north-america/$path
mkdir -p data out
who="roadaheadwx-maps (github.com/roadaheadwx/maps)"
get() { curl -fsSL --retry 9 --retry-delay 60 --retry-all-errors --connect-timeout 30 -A "$who" -o "$1" "$2"; }
get data/region.osm.pbf "$from-latest.osm.pbf"; get data/region.poly "$from.poly"
# Now and then a region has no checksum there (404): then the whole file is read once, which finds one that is damaged or cut off
if [ "$(curl -sL --retry 9 --retry-delay 60 --retry-connrefused --connect-timeout 30 -A "$who" -o data/region.md5 -w '%{http_code}' "$from-latest.osm.pbf.md5")" = 404 ]; then echo "no checksum for $id"; osmium fileinfo -e --no-progress data/region.osm.pbf | grep -E "Number of (nodes|ways)"
else echo "$(cut -d' ' -f1 data/region.md5)  data/region.osm.pbf" | md5sum -c -; fi
made=$(osmium fileinfo -g header.option.osmosis_replication_timestamp data/region.osm.pbf | cut -c1-10)

osmium tags-filter --overwrite -o data/tagged.osm.pbf data/region.osm.pbf w/highway w/route=ferry r/type=restriction
osmium add-locations-to-ways --overwrite -o data/roads.osm.pbf data/tagged.osm.pbf; rm data/tagged.osm.pbf
python3 roads.py data/roads.osm.pbf "out/$id.roads"; rm data/roads.osm.pbf

# Nunavut has millions of small lakes and hardly a road: without those that have no name, since a file of a release must stay under 2 GB
if [ "$id" = NU ]; then
  water="natural=water,wetland waterway"; cd data
  osmium tags-filter --overwrite -o water.osm.pbf region.osm.pbf wr/natural=water; osmium tags-filter --overwrite -o named.osm.pbf water.osm.pbf wr/name; rm water.osm.pbf
  osmium tags-filter --overwrite -i -o land.osm.pbf region.osm.pbf $water; osmium merge --overwrite -o region.osm.pbf land.osm.pbf named.osm.pbf; rm land.osm.pbf named.osm.pbf; cd ..; ls -l data/region.osm.pbf
fi

# The layers and names as OpenFreeMap has them (OpenMapTiles), without what a driver does not need and what makes the files large
skip=building,housenumber; [ "$id" = ID ] || skip=$skip,poi   # on trial: businesses in Idaho only
tools/planetiler/planetiler --download --osm-path=data/region.osm.pbf --polygon=data/region.poly --output="out/$id.pmtiles" --force --exclude-layers=$skip --languages=en,fr --nodemap-type=sparsearray --storage=mmap 2>&1 | grep -E "ERR|WRN|FINISHED|archive|avg|max|MB|GB" | tail -40
rm data/region.osm.pbf
[ "$(stat -c %s "out/$id.pmtiles")" -lt 2147483648 ] || { echo "::error::The map of $id is too large for a release"; exit 1; }

python3 - "$id" "$made" <<'P'
import hashlib, json, os, sys
id, made = sys.argv[1:]; one = lambda f: {"bytes": os.path.getsize(f), "sha256": hashlib.sha256(open(f, "rb").read()).hexdigest()}
json.dump({"id": id, "made": made, "map": one(f"out/{id}.pmtiles"), "roads": one(f"out/{id}.roads")}, open(f"out/{id}.json", "w"))
print(open(f"out/{id}.json").read())
P
