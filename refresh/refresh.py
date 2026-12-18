#!/usr/bin/env python3
"""Daily refresh of jobinomics.github.io.

fetch  - pull Screener + Yahoo facts for every holding into refresh/fundamentals.json
build  - rebuild the lens row of any holding that has reported or filed something new
check  - report what build would do, without writing
"""
import datetime, json, os, re, sys, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FUND = os.path.join(HERE, "fundamentals.json")
ROSTER = os.path.join(HERE, "roster.json")
INDEX = os.path.join(ROOT, "index.html")
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
# Yahoo 429s a browser-like UA from datacenter IPs; the plain string is what the
# price bot uses and what Yahoo still serves.
UA = "Mozilla/5.0"

sys.path.insert(0, HERE)
import screener_parse as SP  # noqa: E402
import build as B  # noqa: E402


def now_ist():
    return datetime.datetime.now(IST)


def asof_str(dt):
    return "%d %s %d" % (dt.day, B.MONTHS[dt.month - 1], dt.year)


# ---------- index.html ----------
def load_index():
    s = open(INDEX, encoding="utf-8").read()
    i = s.find("rows:[")
    j = s.find("[", i)
    depth, k = 0, j
    while k < len(s):
        c = s[k]
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                break
        k += 1
    return s, j, k + 1, json.loads(s[j:k + 1])


def save_index(s, j, end, rows, asof, quarter_note):
    body = json.dumps(rows, separators=(",", ":"), ensure_ascii=True)
    s = s[:j] + body + s[end:]
    s = re.sub(r'asof:"[^"]*",rows:', 'asof:"%s",rows:' % asof, s, count=1)
    s = re.sub(r"Holdings fundamentals re-checked against Screener [0-9]{1,2} [A-Z][a-z]{2} [0-9]{4}"
               r" \([^)]*\)", "Holdings fundamentals re-checked against Screener %s (%s)" % (asof, quarter_note), s, count=1)
    open(INDEX, "w", encoding="utf-8").write(s)


# ---------- market data ----------
def yahoo(sym, rng="1y"):
    u = ("https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(sym) +
         "?range=%s&interval=1d" % rng)
    for _ in range(3):
        try:
            time.sleep(0.4)
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=25) as r:
                d = json.load(r)["chart"]["result"][0]
            return d
        except Exception:
            time.sleep(2)
    return None


def market(ticker, is_etf=False):
    d = yahoo(ticker + ".NS")
    out = {}
    if not d:
        return out
    q = d["indicators"]["quote"][0]
    closes = [(c, v) for c, v in zip(q.get("close") or [], q.get("volume") or []) if c]
    if not closes:
        return out
    px = d["meta"].get("regularMarketPrice") or closes[-1][0]
    out["price"] = round(px, 2)
    prev = d["meta"].get("chartPreviousClose")
    if prev:
        out["chg"] = round((px / prev - 1) * 100, 2)
    last50 = [c for c, _ in closes[-50:]]
    if len(last50) >= 30:
        out["ma50"] = round(sum(last50) / len(last50), 1)
    if len(closes) >= 126:
        out["ret6m"] = round((closes[-1][0] / closes[-126][0] - 1) * 100, 1)
    last63 = [(c, v) for c, v in closes[-63:] if v]
    if last63:
        out["liq"] = round(sum(c * v for c, v in last63) / len(last63) / 1e7, 1)
    return out


def nifty6m():
    d = yahoo("^CRSLDX")
    if not d:
        return None
    q = d["indicators"]["quote"][0]
    closes = [c for c in (q.get("close") or []) if c]
    if len(closes) < 126:
        return None
    return round((closes[-1] / closes[-126] - 1) * 100, 1)


# ---------- commands ----------
def src_url(t):
    return "https://www.screener.in/company/%s/consolidated/" % t


def roster_names():
    if not os.path.exists(ROSTER):
        return {}
    r = json.load(open(ROSTER))
    return {k: v for k, v in (r.get("names") or {}).items() if v != 0}


def cmd_fetch():
    _, _, _, rows = load_index()
    holds = [r for r in rows if r.get("u") == "hold"]
    onpage = {r["t"] for r in holds}
    for t in roster_names():
        if t not in onpage:
            holds.append({"t": t, "src": src_url(t), "u": "hold", "etf": False, "new": True})
    prev = {}
    if os.path.exists(FUND):
        prev = {f["t"]: f for f in json.load(open(FUND))}
    nif = nifty6m()
    out, fails = [], []
    for i, r in enumerate(holds):
        t = r["t"]
        rec = prev.get(t, {})
        if not r.get("etf"):
            try:
                html = SP.fetch(r["src"], tries=2, backoff=20)
                rec = SP.facts(SP.parse(html), t)
            except Exception as e:
                fails.append(t)
                print("fetch failed %s: %s" % (t, str(e)[:80]), flush=True)
            time.sleep(4)
        mkt = market(t, bool(r.get("etf")))
        rec = dict(rec)
        rec["mkt"] = mkt
        rec["nifty6m"] = nif
        rec["fetched"] = asof_str(now_ist())
        out.append(rec)
    json.dump(out, open(FUND, "w"), indent=1)
    print("facts for %d holdings (%d fetch failures)" % (len(out), len(fails)))
    if fails and len(fails) * 2 >= len(holds):
        print("MORE THAN HALF THE FETCHES FAILED - Screener may be blocking this runner")
        return 1
    return 0


