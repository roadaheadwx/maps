"""The routing file of a region: python roads.py in.osm.pbf WA.roads
in.osm.pbf: only roads, ferries and turn restrictions, with the places of the points on the ways (see build.sh).

The file is gzip. Inside: "RAR1", the length of a JSON (4 bytes, little endian), the JSON, then the columns one after another, each its
length in bytes (4) and its content. Numbers are varints (7 bits a byte, low first); "signed" ones zigzag. JSON: made, nodes, edges, columns.
  lon, lat    signed, difference to the node before, 1/1000000 degree. Nodes go along a curve that keeps neighbors together
  mark        a byte for each node: 1 traffic light, 2 stop sign or toll booth, 4 end of a way that leaves the region
  from, to    from: difference to the edge before; to: signed, difference to from
  kind        class (0 motorway, 1 trunk, 2 primary, 3 secondary, 4 tertiary, 5 unclassified, 6 residential, 7 service, 8 track, 9 ferry), +16 a ramp or link, +32 only against its direction, +64 only along it, +128 a roundabout
  more        1 private or for visitors only, 2 toll, 4 unpaved, 8 the speed is a posted limit
  speed       km/h, a byte
  meters      varint
  name, sign  numbers in "texts"; name: "name\\tref"; sign: "exit number\\tdestination"
  bends       how many points between the ends, then for each: signed lon, lat, difference to the point before, 1/100000 degree, starting from the node
  turns       forbidden: edge, node (difference to the restriction before, signed), edge, 0; or the only one allowed: … 1
  texts       UTF-8, one a line
"""
import array, gzip, json, math, re, sys, time
import numpy as np, osmium

CLASS = {"motorway": 0, "trunk": 1, "primary": 2, "secondary": 3, "tertiary": 4, "unclassified": 5, "road": 5, "residential": 6, "living_street": 6, "service": 7, "track": 8}
SPEED = [104, 88, 72, 64, 56, 45, 35, 18, 15, 25]
SIDE = {"driveway", "parking_aisle", "drive-through", "emergency_access"}
NO = {"no", "agricultural", "forestry", "emergency", "psv", "bus", "military", "construction"}
SOME = {"private", "destination", "customers", "delivery", "permit", "residents", "permissive_private"}
ROUGH = {"unpaved", "gravel", "dirt", "ground", "earth", "sand", "mud", "grass", "compacted", "fine_gravel", "pebblestone", "rock"}


def access(t):
    for k in ("motorcar", "motor_vehicle", "vehicle", "access"):
        if k in t:
            v = t[k]
            return 2 if v in NO else 1 if v in SOME else 0
    return 0


def limit(s):
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*(mph)?", s or "")
    if not m: return 0
    v = float(m[1]) * (1.609344 if m[2] else 1)
    return round(v) if 8 <= v <= 140 else 0


def describe(t):
    """(class, flags of kind, flags of more, speed) or None"""
    a = access(t)
    if a == 2 or t.get("area") == "yes": return None
    if t.get("route") == "ferry":
        if not any(t.get(k) in ("yes", "designated") for k in ("motorcar", "motor_vehicle")) and t.get("motor_vehicle", t.get("motorcar", "")) != "": return None
        if not any(k in t for k in ("motorcar", "motor_vehicle")) : return None
        c, link = 9, 0
    else:
        h = t.get("highway", ""); link = h.endswith("_link"); c = CLASS.get(h[:-5] if link else h)
        if c is None or c == 7 and t.get("service") in SIDE: return None
        if c == 8 and (t.get("tracktype") in ("grade4", "grade5") or t.get("4wd_only") == "yes"): return None
    one, around = t.get("oneway"), t.get("junction") in ("roundabout", "circular")
    kind = c | (16 if link else 0) | (32 if one in ("-1", "reverse") else 64 if one in ("yes", "1", "true") or one is None and (around or h == "motorway" if c != 9 else False) else 0) | (128 if around else 0)
    posted, rough = limit(t.get("maxspeed")), t.get("surface") in ROUGH or c == 8
    speed = posted or (SPEED[c] if not link else [64, 56, 48, 40, 40, 35, 30, 18, 15, 25][c])
    if rough and not posted: speed = min(speed, 40)
    return kind, (1 if a else 0) | (2 if t.get("toll") == "yes" else 0) | (4 if rough else 0) | (8 if posted else 0), speed


