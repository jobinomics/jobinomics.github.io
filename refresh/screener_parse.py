"""Parse a Screener.in company page into the facts the lens page needs."""
import re
from bs4 import BeautifulSoup

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")


def fetch(url, tries=3, backoff=15):
    import time, urllib.request
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA,
                                                       "Accept-Language": "en-IN,en"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            last = e
            time.sleep(backoff * (i + 1))
    raise last


def _num(s):
    s = (s.replace("\u20b9", "").replace(",", "").replace("%", "")
          .replace("\u00a0", " ").replace("Cr.", "").strip())
    if s in ("", "-", "--"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _table(soup, sec_id):
    sec = soup.find(id=sec_id)
    if not sec:
        return None
    tbl = sec.find("table")
    if not tbl:
        return None
    heads = []
    thead = tbl.find("thead")
    if thead:
        for th in thead.find_all("th"):
            heads.append({"label": th.get_text(" ", strip=True),
                          "key": th.get("data-date-key")})
    rows = {}
    for tr in tbl.find("tbody").find_all("tr"):
        cells = tr.find_all("td")
        if not cells:
            continue
        name = cells[0].get_text(" ", strip=True).replace("\u00a0", " ")
        name = re.sub(r"\s*\+$", "", name).strip()
        rows[name] = [_num(c.get_text(" ", strip=True)) for c in cells[1:]]
    return {"heads": heads, "rows": rows}


def _top(soup):
    out = {}
    ul = soup.find(id="top-ratios")
    if not ul:
        return out
    for li in ul.find_all("li"):
        nm = li.find("span", class_="name")
        val = li.find("span", class_="nowrap value") or li.find("span", class_="value")
        if nm and val:
            out[nm.get_text(" ", strip=True)] = val.get_text(" ", strip=True)
    return out


def _drop_ttm(heads, vals):
    """Screener adds a TTM column to annual tables; keep annual columns only."""
    if heads and "TTM" in str(heads[-1]):
        return heads[:-1], vals[:-1]
    return heads, vals


def _clean(s):
    s = re.sub(r"\(S\)", "", str(s))
    return re.sub(r"\s+", " ", s).strip()


def parse(html):
    soup = BeautifulSoup(html, "html.parser")
    d = {}
    if soup.title:
        d["title"] = soup.title.get_text(" ", strip=True)
    q = _table(soup, "quarters")
    if not q:
        raise ValueError("no quarterly table")
    d["q_labels"] = [_clean(h["label"]) for h in q["heads"][1:]]
    d["q"] = q["rows"]
    pl = _table(soup, "profit-loss")
    if pl:
        h, _ = _drop_ttm(pl["heads"][1:], [])
        n = len(h)
        d["pl"] = {k: v[:n] for k, v in pl["rows"].items()}
    cf = _table(soup, "cash-flow")
    if cf:
        d["cf"] = cf["rows"]
    ra = _table(soup, "ratios")
    if ra:
        d["ratios"] = ra["rows"]
    sh = _table(soup, "shareholding")
    if sh:
        d["sh"] = sh["rows"]
    d["top"] = _top(soup)
    return d


def _series(vals, n):
    v = [x for x in (vals or []) if x is not None]
    return v[-n:] if len(v) >= n else v


def facts(d, ticker):
    """Compact, rebuild-ready facts for one company."""
    q, labs = d["q"], d["q_labels"]
    n = len(labs)
    def qv(row, i):
        v = q.get(row) or []
        j = n - 1 - i
        return v[j] if 0 <= j < len(v) else None
    labs = [_clean(x) for x in labs]
    f = {"t": ticker, "q": labs[-1], "labels": labs[-6:], "nq": n}
    ti = d.get("title") or ""
    m = re.match(r"(.+?) share price", ti)
    f["name"] = m.group(1).strip() if m else ticker
    for row, key in (("Sales", "sales"), ("Operating Profit", "op"),
                     ("OPM %", "opm"), ("Net Profit", "np"),
                     ("Other Income", "oi"), ("Profit before tax", "pbt")):
        f[key] = [qv(row, i) for i in range(min(6, n))]
        f[key].reverse()
    pl = d.get("pl") or d.get("profit_loss") or {}
    cf = d.get("cf") or d.get("cash_flow") or {}
    ra, sh = d.get("ratios", {}), d.get("sh", {})
    heads = d.get("profit_loss_heads")
    if heads and "TTM" in str(heads[-1]):
        pl = {k: v[:-1] for k, v in pl.items()}
    f["sales_annual"] = _series(pl.get("Sales"), 4)
    f["np_annual"] = _series(pl.get("Net Profit"), 3)
    f["ocf_annual"] = _series(cf.get("Cash from Operating Activity"), 3)
    f["oi_fy"] = _series(pl.get("Other Income"), 1)
    f["pbt_fy"] = _series(pl.get("Profit before tax"), 1)
    f["debtor"] = _series(ra.get("Debtor Days"), 3)
    f["roce_annual"] = _series(ra.get("ROCE %"), 2)
    f["promoter"] = _series(sh.get("Promoters"), 2)
    t = d.get("top", {})
    def tn(k):
        return _num(t.get(k, "").replace("\u20b9", "").replace("Cr.", ""))
    f["mcap"] = tn("Market Cap")
    f["pe"] = tn("Stock P/E")
    f["price"] = tn("Current Price")
    hl = t.get("High / Low", "").replace("\u20b9", "")
    parts = [p.strip() for p in hl.split("/")]
    f["hi52"] = _num(parts[0]) if parts else None
    f["lo52"] = _num(parts[1]) if len(parts) > 1 else None
    f["roe"] = tn("ROE")
    f["roce"] = tn("ROCE")
    return f
