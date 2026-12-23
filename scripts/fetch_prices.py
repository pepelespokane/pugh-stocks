"""Fetch public price history for every ticker in holdings.json and write data/prices.json.

Standard library only (runs in GitHub Actions with no installs).
Returns use Yahoo's adjusted close, so funds include reinvested dividends (total return).
Index returns are price-only, which is how the Dow/S&P/Nasdaq are normally quoted.
If a ticker fails, its previous data is kept (from the last deployed prices.json).
"""
import json, os, sys, time, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOLDINGS = os.path.join(ROOT, "holdings.json")
OUT = os.path.join(ROOT, "data", "prices.json")
FALLBACK_URL = os.environ.get("FALLBACK_URL", "https://pepelespokane.github.io/pugh-stocks/data/prices.json")
UA = {"User-Agent": "Mozilla/5.0 (compatible; pugh-stocks/1.0)"}

PERIODS = [("1W", {"days": 7}), ("1M", {"months": 1}), ("3M", {"months": 3}), ("6M", {"months": 6}),
           ("1Y", {"months": 12}), ("3Y", {"months": 36}), ("5Y", {"months": 60})]


def http_json(url, tries=4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # 429s and timeouts happen on shared runners
            last = e
            time.sleep(2 + i * 4)
    raise last


def tickers_from(holdings):
    seen = []
    for x in holdings["indices"]:
        if x["t"] not in seen:
            seen.append(x["t"])
    for g in holdings["groups"]:
        for a in g["accounts"]:
            for f in a["funds"]:
                t = f.get("t")
                if t and t not in seen:
                    seen.append(t)
    return seen


def minus(d, days=0, months=0):
    if days:
        return d - timedelta(days=days)
    y, m = d.year, d.month - months
    while m <= 0:
        m += 12
        y -= 1
    day = min(d.day, [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return d.replace(year=y, month=m, day=day)


def is_mutual_fund(ticker):
    return len(ticker) >= 5 and ticker.endswith("X") and not ticker.startswith("^")


def fix_unreported_distributions(pts, bench):
    """Yahoo often lags a year-end capital-gains distribution: the NAV drops overnight but the
    adjusted close isn't back-adjusted yet, so it reads as a crash. When a mutual fund falls more
    than 4% AND trails the S&P 500 by more than 6 points that day, treat the gap as a distribution and
    back-adjust earlier prices. Returns (adjusted points, list of ISO dates adjusted)."""
    bench_ret = {}
    for (d0, c0), (d1, c1) in zip(bench, bench[1:]):
        bench_ret[d1] = c1 / c0 - 1
    factors, flagged = [1.0] * len(pts), []
    for i in range(1, len(pts)):
        d, c = pts[i]
        r = c / pts[i - 1][1] - 1
        b = bench_ret.get(d, 0.0)
        if r < -0.04 and (r - b) < -0.06:
            factors[i - 1] = (1 + r) / (1 + b)  # applies to every point before day i
            flagged.append(d.isoformat())
    if not flagged:
        return pts, []
    out, running = [None] * len(pts), 1.0
    for i in range(len(pts) - 1, -1, -1):
        out[i] = (pts[i][0], pts[i][1] * running)
        running *= factors[i - 1] if i > 0 else 1.0
    return out, flagged


def fetch(ticker, is_index, bench=None):
    now = int(time.time())
    start = now - int((5 * 365.25 + 20) * 86400)
    sym = urllib.request.quote(ticker)
    data = None
    for host in ("query1", "query2"):
        try:
            data = http_json(f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}"
                             f"?period1={start}&period2={now + 86400}&interval=1d&includeAdjustedClose=true&events=div%2Csplit")
            break
        except Exception as e:
            err = e
    if data is None:
        raise err
    res = data["chart"]["result"][0]
    meta = res["meta"]
    ts = res.get("timestamp") or []
    q = res["indicators"]
    closes = q["quote"][0]["close"]
    adj = (q.get("adjclose") or [{}])[0].get("adjclose") if not is_index else None
    series = adj or closes
    pts = []
    for t, c in zip(ts, series):
        if c is None:
            continue
        d = datetime.fromtimestamp(t + (meta.get("gmtoffset") or 0), tz=timezone.utc).date()
        if pts and pts[-1][0] == d:
            pts[-1] = (d, c)
        else:
            pts.append((d, c))
    # Today's bar often has a null close; use the live/last price with its own date instead.
    rmp, rmt = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
    if rmp and rmt:
        rd = datetime.fromtimestamp(rmt + (meta.get("gmtoffset") or 0), tz=timezone.utc).date()
        if pts and rd > pts[-1][0]:
            if not is_index and adj and pts:
                # keep adjusted-close scale consistent: scale raw price by the last adj/raw ratio
                raw_last = next((c for c in reversed(closes) if c is not None), None)
                ratio = (pts[-1][1] / raw_last) if raw_last else 1.0
                pts.append((rd, rmp * ratio))
            else:
                pts.append((rd, rmp))
    if len(pts) < 2:
        raise ValueError("no history")
    flagged = []
    if bench and is_mutual_fund(ticker):
        pts, flagged = fix_unreported_distributions(pts, bench)
    last_d, last_c = pts[-1]
    rets = {"1D": last_c / pts[-2][1] - 1}
    for key, delta in PERIODS:
        target = minus(last_d, **delta)
        base = None
        for d, c in pts:  # last point on or before target
            if d <= target:
                base = c
            else:
                break
        if base is None:
            # history doesn't reach back far enough (allow a few days of slack at the 5Y edge)
            if (pts[0][0] - target).days <= 6:
                base = pts[0][1]
        rets[key] = None if base is None else last_c / base - 1
    ann = {}
    for key, yrs in (("3Y", 3), ("5Y", 5)):
        if rets.get(key) is not None:
            ann[key] = (1 + rets[key]) ** (1 / yrs) - 1
    decimals = 2 if is_index else 4
    # Chart series: daily for the last ~13 months, weekly (Fridays-ish: every 5th point) before that.
    cut = minus(last_d, months=13)
    old = [p for p in pts if p[0] < cut]
    recent = [p for p in pts if p[0] >= cut]
    chart = old[::5] + recent
    return {
        "name": meta.get("longName") or meta.get("shortName") or ticker,
        "price": round(meta.get("regularMarketPrice") or closes[-1] or last_c, 2),
        "asOf": last_d.isoformat(),
        "marketTime": meta.get("regularMarketTime"),
        "ret": {k: (None if v is None else round(v, 5)) for k, v in rets.items()},
        "ann": {k: round(v, 5) for k, v in ann.items()},
        "chart": {"d": [p[0].isoformat() for p in chart], "c": [round(p[1], decimals) for p in chart]},
        "distAdjusted": flagged,
        "_pts": pts,
    }


def main():
    with open(HOLDINGS, encoding="utf-8") as f:
        holdings = json.load(f)
    index_set = {x["t"] for x in holdings["indices"]}
    previous = {}
    try:
        previous = http_json(FALLBACK_URL, tries=1).get("tickers", {})
    except Exception:
        if os.path.exists(OUT):
            with open(OUT, encoding="utf-8") as f:
                previous = json.load(f).get("tickers", {})
    out, failed = {}, []
    bench = None
    order = tickers_from(holdings)
    if "^GSPC" in order:  # fetch the S&P first; it's the yardstick for spotting distributions
        order.remove("^GSPC")
        order.insert(0, "^GSPC")
    for t in order:
        try:
            out[t] = fetch(t, t in index_set, bench)
            if t == "^GSPC":
                bench = out[t]["_pts"]
        except Exception as e:
            failed.append(t)
            print(f"WARN {t}: {e}", file=sys.stderr)
            if t in previous:
                out[t] = dict(previous[t], stale=True)
        time.sleep(0.4)
    if not out:
        print("No data fetched at all; leaving prices.json unchanged", file=sys.stderr)
        sys.exit(1)
    for v in out.values():
        v.pop("_pts", None)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    payload = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "failed": failed, "holdings": holdings, "tickers": out}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, separators=(",", ":"))
    print(f"Wrote {len(out)} tickers ({len(failed)} failed: {failed}) -> {OUT}")


if __name__ == "__main__":
    main()