class Ways(osmium.SimpleHandler):
    def __init__(self):
        super().__init__(); self.refs = array.array("q"); self.x = array.array("i"); self.y = array.array("i"); self.at = array.array("q", [0]); self.what = []; self.ids = array.array("q"); self.texts = {"": 0}
        self.lights = set(); self.stops = set(); self.exits = {}; self.turns = []; self.skipped = {}

    def text(self, s): return self.texts.setdefault(re.sub(r"[\r\n]", " ", s), len(self.texts))

    def node(self, n):
        t = n.tags; h = t.get("highway")
        if h == "traffic_signals": self.lights.add(n.id)
        elif h == "stop" and t.get("stop") == "all" or t.get("barrier") == "toll_booth": self.stops.add(n.id)
        elif h == "motorway_junction" and t.get("ref"): self.exits[n.id] = t.get("ref")

    def way(self, w):
        t = {k.k: k.v for k in w.tags}; d = describe(t)
        if d is None: return
        pts = [(n.ref, round(n.lon * 1e6), round(n.lat * 1e6)) for n in w.nodes if n.location.valid()]
        if len(pts) < 2: return
        kind, more, speed = d
        if kind & 15 == 9 and (m := re.fullmatch(r"(?:(\d+):)?(\d+)(?::\d\d)?", t.get("duration", ""))):
            long = sum(math.hypot((b[1] - a[1]) * math.cos(math.radians(a[2] / 1e6)), b[2] - a[2]) * .1112 for a, b in zip(pts, pts[1:])); took = int(m[1] or 0) * 60 + int(m[2])
            if took: speed = max(3, min(60, round(long / took * .06)))
        name = self.text(f'{t.get("name", "")}\t{t.get("ref", "")}') if t.get("name") or t.get("ref") else 0
        back = kind & 32; to = t.get("destination:ref", ""), t.get("destination", ""); sign = "; ".join(q for q in to if q) if kind & 96 else ""
        for r, x, y in pts: self.refs.append(r); self.x.append(x); self.y.append(y)
        self.at.append(len(self.refs)); self.ids.append(w.id); self.what.append((kind, more, speed, name, sign))

    def relation(self, r):
        t = r.tags; kind = t.get("restriction") or t.get("restriction:motorcar") or t.get("restriction:motor_vehicle")
        if not kind or "motorcar" in t.get("except", ""): return
        if t.get("day_on") or t.get("hour_on"): return
        f = [m.ref for m in r.members if m.role == "from" and m.type == "w"]; to = [m.ref for m in r.members if m.role == "to" and m.type == "w"]; via = [m.ref for m in r.members if m.role == "via" and m.type == "n"]
        if len(via) != 1 or not f or not to: self.skipped["over a way"] = self.skipped.get("over a way", 0) + 1; return
        self.turns += [(a, via[0], b, int(kind.startswith("only"))) for a in f for b in to]


def varints(a):
    """Numbers of 0 or more as varints"""
    a = np.asarray(a, dtype=np.uint64)
    if not len(a): return b""
    n = np.ones(len(a), dtype=np.int64)
    for k in range(1, 6): n += a >= np.uint64(1 << 7 * k)
    end = np.cumsum(n); out = np.zeros(end[-1], dtype=np.uint8); start = end - n
    for k in range(6):
        on = n > k; out[start[on] + k] = ((a[on] >> np.uint64(7 * k)) & np.uint64(127)).astype(np.uint8) | np.where(n[on] > k + 1, 128, 0).astype(np.uint8)
    return out.tobytes()


zig = lambda a: (lambda v: np.where(v < 0, -2 * v - 1, 2 * v))(np.asarray(a, dtype=np.int64))
step = lambda a: np.diff(np.asarray(a, dtype=np.int64), prepend=0)


def curve(x, y):
    """The order of places along a Z curve"""
    def spread(v):
        v = v.astype(np.uint64)
        for s, m in ((16, 0x0000FFFF0000FFFF), (8, 0x00FF00FF00FF00FF), (4, 0x0F0F0F0F0F0F0F0F), (2, 0x3333333333333333), (1, 0x5555555555555555)): v = (v | v << np.uint64(s)) & np.uint64(m)
        return v
    return np.argsort(spread(x + 180_000_000) | spread(y + 90_000_000) << np.uint64(1), kind="stable")


def simple(px, py, tol=2.0):
    """The points between the ends that a line needs to stay within so many meters (Douglas-Peucker)"""
    n = len(px)
    if n < 3: return []
    k = math.cos(math.radians(py[0] / 1e6)) * .1112; X = [v * k for v in px]; Y = [v * .1112 for v in py]; keep = []; todo = [(0, n - 1)]
    while todo:
        a, b = todo.pop(); dx, dy = X[b] - X[a], Y[b] - Y[a]; long = math.hypot(dx, dy); far, at = tol, 0
        for i in range(a + 1, b):
            u, v = X[i] - X[a], Y[i] - Y[a]
            if long: f = min(1, max(0, (u * dx + v * dy) / long / long)); d = math.hypot(u - f * dx, v - f * dy)
            else: d = math.hypot(u, v)
            if d > far: far, at = d, i
        if at: keep.append(at); todo += [(a, at), (at, b)]
    return sorted(keep)


