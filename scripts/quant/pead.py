#!/usr/bin/env python3
"""Post-earnings-announcement drift (PEAD) deep dive on NSE data. Output: site/db/pead.json, warehouse/pead_events.

Results events: board-meeting outcomes inside SEBI's results windows, or filings naming financial results (NSE's archive
does not tag results consistently; see tests.py). One event per stock per 45 days. Liquid stocks only (Rs 5 crore a day).
Reaction = abnormal return (stock minus Nifty 50) on the filing day and the next day, because filing times are not archived.
Drift is measured from the close of day +1, so every drift number is something a trader could still have captured.

  1. Paths: average cumulative abnormal return from day -20 to +120 by reaction quintile (quintiles within each quarter).
  2. Conditioning: Q5-Q1 drift (days 2-60) within subgroups: size, reaction-day volume, delivery share, pre-results run-up,
     gap-and-go vs gap-and-fade, reporting timing within the season, VIX regime, industry, year, streaks.
  3. Strategy: calendar-time portfolios. Long = reactions above the 80th percentile of the PRIOR 365 days of reactions
     (no look-ahead), entered at the close of day +1 and held 40 trading days; short = below the 20th percentile, F&O stocks
     only (short positions need stock futures). Daily excess return over the Nifty, gross and after an assumed cost.
  4. Information transfer: early reporters' average reaction in an industry vs later reporters' reactions in that quarter.
  5. Earnings-announcement premium (days -5..-1) and the size of results-day moves by industry.
  6. Live list: results in the last 60 trading days in the top / bottom reaction quintile, with drift so far.
"""
import datetime as dt, importlib.util, json, math, os, sys
import numpy as np, pyarrow as pa, pyarrow.parquet as pq
HERE = os.path.dirname(__file__)
spec = importlib.util.spec_from_file_location("tests", os.path.join(HERE, "tests.py"))
t = importlib.util.module_from_spec(spec); spec.loader.exec_module(t)
con, T, ex, nw_mean, add = t.con, t.T, t.ex, t.nw_mean, t.add
ROOT, WH = t.ROOT, t.WH
COST = 0.005   # assumed round trip: brokerage, STT, stamp duty, exchange fees and impact for liquid names
HOLD = 40