def cmd_build(write=True, allow_removals=False, force=()):
    s, j, end, rows = load_index()
    facts = {f["t"]: f for f in json.load(open(FUND)) if f.get("t")}
    today = asof_str(now_ist())
    changed, drift, missing = [], [], []
    for idx, r in enumerate(rows):
        if r.get("u") != "hold":
            continue
        f = facts.get(r["t"])
        if not f:
            missing.append(r["t"])
            continue
        if not (f.get("mcap") and f.get("price") and f.get("q")):
            print("skip %-12s incomplete Screener facts (kept previous row)" % r["t"])
            continue
        new_q = f.get("q")
        old_q = r.get("q")
        prom_old = None
        m = re.search(r"Promoter holding: ([\d.]+)% \u2192 ([\d.]+)%", r["lenses"]["acc"]["w"])
        if m:
            prom_old = float(m.group(2))
        prom_new = (f.get("promoter") or [None, None])[-1]
        why = []
        if r["t"] in force:
            why.append("forced rebuild")
        if new_q and new_q != old_q:
            why.append("quarter %s -> %s" % (old_q, new_q))
        # A promoter move is published only after the exchange shareholding filing
        # confirms it (main decides how it reaches him). Flag it, never auto-publish.
        if prom_old is not None and prom_new is not None and abs(prom_new - prom_old) >= 0.5:
            print("PROMOTER MOVED %-12s %.1f%% -> %.1f%% (needs the exchange filing before publish)"
                  % (r["t"], prom_old, prom_new))
        if not why:
            continue
        mkt = dict(f.get("mkt") or {})
        mkt["nifty6m"] = f.get("nifty6m")
        if not mkt.get("price"):
            mkt["price"] = r.get("price")
        row = B.build_row(f, r, mkt, today)
        rows[idx] = row
        changed.append((r["t"], "; ".join(why)))
    want = set(roster_names())
    have = {r["t"] for r in rows if r.get("u") == "hold"}

    # add a holding the roster has and the page does not
    added = []
    for t in sorted(want - have):
        f = facts.get(t)
        mk = (f or {}).get("mkt") or {}
        if not (f and f.get("mcap") and f.get("price") and f.get("q")):
            print("cannot add %-12s: no complete Screener facts" % t)
            continue
        if not (mk.get("price") and mk.get("ma50") and mk.get("ret6m") and f.get("nifty6m")):
            print("cannot add %-12s: no Yahoo history this run, so momentum and the "
                  "liquidity gate cannot be decided" % t)
            continue
        mkt = dict(f.get("mkt") or {})
        mkt["nifty6m"] = f.get("nifty6m")
        seed = {"t": t, "name": f.get("name") or t, "sector": "", "u": "hold",
                "etf": False, "sess": 247, "src": src_url(t)}
        row = B.build_row(f, seed, mkt, today)
        idxs = [i for i, r in enumerate(rows) if r.get("u") == "hold" and not r.get("etf")]
        last = max(idxs) if idxs else max(i for i, r in enumerate(rows) if r.get("u") == "hold")
        rows.insert(last + 1, row)
        added.append(t)
        print("add    %-12s %s  score %s" % (t, row["q"], row["score"]))

    # drop a holding the roster no longer carries
    dropped = []
    for t in sorted(have - want):
        if not allow_removals:
            print("roster drops %-12s (not removed: pass --allow-removals)" % t)
            continue
        for i, r in enumerate(rows):
            if r.get("t") == t and r.get("u") == "hold":
                del rows[i]
                dropped.append(t)
                print("drop   %-12s" % t)
                break
    have = {r["t"] for r in rows if r.get("u") == "hold"}
    drift = sorted(want - have) + ["-" + x for x in sorted(have - want)]
    for t, why in changed:
        print("rebuild %-12s %s" % (t, why))
    if drift:
        print("ROSTER DRIFT: " + ", ".join(drift))
    if missing:
        print("no facts for: " + ", ".join(missing))
    if write and (changed or added or dropped):
        qs = sorted({f["q"] for f in facts.values() if f.get("q")})
        note = ("%s quarter is still the latest reported" % qs[-1]) if len(qs) == 1 else \
            ("latest reported quarters vary by name, up to %s" % qs[-1])
        save_index(s, j, end, rows, today, note)
        print("index.html updated, asof %s" % today)
    if not (changed or added or dropped):
        print("nothing new reported; page left as is")
    return 2 if drift else 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "fetch":
        sys.exit(cmd_fetch())
    if cmd == "build":
        force = []
        for a in sys.argv:
            if a.startswith("--rebuild="):
                force = [x.strip().upper() for x in a.split("=", 1)[1].split(",") if x.strip()]
        sys.exit(cmd_build(True, "--allow-removals" in sys.argv, force))
    sys.exit(cmd_build(False))