def build(source, made=None):
    h = Ways(); h.apply_file(source); refs = np.frombuffer(h.refs, dtype=np.int64); at = np.frombuffer(h.at, dtype=np.int64); x = np.frombuffer(h.x, dtype=np.int32); y = np.frombuffer(h.y, dtype=np.int32)
    ids, first, back, count = np.unique(refs, return_index=True, return_inverse=True, return_counts=True); joint = count > 1; joint[back[at[:-1]]] = True; joint[back[at[1:] - 1]] = True
    for s in (h.lights, h.stops):   # lights are often a little before the crossing: they stay points of their own
        i = np.searchsorted(ids, sorted(s)) if s else []; [joint.__setitem__(k, True) for k, r in zip(i, sorted(s)) if k < len(ids) and ids[k] == r]
    keep = np.flatnonzero(joint); keep = keep[curve(x[first[keep]].astype(np.int64), y[first[keep]].astype(np.int64))]; number = np.full(len(ids), -1, dtype=np.int64); number[keep] = np.arange(len(keep))
    mark = np.zeros(len(keep), dtype=np.uint8)
    for s, bit in ((h.lights, 1), (h.stops, 2)):
        for r in s:
            k = np.searchsorted(ids, r)
            if k < len(ids) and ids[k] == r and number[k] >= 0: mark[number[k]] |= bit
    exits = {}
    for r, v in h.exits.items():
        k = np.searchsorted(ids, r)
        if k < len(ids) and ids[k] == r and number[k] >= 0: exits[int(number[k])] = v
    E = []; X, Y, B, J = x.tolist(), y.tolist(), number[back].tolist(), None; at = at.tolist()
    for w, (kind, more, speed, name, sign) in enumerate(h.what):
        a = at[w]
        for i in range(at[w] + 1, at[w + 1]):
            if B[i] < 0: continue
            px, py = X[a:i + 1], Y[a:i + 1]; long = 0.0
            for j in range(1, len(px)): long += math.hypot((px[j] - px[j - 1]) * math.cos(math.radians(py[j] / 1e6)), py[j] - py[j - 1]) * .1112
            f, t = B[a], B[i]
            if f != t or i - a > 2:
                ex = exits.get(f if not kind & 32 else t, "") if kind & 16 else ""; s = h.text(f"{ex}\t{sign}") if ex or sign else 0
                E.append((f, t, kind, more, speed, max(1, round(long)), name, s, [(px[j], py[j]) for j in simple(px, py)], w))
            a = i
    E.sort(key=lambda e: (e[0], e[1])); of = {}
    for n, e in enumerate(E): of.setdefault((e[9], e[0]), []).append(n); of.setdefault((e[9], e[1]), []).append(n)
    way = {r: n for n, r in enumerate(h.ids)}; turns = set()
    for f, via, to, only in h.turns:
        k = np.searchsorted(ids, via); n = int(number[k]) if k < len(ids) and ids[k] == via else -1
        a, b = of.get((way.get(f, -1), n), []), of.get((way.get(to, -1), n), [])
        if n < 0 or not a or not b: h.skipped["not on these roads"] = h.skipped.get("not on these roads", 0) + 1; continue
        if only and len(b) > 1: continue   # which of the two is meant is not said
        turns |= {(p, n, q, only) for p in a for q in b if (p != q) or f == to}
    turns = sorted(turns); nx, ny = x[first[keep]].astype(np.int64), y[first[keep]].astype(np.int64); F = np.array([e[0] for e in E]); T = np.array([e[1] for e in E]); bends = []
    for e in E:
        cx, cy = round(nx[e[0]] / 10), round(ny[e[0]] / 10); bends.append(len(e[8]))
        for px, py in e[8]:
            u, v = round(px / 10), round(py / 10); d, g = int(u - cx), int(v - cy); bends += [-2 * d - 1 if d < 0 else 2 * d, -2 * g - 1 if g < 0 else 2 * g]; cx, cy = u, v
    q = np.array(turns, dtype=np.int64).reshape(-1, 4); flat = np.stack([zig(step(q[:, 0])), zig(step(q[:, 1])), zig(q[:, 2] - q[:, 0]), q[:, 3]], 1).ravel() if len(q) else []
    byte = lambda i: bytes(e[i] for e in E)
    cols = {"lon": varints(zig(step(nx))), "lat": varints(zig(step(ny))), "mark": mark.tobytes(), "from": varints(step(F)), "to": varints(zig(T - F)), "kind": byte(2), "more": byte(3), "speed": byte(4), "meters": varints([e[5] for e in E]), "name": varints([e[6] for e in E]), "sign": varints([e[7] for e in E]), "bends": varints(bends), "turns": varints(flat), "texts": "\n".join(h.texts).encode()}
    head = json.dumps({"made": made or time.strftime("%Y-%m-%d", time.gmtime()), "nodes": len(keep), "edges": len(E), "turns": len(turns), "columns": list(cols)}, separators=(",", ":")).encode()
    print(f"{len(keep)} nodes, {len(E)} edges, {len(turns)} turns, {len(h.texts)} texts, left out: {h.skipped}", {k: round(len(v) / 1e6, 1) for k, v in cols.items()})
    return b"RAR1" + len(head).to_bytes(4, "little") + head + b"".join(len(v).to_bytes(4, "little") + v for v in cols.values())


if __name__ == "__main__":
    with open(sys.argv[2], "wb") as f: f.write(gzip.compress(build(sys.argv[1]), 9, mtime=0))