def events():
    A = T("nse_announcements")
    con.execute(f"""create or replace temp table rev as
        with e as (select distinct symbol, date from {A} where (category = 'Outcome of Board Meeting' and (
                      (month(date) = 1 and day(date) >= 10) or (month(date) = 2 and day(date) <= 14) or (month(date) = 4 and day(date) >= 10) or month(date) = 5
                      or (month(date) = 7 and day(date) >= 10) or (month(date) = 8 and day(date) <= 14) or (month(date) = 10 and day(date) >= 10) or (month(date) = 11 and day(date) <= 14)))
                      or (category in ('Outcome of Board Meeting', 'Financial Results Updates', 'Publish Audited Results') and regexp_matches(lower(text), '(audited|unaudited|financial) results?'))),
             d as (select *, lag(date) over (partition by symbol order by date) pd from e)
        select symbol, date from d where pd is null or date - pd > 45""")
    ind = f"left join (select symbol, industry from {T('nse_industry')}) ii using (symbol)" if ex("nse_industry") else "left join (select null symbol, null industry) ii using (symbol)"
    dl = f"left join (select symbol, date, delivery_pct from {T('nse_delivery')} where series = 'EQ') dd using (symbol, date)" if ex("nse_delivery") else ""
    con.execute(f"""create or replace temp table pv as select p.*, q.cs - p.cs c120, r.cs - p.cs cpre20, s.cs - p.cs cpre5,
                        q2.cs - p.cs c1b from p
                    left join p q on q.symbol = p.symbol and q.k = p.k + 120
                    left join p r on r.symbol = p.symbol and r.k = p.k - 21
                    left join p s on s.symbol = p.symbol and s.k = p.k - 6
                    left join p q2 on q2.symbol = p.symbol and q2.k = p.k + 1
                    where (p.symbol, p.date) in (select symbol, date from rev)""")
    vix = f"(select date, close vix from ixc where index = 'India VIX')"
    con.execute(f"""create or replace temp table ev2 as
        select rev.symbol, rev.date, pe.k, pe.ar a0, pe.c1, pe.c5, pe.c20, pe.c60, pv.c120, -pv.cpre20 pre20, -pv.cpre5 pre5,
               pe.value / nullif(pe.liq20, 0) vx, pe.liq20, ii.industry, {"dd.delivery_pct" if dl else "null"} dp,
               ln(e.open / nullif(e.prev_close, 0)) gap0, ln(e.close / nullif(e.open, 0)) intra0, v.vix,
               strftime(rev.date, '%Y') || 'Q' || quarter(rev.date) qtr
        from rev join pe using (symbol, date) join pv using (symbol, date)
        join {T('nse_equity')} e on e.symbol = rev.symbol and e.date = rev.date and e.series = 'EQ'
        {ind} {dl} left join {vix} v on v.date = rev.date
        where {t.ELIG}""")
    rows = con.execute("""select symbol, date, k, a0, c1, c5, c20, c60, c120, pre20, pre5, vx, liq20, industry, dp, gap0, intra0, vix, qtr from ev2 order by date""").fetchall()
    cols = ["symbol", "date", "k", "a0", "c1", "c5", "c20", "c60", "c120", "pre20", "pre5", "vx", "liq20", "industry", "dp", "gap0", "intra0", "vix", "qtr"]
    E = [dict(zip(cols, r)) for r in rows]
    for e in E:
        e["re"] = (e["a0"] or 0) + (e["c1"] or 0)
        e["d5"] = None if e["c5"] is None else e["c5"] - e["c1"]
        e["d20"] = None if e["c20"] is None else e["c20"] - e["c1"]
        e["d60"] = None if e["c60"] is None else e["c60"] - e["c1"]
        e["d120"] = None if e["c120"] is None else e["c120"] - e["c1"]
    # quintile of reaction within quarter (ties by order)
    byq = {}
    for e in E:
        byq.setdefault(e["qtr"], []).append(e)
    for q, v in byq.items():
        v.sort(key=lambda e: e["re"])
        for i, e in enumerate(v):
            e["qn"] = i * 5 // len(v) + 1
            e["qpct"] = i / max(1, len(v) - 1)
        # size and volume terciles within quarter
        for key, name in (("liq20", "size3"), ("vx", "vol3"), ("dp", "dp3"), ("pre20", "pre3")):
            w = sorted([e for e in v if e[key] is not None], key=lambda e: e[key])
            for i, e in enumerate(w):
                e[name] = i * 3 // len(w) + 1
        # reporting timing: rank of filing date within the quarter's season
        ds = sorted({e["date"] for e in v})
        for e in v:
            e["timing3"] = ds.index(e["date"]) * 3 // len(ds) + 1
    print("pead events", len(E), "quarters", len(byq), flush=True)
    return E


def spread(E, key="d60", group=None, min_q=8):
    """Q5 minus Q1 mean drift per quarter, then Newey-West t across quarters."""
    byq = {}
    for e in E:
        if e.get(key) is None or (group and not group(e)):
            continue
        byq.setdefault(e["qtr"], {}).setdefault(e["qn"], []).append(e[key])
    sp = [np.mean(v[5]) - np.mean(v[1]) for q, v in sorted(byq.items()) if len(v.get(5, [])) >= 5 and len(v.get(1, [])) >= 5]
    if len(sp) < min_q:
        return None
    m, tt = nw_mean(sp, 1)
    q5 = [x for q, v in byq.items() for x in v.get(5, [])]; q1 = [x for q, v in byq.items() for x in v.get(1, [])]
    return dict(spread=round(m * 100, 2), t=None if tt is None else round(tt, 2), quarters=len(sp), n5=len(q5), n1=len(q1),
                q5=round(float(np.mean(q5)) * 100, 2), q1=round(float(np.mean(q1)) * 100, 2))


