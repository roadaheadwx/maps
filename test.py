"""python test.py: a small net of roads through roads.py and back"""
import json, os, tempfile
import roads

XML = '''<osm version="0.6"><node id="1" lat="47" lon="-120"/><node id="2" lat="47" lon="-119.99"><tag k="highway" v="traffic_signals"/></node><node id="3" lat="47" lon="-119.98"/><node id="4" lat="47.01" lon="-119.99"/><node id="5" lat="46.99" lon="-119.99"/><node id="6" lat="47.001" lon="-119.985"/>
<way id="10"><nd ref="1"/><nd ref="2"/><nd ref="6"/><nd ref="3"/><tag k="highway" v="primary"/><tag k="name" v="Main Street"/><tag k="ref" v="US 2"/><tag k="maxspeed" v="60 mph"/></way>
<way id="11"><nd ref="4"/><nd ref="2"/><nd ref="5"/><tag k="highway" v="residential"/><tag k="oneway" v="yes"/></way>
<way id="12"><nd ref="1"/><nd ref="4"/><tag k="highway" v="service"/><tag k="service" v="driveway"/></way>
<way id="13"><nd ref="1"/><nd ref="5"/><tag k="highway" v="tertiary"/><tag k="motor_vehicle" v="no"/></way>
<way id="14"><nd ref="3"/><nd ref="5"/><tag k="route" v="ferry"/><tag k="motor_vehicle" v="yes"/><tag k="duration" v="00:20"/></way>
<relation id="20"><member type="way" ref="10" role="from"/><member type="node" ref="2" role="via"/><member type="way" ref="11" role="to"/><tag k="type" v="restriction"/><tag k="restriction" v="no_right_turn"/></relation></osm>'''


def read(b):
    assert b[:4] == b"RAR1"; n = int.from_bytes(b[4:8], "little"); head = json.loads(b[8:8 + n]); i = 8 + n; cols = {}
    for c in head["columns"]: m = int.from_bytes(b[i:i + 4], "little"); cols[c] = b[i + 4:i + 4 + m]; i += 4 + m
    assert i == len(b); return head, cols


def numbers(b):
    out, v, s = [], 0, 0
    for c in b:
        v |= (c & 127) << s; s += 7
        if c < 128: out.append(v); v = s = 0
    return out


zag = lambda v: -(v + 1) // 2 if v % 2 else v // 2
assert numbers(roads.varints([0, 127, 128, 300, 2 ** 35 - 1])) == [0, 127, 128, 300, 2 ** 35 - 1]
with tempfile.TemporaryDirectory() as d:
    f = os.path.join(d, "a.osm"); open(f, "w").write(XML); g = os.path.join(d, "b.osm.pbf"); assert not os.system(f"osmium sort -o {g}1.osm.pbf {f} && osmium add-locations-to-ways -o {g} {g}1.osm.pbf")
    head, c = read(roads.build(g, "2026-01-01"))
lon = lat = 0; at = []
for a, b in zip(numbers(c["lon"]), numbers(c["lat"])): lon += zag(a); lat += zag(b); at.append((lon, lat))
assert head["nodes"] == 5 and head["edges"] == 5, head
edges = []; f = 0
for a, b in zip(numbers(c["from"]), numbers(c["to"])): f += a; edges.append((at[f], at[f + zag(b)]))
texts = c["texts"].decode().split("\n"); main = [i for i, n in enumerate(numbers(c["name"])) if texts[n] == "Main Street\tUS 2"]
assert len(main) == 2 and {c["speed"][i] for i in main} == {97} and all(c["more"][i] == 8 and c["kind"][i] == 2 for i in main)
assert [c["kind"][i] for i in range(5)].count(6 | 64) == 2 and [c["kind"][i] for i in range(5)].count(9) == 1
boat = list(c["kind"]).index(9); assert 3 <= c["speed"][boat] <= 6
assert c["mark"][at.index((-119990000, 47000000))] == 1 and sum(c["mark"]) == 1
assert sum(numbers(c["bends"])[:0]) == 0 and len(numbers(c["turns"])) == head["turns"] * 4 and head["turns"] == 4
print("ok")
