"""The list of what can be downloaded, from the small file of each region: python index.py folder"""
import glob, json, sys
names = json.load(open("names.json", encoding="utf8")); out = {}
for f in sorted(glob.glob(sys.argv[1] + "/??.json")):
    r = json.load(open(f)); out[r.pop("id")] = {"name": names[f[-7:-5]], **r}
json.dump({"v": 1, "regions": out}, open(sys.argv[1] + "/index.json", "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":")); print(len(out), "regions")
