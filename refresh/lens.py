"""His framework's lens rules, applied to Screener facts."""
PASS, WATCH, FAIL, NA = "pass", "watch", "fail", "na"


def inr(x):
    """Indian digit grouping, no decimals."""
    if x is None:
        return "n/a"
    neg = x < 0
    s = str(int(round(abs(x))))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if neg else "") + s


def pct(x, d=1):
    if x is None:
        return "n/a"
    return ("%+." + str(d) + "f%%") % x


def rating(x, d=1):
    if x is None:
        return "n/a"
    if abs(x) < 10:
        return ("%.2f" % x).rstrip("0").rstrip(".")
    return "%.1f" % x


def growth(rg):
    if rg is None:
        return NA, "n/a", "No comparable year-earlier quarter"
    v = pct(rg)
    w = "%s revenue %s cr vs %s cr a year earlier" % (
        "Q", inr(0), inr(0))  # replaced by caller
    if rg >= 20:
        return PASS, v, w
    if rg >= 0:
        return WATCH, v, w
    return FAIL, v, w


def accel(delta, have6):
    if not have6:
        return NA, "n/a", "Needs 6 quarters of sales"
    v = ("%+.1f pts" % delta) if delta is not None else "n/a"
    if delta is None:
        return NA, "n/a", "Needs 6 quarters of sales"
    if delta >= 2:
        return PASS, v, ""
    if delta > -2:
        return WATCH, v, ""
    return FAIL, v, ""


def margin(d):
    if d is None:
        return NA, "n/a", "No comparable quarter"
    v = "%+.1f pts" % d
    if d >= 1:
        return PASS, v, ""
    if d >= 0:
        return WATCH, v, ""
    return FAIL, v, ""


def profit(g):
    if g is None:
        return NA, "n/a", "Base-year operating profit was zero or negative (or missing)"
    v = "%+.0f%%" % g
    if g >= 20:
        return PASS, v, ""
    if g >= 0:
        return WATCH, v, ""
    return FAIL, v, ""


def returns(roe, roce, trend):
    if roe is None or roce is None:
        return NA, "n/a", "ROE/ROCE not available"
    v = "ROE %s%% / ROCE %s%%" % (rating(roe), rating(roce))
    w = "Screener latest annual ROE/ROCE."
    if trend and len(trend) >= 2:
        w += " ROCE trend: %.0f%% \u2192 %.0f%%" % (trend[-2], trend[-1])
    rising = not (trend and len(trend) >= 2 and trend[-1] < trend[-2])
    if roe >= 15 and roce >= 15:
        return PASS, v, w
    if roe >= 10 and roce >= 10 and rising:
        return WATCH, v, w
    return FAIL, v, w


def momentum(tests):
    """tests: list of (label, ok, detail) for the tests with data."""
    if not tests:
        return NA, "n/a", ""
    passed = sum(1 for t in tests if t[1])
    total = len(tests)
    v = "%d of %d tests" % (passed, total)
    w = "; ".join("%s: %s (%s)" % (t[0], "pass" if t[1] else "fail", t[2]) for t in tests)
    if passed == total:
        return PASS, v, w
    if total == 3 and passed == 2:
        return WATCH, v, w
    return FAIL, v, w


def accounting(cc, debtor, oi_share, promoter):
    """Each arg is (assessable, flagged, text)."""
    checks = [c for c in (cc, debtor, oi_share, promoter) if c[0]]
    flags = sum(1 for c in checks if c[1])
    w = " | ".join(c[2] for c in (cc, debtor, oi_share, promoter))
    v = "%d flag%s on %d check%s" % (flags, "" if flags == 1 else "s",
                                     len(checks), "" if len(checks) == 1 else "s")
    if not checks:
        return NA, "n/a", "Not assessed"
    return ("flag" if flags else "clear"), v, w


def score(lenses):
    pts = {PASS: 1.0, WATCH: 0.5, FAIL: 0.0, NA: 0.0}
    keys = ("growth", "accel", "margin", "profit", "returns", "momentum")
    return sum(pts[lenses[k]["s"]] for k in keys), sum(
        1 for k in keys if lenses[k]["s"] != NA)
