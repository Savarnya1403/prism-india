#!/usr/bin/env python3
"""Compute insight tables from the raw databases in data/db/ and write site/db/*.json.

All metrics are derived arithmetic on the published data (returns, ranks, shares, z-scores).
Each output file carries its sources and generation time.
"""
import csv, datetime as dt, json, math, os, statistics as stt, subprocess
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "data", "db")
OUT = os.path.join(ROOT, "site", "db"); os.makedirs(OUT, exist_ok=True)
NOW = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
load = lambda n: json.load(open(os.path.join(DB, n))) if os.path.exists(os.path.join(DB, n)) else None


def save(name, obj):
    obj["generated_at"] = NOW
    json.dump(obj, open(os.path.join(OUT, name), "w"), separators=(",", ":"), ensure_ascii=False)
    print(name, os.path.getsize(os.path.join(OUT, name)) // 1024, "KB")


def r2(x, d=2):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(x, d)


def ret(series, back):
    s = [v for v in series if v is not None]
    if len(s) <= back or not s[-1 - back]:
        return None
    return (s[-1] / s[-1 - back] - 1) * 100


def last(series):
    for v in reversed(series):
        if v is not None:
            return v


# ============================================================ MARKETS
def markets():
    d = load("nse.json")
    if not d:
        return
    dates = d["dates"]; n = len(dates)
    p500 = os.path.join(ROOT, "data", "sources", "nifty500.csv")
    if not os.path.exists(p500):
        subprocess.run(["curl", "-sS", "-L", "-m", "60", "-A", "Mozilla/5.0", "-o", p500, "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv"], check=True)
    meta = {r["Symbol"]: r for r in csv.DictReader(open(p500, encoding="utf-8-sig"))}
    p50 = os.path.join(ROOT, "data", "sources", "nifty50.csv")
    n50 = {r["Symbol"] for r in csv.DictReader(open(p50, encoding="utf-8-sig"))} if os.path.exists(p50) else set()
    # ---------- index board
    idx_rows = []
    for name, x in d["indices"].items():
        c = x["c"]
        if sum(v is not None for v in c) < 100:
            continue
        pe = [v for v in x["pe"] if v]
        pct = (sum(1 for v in pe if v <= pe[-1]) / len(pe) * 100) if pe else None
        idx_rows.append([name, r2(last(c)), r2(x["chg"][-1]), r2(ret(c, 5)), r2(ret(c, 21)), r2(ret(c, 63)), r2(ret(c, 126)), r2(ret(c, min(250, n - 1))),
                         r2(last(x["pe"])), r2(last(x["pb"])), r2(last(x["dy"])), r2(pct, 0)])
    idx_rows.sort(key=lambda r: -(r[7] or -999))
    idx_hist = {k: {"c": [r2(v) for v in d["indices"][k]["c"]], "pe": d["indices"][k]["pe"]} for k in
                ("Nifty 50", "Nifty Bank", "Nifty IT", "Nifty Midcap 150", "Nifty Smallcap 250", "Nifty 500", "India VIX", "Nifty Auto", "Nifty Pharma", "Nifty FMCG", "Nifty Metal", "Nifty Realty", "Nifty PSU Bank", "Nifty Energy")
                if k in d["indices"]}
    # ---------- equity screener + breadth
    eq = d["equity"]
    rows, closes500 = [], {}
    above50 = [0] * n; above200 = [0] * n; cnt50 = [0] * n; cnt200 = [0] * n
    adv = [0] * n; dec = [0] * n; highs = [0] * n; lows = [0] * n
    for s, e in eq.items():
        c = e["c"]
        valid = [v for v in c if v is not None]
        if len(valid) < 60:
            continue
        # breadth over time (NIFTY 500 members)
        if s in meta:
            for i in range(n):
                if c[i] is None:
                    continue
                w50 = [v for v in c[max(0, i - 49):i + 1] if v is not None]
                if len(w50) >= 45:
                    cnt50[i] += 1; above50[i] += c[i] > sum(w50) / len(w50)
                w200 = [v for v in c[max(0, i - 199):i + 1] if v is not None]
                if len(w200) >= 180:
                    cnt200[i] += 1; above200[i] += c[i] > sum(w200) / len(w200)
            closes500[s] = [r2(v) for v in c]
        for i in range(1, n):
            if c[i] is not None and c[i - 1] is not None:
                if c[i] > c[i - 1]: adv[i] += 1
                elif c[i] < c[i - 1]: dec[i] += 1
            w = [v for v in c[max(0, i - 249):i + 1] if v is not None]
            if c[i] is not None and len(w) >= 200:
                if c[i] >= max(w): highs[i] += 1
                if c[i] <= min(w): lows[i] += 1
        lc = last(c)
        win = [v for v in c[-250:] if v is not None]
        rets = [(b / a - 1) for a, b in zip(valid[-61:-1], valid[-60:]) if a]
        vol = stt.pstdev(rets) * math.sqrt(250) * 100 if len(rets) > 20 else None
        val = [v for v in e["val"][-20:] if v is not None]
        vv = [v for v in e["v"] if v is not None]
        spike = (sum(vv[-5:]) / 5) / (sum(vv[-60:]) / 60) if len(vv) >= 60 and sum(vv[-60:]) else None
        dp = [v for v in e["dp"] if v is not None]
        m = meta.get(s, {})
        rows.append([s, e["name"][:48], m.get("Industry", ""), 1 if s in meta else 0, 1 if s in n50 else 0, r2(lc),
                     r2(ret(c, 1)), r2(ret(c, 5)), r2(ret(c, 21)), r2(ret(c, 63)), r2(ret(c, 126)), r2(ret(c, min(249, len(valid) - 1))),
                     r2((lc / max(win) - 1) * 100) if win else None, r2((lc / min(win) - 1) * 100) if win else None,
                     r2(vol, 1), r2(sum(val) / len(val) / 1e7 if val else None, 2), r2(spike), r2(sum(dp[-20:]) / len(dp[-20:]) if dp[-20:] else None, 1),
                     r2((sum(dp[-5:]) / len(dp[-5:]) - sum(dp[-60:]) / len(dp[-60:])) if len(dp) >= 20 else None, 1)])
    cols = ["symbol", "name", "industry", "n500", "n50", "close", "r1d", "r1w", "r1m", "r3m", "r6m", "r1y", "from_high", "from_low", "vol60", "adv20_cr", "vol_spike", "deliv20", "deliv_chg"]
    breadth = dict(dates=dates, above50=[r2(a / c * 100, 1) if c else None for a, c in zip(above50, cnt50)],
                   above200=[r2(a / c * 100, 1) if c else None for a, c in zip(above200, cnt200)], adv=adv, dec=dec, highs=highs, lows=lows)
    # sector aggregates (NIFTY 500 industries): median returns
    sect = defaultdict(list)
    for r in rows:
        if r[3]:
            sect[r[2]].append(r)
    sec_rows = []
    for k, v in sect.items():
        med = lambda j: r2(stt.median([x[j] for x in v if x[j] is not None])) if any(x[j] is not None for x in v) else None
        sec_rows.append([k, len(v), med(8), med(9), med(10), med(11), r2(sum(1 for x in v if (x[12] or -99) > -5) / len(v) * 100, 0)])
    sec_rows.sort(key=lambda r: -(r[3] or -999))
    # participant OI
    poi = defaultdict(dict)
    for r in d["participant_oi"]:
        poi[r["i"]][r["who"]] = r
    pos = []
    for i in sorted(poi):
        row = [dates[i]]
        for who in ("FII", "DII", "Pro", "Client"):
            x = poi[i].get(who, {})
            fl, fs = x.get("Future Index Long"), x.get("Future Index Short")
            cl, pl = x.get("Option Index Call Long"), x.get("Option Index Put Long")
            cs, ps = x.get("Option Index Call Short"), x.get("Option Index Put Short")
            row += [fl, fs, r2(fl / (fl + fs) * 100, 1) if fl and fs else None, (cl or 0) - (cs or 0), (pl or 0) - (ps or 0)]
        pos.append(row)
    pcols = ["date"] + [f"{w}_{k}" for w in ("FII", "DII", "Pro", "Client") for k in ("fut_long", "fut_short", "fut_long_pct", "net_call", "net_put")]
    save("markets.json", dict(source="NSE public archives: CM bhavcopy, all-indices close, participant-wise OI, security-wise delivery",
                              last_date=dates[-1], sessions=n, first_date=dates[0],
                              indices=dict(cols=["index", "close", "chg1d", "r1w", "r1m", "r3m", "r6m", "r1y", "pe", "pb", "dy", "pe_pctile_1y"], rows=idx_rows),
                              index_history=dict(dates=dates, series=idx_hist),
                              sectors=dict(cols=["industry", "stocks", "med_r1m", "med_r3m", "med_r6m", "med_r1y", "pct_within_5pc_of_high"], rows=sec_rows),
                              screener=dict(cols=cols, rows=rows), breadth=breadth, positioning=dict(cols=pcols, rows=pos)))
    save("prices.json", dict(source="NSE CM bhavcopy closes, NIFTY 500 members", dates=dates, closes=closes500))


# ============================================================ FUNDS
STD = ["Large Cap Fund", "Large & Mid Cap Fund", "Mid Cap Fund", "Small Cap Fund", "Multi Cap Fund", "Flexi Cap Fund", "Focused Fund", "ELSS",
       "Value Fund", "Contra Fund", "Dividend Yield Fund", "Sectoral/ Thematic", "Aggressive Hybrid Fund", "Balanced Advantage", "Multi Asset Allocation",
       "Arbitrage Fund", "Equity Savings", "Liquid Fund", "Overnight Fund", "Money Market Fund", "Ultra Short Duration Fund", "Low Duration Fund",
       "Short Duration Fund", "Corporate Bond Fund", "Banking and PSU Fund", "Gilt Fund", "Dynamic Bond", "Index Funds", "Gold ETF", "Other  ETFs", "FoF Overseas"]


def funds():
    d = load("amfi.json")
    if not d:
        return
    P = d["plans"]
    def std(cat):
        for s in STD:
            if s.lower().replace(" ", "") in cat.lower().replace(" ", ""):
                return s
        return None
    direct = [p for p in P if "direct" in (p["plan"] or "").lower() + (p["name"] or "").lower() and "growth" in ((p["option"] or "") + p["name"]).lower()]
    cats = defaultdict(list)
    for p in direct:
        s = std(p["cat"])
        if s:
            cats[s].append(p)
    crow = []
    for s, v in cats.items():
        med = lambda k: r2(stt.median([x[k] for x in v if k in x])) if any(k in x for x in v) else None
        top = max((x for x in v if "1Y" in x), key=lambda x: x["1Y"], default=None)
        crow.append([s, len(v), med("1M"), med("3M"), med("6M"), med("1Y"), med("3Y"), top["name"][:60] if top else None, r2(top["1Y"]) if top else None])
    crow.sort(key=lambda r: -(r[5] or -999))
    rows = [[p["code"], p["name"][:80], p["amc"][:40] if p["amc"] else "", std(p["cat"]) or p["cat"][:40], p["nav"], p.get("1M"), p.get("3M"), p.get("6M"), p.get("1Y"), p.get("3Y")] for p in direct]
    amc = defaultdict(int)
    for p in P:
        amc[p["amc"]] += 1
    save("funds.json", dict(source="AMFI NAV history (portal.amfiindia.com); returns computed point-to-point, 3Y annualised", latest_date=d["latest_date"],
                            plans_total=len(P), direct_growth=len(direct),
                            categories=dict(cols=["category", "plans", "med_1m", "med_3m", "med_6m", "med_1y", "med_3y_cagr", "top_1y_fund", "top_1y"], rows=crow),
                            screener=dict(cols=["code", "scheme", "amc", "category", "nav", "r1m", "r3m", "r6m", "r1y", "r3y"], rows=rows),
                            amcs=sorted(([k, v] for k, v in amc.items() if k), key=lambda x: -x[1])))


# ============================================================ SECTORS
def sectors():
    s = load("sectors.json") or {}
    p = load("power.json") or {}
    out = dict(sources={})
    if s.get("autos"):
        a = s["autos"]; out["autos"] = a; out["sources"]["autos"] = a["source"]
        share = defaultdict(dict)
        for r in a["oem_share"]:
            share[(r["segment"], r["oem"])][r["month"]] = r["share"]
        out["autos_share_matrix"] = [[seg, oem, mm] for (seg, oem), mm in share.items()]
    if s.get("telecom"):
        out["telecom"] = s["telecom"]
    if s.get("rbi_rates"):
        out["rbi_rates"] = s["rbi_rates"]
    if s.get("fuel_prices"):
        out["fuel_prices"] = s["fuel_prices"]
    if p.get("days"):
        out["power"] = p
    save("sectors.json", out)


# ============================================================ MACRO
def macro():
    s = load("stats.json") or {}
    out = {}
    if s.get("cpi"):
        c = s["cpi"]
        months = sorted({r[0] for r in c["groups"]})[-13:]
        sub = defaultdict(dict)
        for m, g, sg, idx, infl in c["groups"]:
            if m in months:
                sub[sg][m] = infl
        out["cpi_heat"] = dict(months=months, rows=[[k] + [v.get(m) for m in months] for k, v in sub.items()])
        latest = max(r[0] for r in c["states"]) if c["states"] else None
        out["cpi_states"] = dict(month=latest, rows=sorted([[r[1], r[3]] for r in c["states"] if r[0] == latest], key=lambda x: -x[1]))
        out["cpi_source"] = c["source"]
    if s.get("iip"):
        rows = s["iip"]["rows"]
        lm = max(r[0] for r in rows)
        out["iip_latest"] = dict(month=lm, rows=sorted([[r[2], r[3], r[5]] for r in rows if r[0] == lm and r[1] != "General"], key=lambda x: -x[2]))
        out["iip_source"] = s["iip"]["source"]
    if s.get("gva"):
        g = s["gva"]["growth"]
        keyf = lambda r: (r[0], r[1])
        lq = max(g, key=keyf) if g else None
        out["gva_latest"] = dict(fy=lq[0], quarter=lq[1], rows=sorted([[r[2], r[3]] for r in g if keyf(r) == keyf(lq)], key=lambda x: -x[1])) if lq else None
        out["gva_source"] = s["gva"]["source"]
    if s.get("trade_hs"):
        t = s["trade_hs"]["rows"]
        yrs = sorted({r["year"] for r in t})
        tbl = defaultdict(dict)
        for r in t:
            tbl[(r["flow"], r["hs"], r["chapter"])][r["year"]] = r["usd"]
        out["trade_hs"] = dict(years=yrs, rows=[[f, hs, ch] + [r2((v.get(y) or 0) / 1e9, 2) for y in yrs] for (f, hs, ch), v in tbl.items()], source=s["trade_hs"]["source"])
    if s.get("worldbank"):
        out["worldbank"] = s["worldbank"]
    save("macro.json", out)


# ============================================================ ALT
def alt():
    a = load("alt.json")
    if not a:
        return
    att = []
    for c in a["attention"]["companies"]:
        v = c["views"]
        if len(v) < 120:
            continue
        base = v[-372:-7] if len(v) > 380 else v[:-7]
        mu, sd = stt.mean(base), stt.pstdev(base) or 1
        w7 = stt.mean(v[-7:])
        att.append([c["symbol"], c["company"], c["industry"], c["article"], round(w7), round(mu), r2((w7 - mu) / sd), max(v[-30:]), r2((stt.mean(v[-90:]) / stt.mean(v[-455:-365]) - 1) * 100 if len(v) > 455 and stt.mean(v[-455:-365]) else None, 1)])
    att.sort(key=lambda r: -(r[6] or -99))
    series = {c["symbol"]: dict(start=c["start"], views=c["views"][-365:]) for c in a["attention"]["companies"]}
    news = []
    for c in a["news"]["companies"]:
        arts, tone = c["articles"], c["tone"]
        if len(arts) < 30:
            continue
        b = arts[:-7]; mu = stt.mean(b) or 1
        news.append([c["symbol"], c["company"], sum(arts), round(stt.mean(arts[-7:]), 1), r2(stt.mean(arts[-7:]) / mu, 2), r2(stt.mean(tone[-7:]), 2), r2(stt.mean(tone), 2)])
    news.sort(key=lambda r: -(r[4] or 0))
    save("alt.json", dict(attention=dict(source=a["attention"]["source"], end=a["attention"]["end"],
                                         cols=["symbol", "company", "industry", "article", "avg_7d", "avg_1y", "z_7d", "max_30d", "chg_90d_yoy_pct"], rows=att, series=series),
                          news=dict(source=a["news"]["source"], cols=["symbol", "company", "articles_3m", "avg_7d", "ratio_7d_vs_base", "tone_7d", "tone_3m"], rows=news,
                                    series={c["symbol"]: dict(days=c["days"], articles=c["articles"], tone=c["tone"]) for c in a["news"]["companies"]}, failed=a["news"]["failed"]),
                          apps=a["apps"], apps_history=a.get("apps_history", [])))


if __name__ == "__main__":
    for fn in (markets, funds, sectors, macro, alt):
        try:
            fn()
        except Exception as e:
            import traceback; traceback.print_exc(); print("ERR", fn.__name__, e)