def paths(E):
    con.execute("create or replace temp table evq (symbol varchar, date date, qn int)")
    con.executemany("insert into evq values (?, ?, ?)", [(e["symbol"], e["date"], e["qn"]) for e in E])
    rows = con.execute("""select evq.qn, q.k - pe.k off, avg(q.cs - pe.cs + pe.ar), count(*) from evq join pe using (symbol, date)
                          join p q on q.symbol = pe.symbol and q.k between pe.k - 20 and pe.k + 120 group by 1, 2 order by 1, 2""").fetchall()
    out = {}
    for qn, off, v, n in rows:
        out.setdefault(str(qn), []).append([int(off), round(v * 100, 3)])
    return out


def strategy(E):
    """Calendar-time portfolios with expanding (prior 365 days) reaction thresholds."""
    import bisect
    Es = sorted(E, key=lambda e: e["date"])
    hist, pos = [], []
    fo = set()
    if ex("nse_fo"):
        fo = {(s, d) for s, d in con.execute(f"select distinct symbol, date from {T('nse_fo')} where instrument in ('FUTSTK', 'STF') and date >= '2018-01-01'").fetchall()}
    for e in Es:
        hist = [h for h in hist if (e["date"] - h[0]).days <= 365]
        if len(hist) >= 200:
            vals = sorted(h[1] for h in hist)
            pct = bisect.bisect_left(vals, e["re"]) / len(vals)
            if pct >= 0.8:
                pos.append((e["symbol"], e["k"] + 1, e["k"] + 1 + HOLD, "long", (e["symbol"], e["date"]) in fo))
            elif pct <= 0.2:
                pos.append((e["symbol"], e["k"] + 1, e["k"] + 1 + HOLD, "short", (e["symbol"], e["date"]) in fo))
        hist.append((e["date"], e["re"]))
    con.execute("create or replace temp table pos (symbol varchar, k1 int, k2 int, side varchar, fo boolean)")
    con.executemany("insert into pos values (?, ?, ?, ?, ?)", pos)
    rows = con.execute("""select q.date, pos.side, pos.fo, avg(q.ar), count(*), sum((q.k = pos.k1 + 1)::int) from pos join p q on q.symbol = pos.symbol and q.k > pos.k1 and q.k <= pos.k2
                          group by 1, 2, 3 order by 1""").fetchall()
    by = {}
    for d, side, f, a, n, new in rows:
        by.setdefault(d, {})[(side, f)] = (a, n, new)
    def comb(d, side, fo_only):
        ks = [(side, True)] if fo_only else [(side, True), (side, False)]
        a = sum(by[d][k][0] * by[d][k][1] for k in ks if k in by[d]); n = sum(by[d][k][1] for k in ks if k in by[d]); new = sum(by[d][k][2] for k in ks if k in by[d])
        return (a / n, n, new) if n else (None, 0, 0)
    dates = sorted(by)
    L = [comb(d, "long", False) for d in dates]
    S = [comb(d, "short", True) for d in dates]
    out = {}
    def stats(x, cost_daily, label):
        x = np.array(x); c = np.array(cost_daily)
        m, tt = nw_mean(list(x), 5)
        net = x - c
        eq = np.cumprod(1 + net)
        add("pead", f"PEAD strategy: {label}", "excess % / day", m * 100, tt, len(x))
        return dict(days=len(x), ann_gross=round(((1 + x).prod() ** (252 / len(x)) - 1) * 100, 1), ann_net=round(((1 + net).prod() ** (252 / len(x)) - 1) * 100, 1),
                    t=None if tt is None else round(tt, 2), sharpe=round(float(x.mean() / x.std() * math.sqrt(252)), 2), sharpe_net=round(float(net.mean() / net.std() * math.sqrt(252)), 2),
                    maxdd=round(float((eq / np.maximum.accumulate(eq) - 1).min()) * 100, 1), hit=round(float((x > 0).mean()) * 100, 0))
    li = [i for i, v in enumerate(L) if v[0] is not None and v[1] >= 10]
    out["long"] = stats([L[i][0] for i in li], [COST * L[i][2] / L[i][1] for i in li], "long top-quintile reactions vs Nifty")
    out["long"]["avg_positions"] = round(float(np.mean([L[i][1] for i in li])), 0)
    ls = [i for i, (a, b) in enumerate(zip(L, S)) if a[0] is not None and b[0] is not None and a[1] >= 10 and b[1] >= 5]
    if len(ls) > 250:
        out["long_short"] = stats([L[i][0] - S[i][0] for i in ls], [COST * (L[i][2] / L[i][1] + S[i][2] / S[i][1]) for i in ls], "long top minus short bottom (F&O)")
        out["long_short"]["avg_short_positions"] = round(float(np.mean([S[i][1] for i in ls])), 0)
    ser, eL, eS = [], 1.0, 1.0
    sidx = set(ls)
    for i, d in enumerate(dates):
        if i in li:
            eL *= 1 + L[i][0]
        if i in sidx:
            eS *= 1 + (L[i][0] - S[i][0])
        if i % 5 == 0:
            ser.append([str(d), round(eL, 4), round(eS, 4)])
    out["curve"] = ser
    out["positions"] = len(pos); out["hold"] = HOLD; out["cost"] = COST
    yrs = {}
    for i in li:
        y = dates[i].year; yrs.setdefault(y, 1.0); yrs[y] *= 1 + L[i][0]
    out["by_year"] = [[y, round((v - 1) * 100, 1)] for y, v in sorted(yrs.items())]
    print("pead strategy", {k: v for k, v in out.items() if k not in ("curve", "by_year")}, flush=True)
    return out


