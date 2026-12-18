"""Rebuild a holdings row from Screener facts + market data."""
import lens as L

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _yoy(s, i):
    if len(s) < 5 - i:
        return None
    a, b = s[-1 - i], s[-5 - i]
    if a is None or not b:
        return None
    return (a / b - 1) * 100


def build_row(f, old, mkt, asof):
    """f: facts from screener; old: existing row (kept for identity fields);
    mkt: {price, chg, liq, ma50, ret6m, nifty6m}"""
    labels = f.get("labels") or []
    q = f.get("q") or ""
    prev_q = labels[-2] if len(labels) >= 2 else q
    sales, opm, op = f.get("sales") or [], f.get("opm") or [], f.get("op") or []
    nq = f.get("nq") or len(sales)
    have6 = nq >= 6 and len(sales) >= 6 and sales[-6] not in (None, 0)

    rg = _yoy(sales, 0)
    rg_prev = _yoy(sales, 1) if have6 else None
    g_s, g_v, _ = L.growth(rg)
    g_w = "%s revenue %s cr vs %s cr a year earlier" % (
        q, L.inr(sales[-1] if sales else None),
        L.inr(sales[-5] if len(sales) >= 5 else None))

    if rg is not None and rg_prev is not None:
        a_s, a_v, a_w = L.accel(round(rg, 1) - round(rg_prev, 1), True)
        a_w = "%s %s vs %s %s" % (q, L.pct(rg), prev_q, L.pct(rg_prev))
    else:
        a_s, a_v, a_w = L.accel(None, False)

    d_opm = (opm[-1] - opm[-5]) if len(opm) >= 5 and opm[-1] is not None and opm[-5] is not None else None
    m_s, m_v, m_w = L.margin(d_opm)
    if d_opm is not None:
        m_w = "OPM %.0f%% vs %.0f%% a year earlier" % (opm[-1], opm[-5])

    if len(op) >= 5 and op[-1] is not None and op[-5] and op[-5] > 0:
        pg = (op[-1] / op[-5] - 1) * 100
        p_s, p_v, p_w = L.profit(pg)
        p_w = "%s cr vs %s cr" % (L.inr(op[-1]), L.inr(op[-5]))
    else:
        p_s, p_v, p_w = L.profit(None)

    r_s, r_v, r_w = L.returns(f.get("roe"), f.get("roce"), f.get("roce_annual"))

    # accounting checks
    ocf, np_ = f.get("ocf_annual") or [], f.get("np_annual") or []
    if len(ocf) == 3 and len(np_) == 3 and None not in ocf and None not in np_ and sum(np_) > 0:
        ratio = sum(ocf) / sum(np_)
        cc = (True, ratio < 0.6,
              "Cash conversion: 3-yr operating cash flow / net profit = %.2fx%s"
              % (ratio, " (flag)" if ratio < 0.6 else ""))
    else:
        cc = (False, False, "Cash conversion: n/a (missing or loss years)")
    deb = f.get("debtor") or []
    if len(deb) == 3 and None not in deb and deb[0]:
        up = (deb[-1] / deb[0] - 1) * 100
        deb_c = (True, up > 25,
                 "Receivable days: %.0f \u2192 %.0f days over 2 years%s"
                 % (deb[0], deb[-1], " (flag)" if up > 25 else ""))
    else:
        deb_c = (False, False, "Receivable days: n/a")
    oi, pbt = f.get("oi_fy") or [], f.get("pbt_fy") or []
    if oi and pbt and pbt[-1] and pbt[-1] > 0:
        share = oi[-1] / pbt[-1] * 100
        oi_c = (True, share > 25,
                "Other income share: %.0f%% of last FY pre-tax profit%s"
                % (share, " (flag)" if share > 25 else ""))
    else:
        oi_c = (False, False, "Other income share: n/a")
    pr = f.get("promoter") or []
    if len(pr) == 2 and None not in pr:
        drop = pr[0] - pr[1]
        pr_c = (True, drop >= 5,
                "Promoter holding: %.1f%% \u2192 %.1f%% over 2 quarters%s"
                % (pr[0], pr[1], " (flag)" if drop >= 5 else ""))
    else:
        pr_c = (False, False, "Promoter holding: n/a")
    acc_s, acc_v, acc_w = L.accounting(cc, deb_c, oi_c, pr_c)

    # momentum
    price = mkt.get("price") or f.get("price")
    hi52 = f.get("hi52")
    tests = []
    if price and hi52:
        off = (price / hi52 - 1) * 100
        tests.append(("Within 15% of 52w high", off >= -15, "%+.1f%% from %s" % (off, "{:,.1f}".format(hi52))))
    if price and mkt.get("ma50"):
        tests.append(("Above 50-day average", price > mkt["ma50"],
                      "%.1f vs %.1f" % (price, mkt["ma50"])))
    if mkt.get("ret6m") is not None and mkt.get("nifty6m") is not None:
        tests.append(("Beats Nifty 500 over 6 months", mkt["ret6m"] > mkt["nifty6m"],
                      "%+.1f%% vs %+.1f%%" % (mkt["ret6m"], mkt["nifty6m"])))
    mo_s, mo_v, mo_w = L.momentum(tests)
    if len(tests) < 2:
        mo_s, mo_v = L.NA, "n/a"
        mo_w = "Market data incomplete this run"
    if old and old.get("etf"):
        mo_s, mo_v = L.NA, "n/a"
    if not mkt.get("price"):
        # no live market data this run: keep the previous price-based reading
        price = (old or {}).get("price")
        mkt = dict(mkt)
        mkt["chg"] = (old or {}).get("chg", 0)
        mkt["liq"] = None
        if old and old.get("lenses"):
            mo_s, mo_v, mo_w = (old["lenses"]["momentum"]["s"], old["lenses"]["momentum"]["v"],
                                old["lenses"]["momentum"]["w"])

    mcap = f.get("mcap")
    gates = {}
    if old and old.get("etf"):
        gates["size"] = {"s": L.NA, "v": "ETF", "w": "n/a"}
    else:
        gates["size"] = {"s": L.PASS if (mcap or 0) >= 5000 else L.FAIL,
                         "v": "\u20b9%s cr" % L.inr(mcap), "w": "Screener market cap"}
    liq = mkt.get("liq")
    if liq is None and old and old.get("gates", {}).get("liq", {}).get("s") not in (None, L.NA):
        gates["liq"] = dict(old["gates"]["liq"])
    else:
        gates["liq"] = {"s": (L.PASS if (liq or 0) >= 5 else L.FAIL) if liq is not None else L.NA,
                        "v": ("\u20b9%.1f cr/day" % liq) if liq is not None else "n/a",
                        "w": "Yahoo Finance close \u00d7 volume, NSE"}
    gatefail = [k for k, v in gates.items() if v["s"] == L.FAIL]

    lenses = {
        "growth": {"s": g_s, "v": g_v, "w": g_w},
        "accel": {"s": a_s, "v": a_v, "w": a_w},
        "margin": {"s": m_s, "v": m_v, "w": m_w},
        "profit": {"s": p_s, "v": p_v, "w": p_w},
        "returns": {"s": r_s, "v": r_v, "w": r_w},
        "momentum": {"s": mo_s, "v": mo_v, "w": mo_w},
        "pead": {"s": L.NA, "v": "n/a", "w": 'His rule: "for non portfolio stocks"'},
        "acc": {"s": acc_s, "v": acc_v, "w": acc_w},
    }
    sc, app = L.score(lenses)
    cagr3 = None
    sa = f.get("sales_annual") or []
    if len(sa) == 4 and sa[0] and sa[3]:
        cagr3 = round(((sa[3] / sa[0]) ** (1 / 3) - 1) * 100)
    offhi = round((price / hi52 - 1) * 100, 1) if price and hi52 else None
    row = dict(old or {})
    row.update({
        "t": f["t"],
        "name": (old or {}).get("name", f["t"]),
        "sector": (old or {}).get("sector", ""),
        "u": (old or {}).get("u", "hold"),
        "etf": bool((old or {}).get("etf", False)),
        "price": price,
        "chg": mkt.get("chg", 0),
        "asof": asof,
        "mcap": mcap,
        "pe": f.get("pe"),
        "hi52": hi52,
        "offhi": offhi,
        "q": q,
        "rg": round(rg, 1) if rg is not None else None,
        "roe": f.get("roe"),
        "roce": f.get("roce"),
        "cagr3": cagr3,
        "lenses": lenses,
        "gates": gates,
        "score": sc,
        "app": app,
        "gatefail": gatefail,
        "sess": (old or {}).get("sess", 247),
        "pead": (old or {}).get("pead"),
        "src": (old or {}).get("src", ""),
    })
    return row
