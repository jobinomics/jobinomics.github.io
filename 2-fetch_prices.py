import json, sys, time, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor
india = sys.argv[1].split(",") if len(sys.argv) > 1 and sys.argv[1] else []
us = sys.argv[2].split(",") if len(sys.argv) > 2 and sys.argv[2] else []
def one(job):
    t, sym = job
    u = "https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(sym) + "?range=5d&interval=1d"
    for _ in range(3):
        try:
            r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=20)
            m = json.load(r)["chart"]["result"][0]["meta"]
            p = m.get("regularMarketPrice")
            c = m.get("regularMarketChangePercent")
            if c is None and p and m.get("chartPreviousClose"):
                c = (p / m["chartPreviousClose"] - 1) * 100
            if p:
                return t, {"p": round(p, 2), "c": round(c, 2) if c is not None else None, "t": m.get("regularMarketTime")}
        except Exception:
            time.sleep(1)
    return t, None
jobs = [(t, t + ".NS") for t in india] + [(t, t.replace(".", "-")) for t in us]
with ThreadPoolExecutor(8) as ex:
    res = dict(ex.map(one, jobs))
out = {"updated": int(time.time()), "prices": {k: v for k, v in res.items() if v}, "missing": [k for k, v in res.items() if not v]}
json.dump(out, open("prices.json", "w"), separators=(",", ":"))
print(len(out["prices"]), "ok; missing:", out["missing"])