def info_transfer(E):
    """Within industry-quarter: early third reporters' mean reaction vs later reporters' reactions."""
    by = {}
    for e in E:
        if e.get("industry"):
            by.setdefault((e["industry"], e["qtr"]), []).append(e)
    xs, ys, pre = [], [], []
    for k, v in by.items():
        v.sort(key=lambda e: e["date"])
        n = len(v) // 3
        if n < 3:
            continue
        early = v[:n]; late = v[n:]
        cut = early[-1]["date"]
        late = [e for e in late if e["date"] > cut]
        if len(late) < 3:
            continue
        xs.append(np.mean([e["re"] for e in early])); ys.append(np.mean([e["re"] for e in late]))
        pre.append(np.mean([e["pre5"] for e in late if e["pre5"] is not None]) if any(e["pre5"] is not None for e in late) else np.nan)
    if len(xs) < 30:
        return None
    rho = t.spearman(xs, ys)
    tt = t.tcorr(rho, len(xs))
    add("pead", "Early reporters' reaction -> later reporters' reaction (same industry)", "Spearman rho", rho, tt, len(xs))
    b, tb, r2, n = t.nw_slope(np.array(ys), np.array(xs), 0)
    return dict(n=len(xs), rho=round(rho, 3), t=round(tt, 2), slope=round(b, 3), points=[[round(a * 100, 2), round(c * 100, 2)] for a, c in zip(xs, ys)][:400])


def main():
    t.index_canon(); t.panel()
    E = events()
    Q = {}
    for name, key in (("Days 2-5", "d5"), ("Days 2-20", "d20"), ("Days 2-60", "d60"), ("Days 2-120", "d120")):
        r = spread(E, key)
        if r:
            Q[name] = r
            add("pead", f"Results reaction Q5 minus Q1, {name.lower()}", "% spread", r["spread"], r["t"], r["quarters"])
    qm = []
    for qn in range(1, 6):
        v = [e for e in E if e["qn"] == qn]
        qm.append(dict(q=qn, n=len(v), reaction=round(float(np.mean([e["re"] for e in v])) * 100, 2),
                       **{k: round(float(np.mean([e[k] for e in v if e[k] is not None])) * 100, 2) for k in ("pre20", "d5", "d20", "d60", "d120")},
                       hit60=round(float(np.mean([e["d60"] > 0 for e in v if e["d60"] is not None])) * 100, 0)))
    G = []
    def grp(label, cond, family):
        r = spread(E, "d60", cond)
        if r:
            r.update(label=label, family=family); G.append(r)
            add("pead", f"PEAD Q5-Q1 within: {family} = {label}", "% days 2-60", r["spread"], r["t"], r["quarters"])
    for i, lab in ((1, "Smallest third (by traded value)"), (2, "Middle third"), (3, "Largest third")):
        grp(lab, lambda e, i=i: e.get("size3") == i, "Size")
    for i, lab in ((1, "Low reaction-day volume"), (2, "Middle"), (3, "High reaction-day volume")):
        grp(lab, lambda e, i=i: e.get("vol3") == i, "Reaction-day volume")
    for i, lab in ((1, "Low delivery share"), (2, "Middle"), (3, "High delivery share")):
        grp(lab, lambda e, i=i: e.get("dp3") == i, "Reaction-day delivery")
    for i, lab in ((1, "Fell most before results"), (2, "Middle"), (3, "Rose most before results")):
        grp(lab, lambda e, i=i: e.get("pre3") == i, "Pre-results 20-day run-up")
    for i, lab in ((1, "Early reporters"), (2, "Middle of season"), (3, "Late reporters")):
        grp(lab, lambda e, i=i: e.get("timing3") == i, "Reporting timing")
    grp("Gap and go (intraday same sign as gap)", lambda e: e["gap0"] is not None and e["intra0"] is not None and e["gap0"] * e["intra0"] > 0, "Day-0 shape")
    grp("Gap and fade (intraday reverses gap)", lambda e: e["gap0"] is not None and e["intra0"] is not None and e["gap0"] * e["intra0"] < 0, "Day-0 shape")
    vs = sorted(e["vix"] for e in E if e["vix"])
    if vs:
        lo, hi = np.quantile(vs, [1 / 3, 2 / 3])
        grp(f"India VIX below {lo:.1f}", lambda e: e["vix"] and e["vix"] <= lo, "Volatility regime")
        grp(f"India VIX above {hi:.1f}", lambda e: e["vix"] and e["vix"] > hi, "Volatility regime")
    for y in sorted({e["qtr"][:4] for e in E}):
        r = spread(E, "d60", lambda e, y=y: e["qtr"][:4] == y, min_q=3)
        if r:
            r.update(label=y, family="Year"); G.append(r)
    IND = []
    for ind in sorted({e["industry"] for e in E if e.get("industry")}):
        v = [e for e in E if e.get("industry") == ind and e["d60"] is not None]
        if len(v) < 80:
            continue
        top = [e["d60"] for e in v if e["qn"] == 5]; bot = [e["d60"] for e in v if e["qn"] == 1]
        if len(top) >= 10 and len(bot) >= 10:
            dm = np.mean(top) - np.mean(bot); se = math.sqrt(np.var(top) / len(top) + np.var(bot) / len(bot))
            IND.append(dict(industry=ind, n=len(v), spread=round(dm * 100, 2), t=round(dm / se, 2), abs_move=round(float(np.mean([abs(e["re"]) for e in v])) * 100, 2)))
            add("pead", f"PEAD Q5-Q1 in {ind}", "% days 2-60 (pooled)", dm * 100, dm / se, len(v))
    IND.sort(key=lambda r: -r["spread"])
    # streaks: two consecutive top- (bottom-) quintile reactions
    last = {}
    st_up, st_dn, one_up, one_dn = [], [], [], []
    for e in sorted(E, key=lambda e: e["date"]):
        pv = last.get(e["symbol"])
        if e["d60"] is not None:
            if e["qn"] == 5:
                (st_up if pv == 5 else one_up).append(e["d60"])
            if e["qn"] == 1:
                (st_dn if pv == 1 else one_dn).append(e["d60"])
        last[e["symbol"]] = e["qn"]
    streak = dict(up2=[round(float(np.mean(st_up)) * 100, 2), len(st_up)] if st_up else None, up1=[round(float(np.mean(one_up)) * 100, 2), len(one_up)],
                  dn2=[round(float(np.mean(st_dn)) * 100, 2), len(st_dn)] if st_dn else None, dn1=[round(float(np.mean(one_dn)) * 100, 2), len(one_dn)])
    # earnings-announcement premium: abnormal return days -5..-1 (all results) vs an average 5-day window
    pre5 = [e["pre5"] for e in E if e["pre5"] is not None]
    m5, t5 = nw_mean(pre5, 0)
    add("pead", "Pre-results drift, days -5 to -1 (all results)", "% abnormal", m5 * 100, t5, len(pre5))
    absr = [abs(e["re"]) for e in E]
    typical = con.execute(f"select avg(abs(ar)) * 2 from pe where {t.ELIG}").fetchone()[0]
    S = strategy(E)
    IT = info_transfer(E)
    P = paths(E)
    # live list
    lastk = con.execute("select max(k) from p").fetchone()[0]
    maxd = con.execute("select max(date) from p").fetchone()[0]
    recent = [e for e in E if (maxd - e["date"]).days <= 90 and e["qn"] in (1, 5)]
    lv = []
    for e in recent:
        so_far = con.execute("select max_by(cs, k) from p where symbol = ? ", [e["symbol"]]).fetchone()[0]
        base = con.execute("select cs from p where symbol = ? and k = ?", [e["symbol"], e["k"] + 1]).fetchone()
        # simple % (not log) for display: exp(log abnormal return) - 1
        lv.append([e["symbol"], str(e["date"]), e.get("industry") or "", e["qn"], round(math.expm1(e["re"]) * 100, 2), None if not base else round(math.expm1(so_far - base[0]) * 100, 2)])
    lv.sort(key=lambda r: (r[3], -abs(r[4])))
    # save events table
    os.makedirs(os.path.join(WH, "pead_events"), exist_ok=True)
    cols = ["symbol", "date", "qtr", "industry", "re", "qn", "pre20", "pre5", "d5", "d20", "d60", "d120", "vx", "dp", "gap0", "intra0", "vix"]
    pq.write_table(pa.table({c: [e.get(c) for e in E] for c in cols}), os.path.join(WH, "pead_events", "all.parquet"), compression="zstd")
    t.bh()
    J = dict(as_of=str(maxd), events=len(E), quarters=len({e["qtr"] for e in E}), first=min(e["qtr"] for e in E), last=max(e["qtr"] for e in E),
             horizons=Q, quintiles=qm, groups=G, industries=IND, streaks=streak, pre5=dict(mean=round(m5 * 100, 3), t=round(t5, 2), n=len(pre5)),
             abs_reaction=round(float(np.mean(absr)) * 100, 2), typical_2day=round(typical * 100, 2), strategy=S, transfer=IT, paths=P,
             live=dict(as_of=str(maxd), rows=lv[:60]), tests=[r for r in t.RESULTS], method=__doc__.strip())
    json.dump(J, open(os.path.join(ROOT, "site", "db", "pead.json"), "w"), default=str, separators=(",", ":"))
    print("pead.json", os.path.getsize(os.path.join(ROOT, "site", "db", "pead.json")) // 1024, "KB; tests", len(t.RESULTS), "survive", sum(r["fdr_pass"] for r in t.RESULTS))


if __name__ == "__main__":
    main()
