#!/usr/bin/env python3
"""Derived analytics from the warehouse -> site/db/*.json (small, browser-friendly).

Everything here is arithmetic on exchange / official data. Each output names its warehouse tables.
Usage: python derive.py [derivs longrun bse monsoon prices micro alt catalog]
"""
import datetime as dt, json, math, os, sys
from collections import defaultdict
import duckdb
from common import WH, ROOT

OUT = os.path.join(ROOT, "site", "db"); os.makedirs(OUT, exist_ok=True)
con = duckdb.connect()
T = lambda name: f"read_parquet('{WH}/{name}/*.parquet', union_by_name=true)"
NOW = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def save(name, obj):
    obj["generated_at"] = NOW
    p = os.path.join(OUT, name)
    json.dump(obj, open(p, "w"), separators=(",", ":"), ensure_ascii=False, default=str)
    print(name, os.path.getsize(p) // 1024, "KB", flush=True)


def r(x, d=2):
    return None if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))) else round(x, d)


# ---------------------------------------------------------------- derivatives
def derivs():
    fo = T("nse_fo")
    last = con.execute(f"select max(date) from {fo}").fetchone()[0]
    prev = con.execute(f"select max(date) from {fo} where date < ?", [last]).fetchone()[0]
    # daily PCR for index options (all expiries) and index futures OI
    pcr = con.execute(f"""select date, symbol, sum(case when option_type='PE' then oi end)/nullif(sum(case when option_type='CE' then oi end),0) pcr,
                          sum(case when option_type='CE' then oi end) call_oi, sum(case when option_type='PE' then oi end) put_oi
                          from {fo} where instrument='IDO' group by 1,2 order by 1""").fetchall()
    pser = defaultdict(list)
    for d, s, p, c, pu in pcr:
        pser[s].append([str(d), r(p, 3), c, pu])
    # stock & index futures: aggregate OI over expiries; near-month price
    fut = con.execute(f"""with f as (select date, symbol, instrument, expiry, close, oi, underlying,
                               row_number() over (partition by date, symbol order by expiry) rn from {fo} where instrument in ('STF','IDF'))
                          select a.symbol, a.instrument, a.close, b.close, a.underlying, s1.oi, s0.oi
                          from f a join f b on a.symbol=b.symbol and a.expiry=b.expiry and b.date=? and b.rn<=2
                          join (select symbol, sum(oi) oi from {fo} where date=? and instrument in ('STF','IDF') group by 1) s1 on s1.symbol=a.symbol
                          join (select symbol, sum(oi) oi from {fo} where date=? and instrument in ('STF','IDF') group by 1) s0 on s0.symbol=a.symbol
                          where a.date=? and a.rn=1""", [prev, last, prev, last]).fetchall()
    rows = []
    for sym, ins, c1, c0, und, oi1, oi0 in fut:
        pc = (c1 / c0 - 1) * 100 if c0 else None
        oc = (oi1 / oi0 - 1) * 100 if oi0 else None
        if pc is None or oc is None:
            continue
        cls = ("Long build-up" if pc > 0 and oc > 0 else "Short build-up" if pc < 0 and oc > 0 else "Short covering" if pc > 0 and oc < 0 else "Long unwinding" if pc < 0 and oc < 0 else "Neutral")
        rows.append([sym, "Index" if ins == "IDF" else "Stock", r(c1), r(pc), r(oi1, 0), r(oc), cls, r(und)])
    # options chain stats for nearest expiry
    opt = con.execute(f"""with o as (select symbol, expiry, strike, option_type, oi, oi_change, underlying, dense_rank() over (partition by symbol order by expiry) er
                          from {fo} where date=? and instrument in ('IDO','STO'))
                          select symbol, expiry, strike, option_type, oi, oi_change, underlying from o where er=1""", [last]).fetchall()
    chains = defaultdict(list)
    for s, e, k, t, oi, doi, u in opt:
        chains[s].append((k, t, oi or 0, doi or 0, u, e))
    chain_rows, chain_detail = [], {}
    for s, ch in chains.items():
        calls = {k: oi for k, t, oi, *_ in ch if t == "CE"}
        puts = {k: oi for k, t, oi, *_ in ch if t == "PE"}
        if not calls or not puts:
            continue
        strikes = sorted(set(calls) | set(puts))
        pain = min(strikes, key=lambda S: sum(oi * max(0, S - k) for k, oi in calls.items()) + sum(oi * max(0, k - S) for k, oi in puts.items()))
        ce_max = max(calls, key=calls.get); pe_max = max(puts, key=puts.get)
        u = ch[0][4]; exp = ch[0][5]
        tc, tp = sum(calls.values()), sum(puts.values())
        chain_rows.append([s, exp, r(u), r(tp / tc if tc else None, 3), r(ce_max), r(pe_max), r(pain), tc, tp])
        if s in ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50") or tc + tp > 2e6:
            near = sorted(strikes, key=lambda k: abs(k - (u or k)))[:30]
            chain_detail[s] = dict(expiry=exp, underlying=r(u), rows=sorted([[k, calls.get(k, 0), puts.get(k, 0)] for k in near]))
    # MWPL and ban
    mw = T("nse_mwpl")
    mlast = con.execute(f"select max(date) from {mw}").fetchone()[0]
    mrows = con.execute(f"select symbol, name, mwpl, fut_eq_oi, fut_eq_oi/nullif(mwpl,0)*100, limit_next_day from {mw} where date=? order by 5 desc", [mlast]).fetchall()
    ban = con.execute(f"select symbol, count(distinct date) d, max(date) last from {T('nse_ban')} group by 1 order by 2 desc").fetchall()
    ban_daily = con.execute(f"select date, count(*) from {T('nse_ban')} group by 1 order by 1").fetchall()
    pv = con.execute(f"""select date, participant, opt_idx_call_long - opt_idx_call_short, opt_idx_put_long - opt_idx_put_short, fut_idx_long - fut_idx_short
                         from {T('nse_pvol')} order by 1""").fetchall()
    tot = con.execute(f"select count(*), count(distinct date), count(distinct symbol) from {fo}").fetchone()
    save("derivs.json", dict(source="NSE F&O bhavcopy (UDiFF), combined OI / MWPL, F&O ban list, participant-wise volume — NSE public archives",
                             tables=["nse_fo", "nse_mwpl", "nse_ban", "nse_pvol"], last_date=str(last), prev_date=str(prev), fo_rows=tot[0], sessions=tot[1], underlyings=tot[2],
                             pcr_series={k: v for k, v in pser.items()},
                             buildup=dict(cols=["symbol", "type", "fut_close", "price_chg_pct", "fut_oi", "oi_chg_pct", "class", "underlying"], rows=rows),
                             chains=dict(cols=["symbol", "expiry", "underlying", "pcr", "max_call_oi_strike", "max_put_oi_strike", "max_pain", "call_oi", "put_oi"], rows=chain_rows),
                             chain_detail=chain_detail,
                             mwpl=dict(date=str(mlast), cols=["symbol", "name", "mwpl", "fut_eq_oi", "util_pct", "status"], rows=[[a, b, c, d, r(e, 1), f_] for a, b, c, d, e, f_ in mrows]),
                             ban=dict(cols=["symbol", "days_in_ban", "last_in_ban"], rows=[[a, b, str(c)] for a, b, c in ban], daily=[[str(a), b] for a, b in ban_daily]),
                             participant_volume=dict(cols=["date", "participant", "net_idx_call_contracts", "net_idx_put_contracts", "net_idx_fut_contracts"], rows=[[str(a), b, c, d, e] for a, b, c, d, e in pv])))




# ---------------------------------------------------------------- monsoon (IMD grid)
def imd_class(dep):
    if dep is None:
        return None
    return "Large excess" if dep >= 60 else "Excess" if dep >= 20 else "Normal" if dep > -20 else "Deficient" if dep > -60 else "Large deficient"


def monsoon():
    ind = f"read_parquet('{WH}/imd_rain_india_parts/*.parquet')"
    st = T("imd_rain_state")
    yrs = con.execute(f"select year(date) y, sum(rain_mm) jjas from {ind} where month(date) between 6 and 9 group by 1 order by 1").fetchall()
    ann = dict(con.execute(f"select year(date), sum(rain_mm) from {ind} group by 1").fetchall())
    normal = sum(v for y, v in yrs if 1991 <= y <= 2020) / 30
    last_y = max(y for y, _ in yrs)
    india = [[y, r(v, 1), r((v / normal - 1) * 100, 1), r(ann.get(y), 1)] for y, v in yrs]
    s_rows = con.execute(f"""with j as (select state, year(date) y, sum(rain_mm) jjas from {st} where month(date) between 6 and 9 group by 1,2)
                             select state, y, jjas, avg(case when y between 1991 and 2020 then jjas end) over (partition by state) normal from j""").fetchall()
    by_state = defaultdict(dict); norm = {}
    for s, y, v, n in s_rows:
        by_state[s][y] = v; norm[s] = n
    states = []
    for s, ys in by_state.items():
        v = ys.get(last_y); n = norm[s]
        dep = (v / n - 1) * 100 if v is not None and n else None
        states.append([s, r(v, 1), r(n, 1), r(dep, 1), imd_class(dep)])
    states.sort(key=lambda x: -(x[3] if x[3] is not None else -999))
    # cumulative season curve, last year vs 1991-2020 daily climatology
    clim = con.execute(f"""select dayofyear(date) doy, avg(rain_mm) from {ind} where year(date) between 1991 and 2020 and month(date) between 6 and 9 group by 1 order by 1""").fetchall()
    cur = con.execute(f"select date, rain_mm from {ind} where year(date)=? and month(date) between 6 and 9 order by 1", [last_y]).fetchall()
    cum_n, cum_c, a, b = [], [], 0, 0
    cl = dict(clim)
    for d, v in cur:
        a += v; b += cl.get(d.timetuple().tm_yday, 0)
        cum_c.append(r(a, 1)); cum_n.append(r(b, 1))
    grid_rows = con.execute(f"select count(*) from {T('imd_rain_grid')}").fetchone()[0]
    heat = {s: [r(ys.get(y), 0) for y in range(last_y - 9, last_y + 1)] for s, ys in by_state.items()}
    save("monsoon.json", dict(source="IMD Pune 0.25° daily gridded rainfall (Pai et al., 2014); state means use Natural Earth admin-1 boundaries; normal = 1991-2020 mean of the same grid",
                              tables=["imd_rain_grid", "imd_rain_state", "imd_rain_india_parts"], grid_rows=grid_rows, years=[yrs[0][0], last_y], last_year=last_y, normal_jjas=r(normal, 1),
                              india=dict(cols=["year", "jjas_mm", "departure_pct", "annual_mm"], rows=india),
                              states=dict(cols=["state", "jjas_mm", "normal_mm", "departure_pct", "imd_class"], rows=states),
                              season=dict(dates=[str(d) for d, _ in cur], cum_actual=cum_c, cum_normal=cum_n),
                              state_decade=dict(years=list(range(last_y - 9, last_y + 1)), rows=[[s] + v for s, v in sorted(heat.items())])))



def exists(t):
    return os.path.isdir(os.path.join(WH, t)) and any(x.endswith(".parquet") for x in os.listdir(os.path.join(WH, t)))


# ---------------------------------------------------------------- BSE universe
def bse():
    b = T("bse_equity")
    last = con.execute(f"select max(date) from {b}").fetchone()[0]
    rows = con.execute(f"""with x as (select code, symbol, "group" g, isin, name, date, close, value from {b} where "group" in ('A','B','T','X','XT','M','MT','Z','ZP','P','MS','R','W','E','F','G'))
        , l as (select * from x where date=?)
        , y as (select code, arg_min(close, date) c0 from x where date >= ?::date - 365 group by 1)
        , m as (select code, arg_min(close, date) c1 from x where date >= ?::date - 30 group by 1)
        , v as (select code, avg(value) av from x where date >= ?::date - 30 group by 1)
        select l.code, l.symbol, l.name, l.g, l.isin, l.close, (l.close/y.c0-1)*100, (l.close/m.c1-1)*100, v.av/1e7
        from l left join y using(code) left join m using(code) left join v using(code)""", [last, last, last, last]).fetchall()
    nse_isins = set()
    if exists("nse_equity"):
        nse_isins = {i for (i,) in con.execute(f"select distinct isin from {T('nse_equity')} where date >= ?::date - 30", [last]).fetchall()}
    out = [[c, s, n[:50], g, r(cl), r(y_), r(m_), r(v_, 3), 0 if isin in nse_isins else 1] for c, s, n, g, isin, cl, y_, m_, v_ in rows]
    groups = con.execute(f"""select "group", count(distinct code), sum(value)/1e7 from {b} where date=? group by 1 order by 3 desc""", [last]).fetchall()
    tot = con.execute(f"select count(*), count(distinct date), count(distinct code) from {b}").fetchone()
    save("bse.json", dict(source="BSE CM bhavcopy (UDiFF), bseindia.com public download", tables=["bse_equity"], last_date=str(last), rows_total=tot[0], sessions=tot[1], securities=tot[2],
                          groups=[[g, n, r(v, 1)] for g, n, v in groups], nse_isins_known=bool(nse_isins),
                          cols=["code", "symbol", "name", "group", "close", "r1y", "r1m", "adv30_cr", "bse_only"], rows=out))


# ---------------------------------------------------------------- micro & macro tables
def micro():
    out = {}
    if exists("cpi_items"):
        c = T("cpi_items")
        lm = con.execute(f"select max(month) from {c}").fetchone()[0]
        months = [m for (m,) in con.execute(f"select distinct month from {c} order by 1 desc limit 13").fetchall()][::-1]
        it = con.execute(f"select item, month, inflation, index from {c} where month in ({','.join('?' * len(months))})", months).fetchall()
        d = defaultdict(dict)
        for i, m, inf, idx in it:
            d[i][m] = inf
        out["cpi_items"] = dict(months=months, rows=sorted([[i] + [r(v.get(m), 1) for m in months] for i, v in d.items()], key=lambda x: -(x[-1] if x[-1] is not None else -999)),
                                total_rows=con.execute(f"select count(*) from {c}").fetchone()[0], items=len(d), source="MoSPI CPI item index API (base 2012), All India")
    if exists("wpi_items"):
        w = T("wpi_items")
        lm = con.execute(f"select max(month) from {w}").fetchone()[0]
        rows = con.execute(f"""with l as (select * from {w} where month=? and item<>''), p as (select * from {w} where month = strftime(strptime(?, '%Y-%m') - interval 12 month, '%Y-%m') and item<>'')
                               select l.majorgroup, l."group", l.item, l.index, (l.index/p.index-1)*100 from l left join p using(majorgroup, "group", subgroup, sub_subgroup, item)""", [lm, lm]).fetchall()
        out["wpi_items"] = dict(month=lm, rows=sorted([[a, b, c, r(d_), r(e, 1)] for a, b, c, d_, e in rows], key=lambda x: -(x[4] if x[4] is not None else -999)),
                                total_rows=con.execute(f"select count(*) from {w}").fetchone()[0], source="MoSPI WPI API (base 2011-12), item level")
    if exists("nfhs6_states"):
        n = T("nfhs6_states")
        keys = [18, 35, 44, 69, 70, 72, 76, 14, 15, 7, 8, 12]
        rows = con.execute(f"select geography, indicator_no, indicator, total, nfhs5_total, flag from {n} where indicator_no in ({','.join(map(str, keys))})").fetchall()
        labels = {}
        g = defaultdict(dict)
        for geo, no, ind, t, t5, fl in rows:
            g[geo][no] = (t, t5); labels[no] = ind
        out["nfhs_states"] = dict(indicators=[[k, labels.get(k)] for k in keys], rows=[[geo] + [r((v.get(k) or (None, None))[0], 1) for k in keys] for geo, v in sorted(g.items())],
                                  nfhs5=[[geo] + [r((v.get(k) or (None, None))[1], 1) for k in keys] for geo, v in sorted(g.items())],
                                  total_rows=con.execute(f"select count(*) from {n}").fetchone()[0], source="IIPS NFHS-6 (2023-24) India and State/UT fact sheets (May 2026)")
    if exists("mospi_plfs"):
        p = T("mospi_plfs")
        cols = [c for (c,) in con.execute(f"select column_name from (describe select * from {p})").fetchall()]
        q = f"""select state, indicator, value, year from {p} where frequency='Annually' and gender='person' and sector='rural + urban' and "AgeGroup"='15 years and above'
               and coalesce(weekly_status, 'CWS') in ('CWS','cws') and year = (select max(year) from {p} where frequency='Annually')""" if "weekly_status" in cols else None
        try:
            rows = con.execute(q).fetchall() if q else []
        except Exception:
            rows = []
        d = defaultdict(dict); yr = None
        for st, ind, v, y in rows:
            d[st][ind.split(" (")[0]] = v; yr = y
        inds = sorted({k for v in d.values() for k in v})
        out["plfs_states"] = dict(year=yr, indicators=inds, rows=[[s] + [r(v.get(i), 1) for i in inds] for s, v in sorted(d.items())],
                                  total_rows=con.execute(f"select count(*) from {p}").fetchone()[0], source="MoSPI PLFS API, annual, persons 15+, rural+urban, current weekly status")
    if exists("mospi_asi"):
        a = T("mospi_asi")
        ly = con.execute(f"select max(year) from {a}").fetchone()[0]
        inds = [i for (i,) in con.execute(f"select distinct indicator from {a} where year=?", [ly]).fetchall()]
        pick = [i for i in inds if any(k in i for k in ("Number of Factories", "Total Persons Engaged", "Gross Value Added", "Total Output", "Wages"))][:5]
        rows = con.execute(f"select nic_description, indicator, sum(value) from {a} where year=? and state='All India' and indicator in ({','.join('?' * len(pick))}) group by 1,2", [ly] + pick).fetchall()
        d = defaultdict(dict)
        for nic, ind, v in rows:
            d[nic][ind] = v
        srows = con.execute(f"select state, indicator, sum(value) from {a} where year=? and state<>'All India' and indicator in ({','.join('?' * len(pick))}) group by 1,2", [ly] + pick).fetchall()
        sd = defaultdict(dict)
        for st, ind, v in srows:
            sd[st][ind] = v
        out["asi"] = dict(year=ly, indicators=pick, by_industry=[[k] + [r(v.get(i), 0) for i in pick] for k, v in d.items()], by_state=[[k] + [r(v.get(i), 0) for i in pick] for k, v in sd.items()],
                          total_rows=con.execute(f"select count(*) from {a}").fetchone()[0], source="MoSPI Annual Survey of Industries API, NIC-2008 2-digit, combined sector")
    if exists("mospi_nas"):
        nn = T("mospi_nas")
        out["nas_rows"] = con.execute(f"select count(*) from {nn}").fetchone()[0]
    save("micro.json", out)


def wbank():
    w, m = T("wb_india"), T("wb_meta")
    rows = con.execute(f"""select i.indicator_code, i.indicator, m.source_org, max(year), arg_max(value, year), count(*),
                           list(value order by year), list(year order by year) from {w} i left join {m} m using(indicator_code) group by 1,2,3""").fetchall()
    out = [[c, n, (o or "")[:120], y, v, k, [r(x, 4) for x in vals[-30:]], ys[-30:][0] if ys else None] for c, n, o, y, v, k, vals, ys in rows]
    save("wb.json", dict(source="World Bank WDI bulk download for India (api.worldbank.org/v2/country/IND?downloadformat=csv)", tables=["wb_india", "wb_meta"],
                         indicators=len(out), datapoints=sum(x[5] for x in out), cols=["code", "indicator", "source_org", "latest_year", "latest_value", "years", "last30", "first_of_last30"], rows=out))


def alt2():
    out = {}
    if exists("app_charts"):
        a = T("app_charts")
        ld = con.execute(f"select max(date) from {a}").fetchone()[0]
        rows = con.execute(f"select chart, genre, rank, app, developer, category from {a} where date=? order by chart, genre, rank", [ld]).fetchall()
        out["apps"] = dict(date=str(ld), rows=[list(x) for x in rows], source="Apple iTunes RSS (India storefront): top free and top grossing iPhone apps by genre")
    if exists("wiki_map") and exists("wiki_views"):
        mp = T("wiki_map"); v = T("wiki_views")
        rows = con.execute(f"""with s as (select isin, date, views from {v}), e as (select max(date) d from s),
               b as (select isin, avg(views) mu, stddev_pop(views) sd from s, e where date between e.d - 372 and e.d - 7 group by 1),
               w as (select isin, avg(views) w7 from s, e where date > e.d - 7 group by 1)
               select m.nse_symbol, m.company, m.article, m.evidence, round(w.w7), round(b.mu), (w.w7-b.mu)/nullif(b.sd,0)
               from {mp} m join b using(isin) join w using(isin) order by 7 desc nulls last""").fetchall()
        out["attention"] = dict(cols=["nse_symbol", "company", "article", "evidence", "avg_7d", "avg_1y", "z"], rows=[[a, b, c, d, e, f_, r(g)] for a, b, c, d, e, f_, g in rows],
                                total_rows=con.execute(f"select count(*) from {v}").fetchone()[0], source="Wikimedia pageviews; article mapping verified via Wikidata (P414/P249 tickers, P946 ISIN) + name check")
    save("alt2.json", out)


# ---------------------------------------------------------------- warehouse data dictionary
SOURCES = {
    "semis_trade": ("UN Comtrade: India's semiconductor supply-chain trade by HS6 and partner, annual", 'https://comtradeplus.un.org/'),
    "sat_obs": ('Sentinel-2 site monitors: monthly water, roof, dark, panel and vegetation measures for 32 sites', 'https://earth-search.aws.element84.com/v1'),
    "sat_fires": ('NASA FIRMS VIIRS active fires over India, accumulated daily', 'https://firms.modaps.eosdis.nasa.gov/active_fire/'),
    "sat_urban_cells": ('Sentinel-2 1-km growth grid: new roof-like surface since 2019 for eight metros', 'https://earth-search.aws.element84.com/v1'),
    "cwc_reservoirs": ('Central Water Commission weekly live storage, 166 reservoirs', 'https://rsms.cwc.gov.in/'),
    "gdelt_in": ('GDELT events located in India (CAMEO-coded from news, with source URL)', 'https://www.gdeltproject.org/data.html'),
    "events_daily": ('Daily feature table: protests, strikes, blockades, violence, hazards, fires, Nifty returns', 'derived'),
    "dgca_share": ('DGCA monthly domestic airline passengers and market share', 'https://www.dgca.gov.in/digigov-portal/'),
    "dgca_cancel": ('DGCA monthly cancellation rate by airline', 'https://www.dgca.gov.in/digigov-portal/'),
    "dgca_otp_airline": ('DGCA on-time performance by airline', 'https://www.dgca.gov.in/digigov-portal/'),
    "dgca_otp_airport": ('DGCA on-time performance at ten metro airports', 'https://www.dgca.gov.in/digigov-portal/'),
    "opensky_snap": ('OpenSky live aircraft state vectors over India, one snapshot per run', 'https://opensky-network.org/'),
    "usgs_quakes": ('USGS earthquakes M3.5+, India and neighbourhood, since 2019', 'https://earthquake.usgs.gov/fdsnws/event/1/'),
    "gdacs_in": ('GDACS disaster alerts for India', 'https://www.gdacs.org/'),
    "nse_deals": ('NSE bulk and block deals, accumulated daily', 'https://nsearchives.nseindia.com/content/equities/bulk.csv'),
    "agmark": ('Agmarknet daily mandi prices via data.gov.in', 'https://www.data.gov.in/'),
    "cga_accounts": ('Controller General of Accounts monthly union accounts and subsidies (reconciled)', 'https://cga.nic.in/'),
    "fda_approvals": ('US FDA drug approvals (ANDA/NDA) for Indian pharma, mapped to NSE symbols', 'https://open.fda.gov/apis/drug/drugsfda/'),
    "fda_recalls": ('US FDA enforcement (recall) reports for Indian pharma', 'https://open.fda.gov/apis/drug/enforcement/'),
    "ct_trials": ('ClinicalTrials.gov trials led by Indian pharma companies', 'https://clinicaltrials.gov/data-api/api'),
    "ct_india_year": ('ClinicalTrials.gov trials with an Indian site, by start year and phase', 'https://clinicaltrials.gov/data-api/api'),
    "sec_facts": ('SEC EDGAR XBRL annual facts for India-headquartered SEC filers', 'https://www.sec.gov/edgar/sec-api-documentation'),
    "nasa_power": ('NASA POWER daily max/min temperature and rain, 12 cities', 'https://power.larc.nasa.gov/'),
    "wb_pinksheet": ('World Bank Pink Sheet monthly commodity prices', 'https://www.worldbank.org/en/research/commodity-markets'),
    "quant_factor_returns": ('Factor portfolios on NSE top-500: momentum, low-vol, reversal, monthly quintile returns', 'derived'),
    "quant_signals_latest": ('Latest factor signals for the NSE top-500 universe', 'derived'),
    "nse_poi": ('NSE participant-wise open interest (FII, DII, Pro, Client), daily since 2019', 'https://nsearchives.nseindia.com/content/nsccl/'),
    "nse_pvol_hist": ('NSE participant-wise volume, 2019 to mid-2025', 'https://nsearchives.nseindia.com/content/nsccl/'),
    "nse_fii_stats": ('NSE FII derivative statistics (buy/sell value, OI by product), daily since 2019', 'https://nsearchives.nseindia.com/content/fo/'),
    "nse_delivery": ('NSE security-wise delivery position, daily since 2016', 'https://nsearchives.nseindia.com/archives/equities/mto/'),
    "nse_band_hits": ('NSE circuit-band hits (upper/lower), daily since 2019', 'https://nsearchives.nseindia.com/archives/equities/bhavcopy/pr/'),
    "nse_52w": ('NSE 52-week highs and lows, daily since 2019', 'https://nsearchives.nseindia.com/archives/equities/bhavcopy/pr/'),
    "nse_mcap": ('NSE market capitalisation and issue size per security, daily', 'https://nsearchives.nseindia.com/archives/equities/bhavcopy/pr/'),
    "nse_announcements": ('NSE corporate announcements with symbol and category, daily since 2019', 'https://nsearchives.nseindia.com/archives/equities/bhavcopy/pr/'),
    "modis_ndvi_grid": ("NASA MODIS 16-day NDVI at IMD's 0.25-degree India grid", 'https://planetarycomputer.microsoft.com/dataset/modis-13A1-061'),
    "modis_ndvi_state": ('NASA MODIS NDVI, state means', 'https://planetarycomputer.microsoft.com/dataset/modis-13A1-061'),
    "modis_lst_grid": ("NASA MODIS 8-day daytime land-surface temperature at IMD's India grid", 'https://planetarycomputer.microsoft.com/dataset/modis-11A2-061'),
    "modis_lst_state": ('NASA MODIS land-surface temperature, state means', 'https://planetarycomputer.microsoft.com/dataset/modis-11A2-061'),
    "landsat_thermal": ('Landsat 8/9 surface-temperature heat signatures at 11 steel and power plants', 'https://planetarycomputer.microsoft.com/dataset/landsat-c2-l2'),
    "portwatch_ports": ('IMF PortWatch daily port calls and import/export volume estimates, Indian ports', 'https://portwatch.imf.org/'),
    "portwatch_chokepoints": ('IMF PortWatch daily transits through 28 global chokepoints', 'https://portwatch.imf.org/'),
    "comtrade_monthly": ('UN Comtrade monthly trade by HS chapter: India exports/imports, US imports from India', 'https://comtradeplus.un.org/'),
    "amfi_monthly": ('AMFI monthly report: folios, flows and AUM by fund category', 'https://www.amfiindia.com/research-information/amfi-monthly'),
    "amfi_nav": ('AMFI daily NAV of every mutual fund scheme since 2013', 'https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx'),
    "amfi_schemes": ('AMFI scheme master (code, name, ISIN, AMC, category)', 'https://portal.amfiindia.com/'),
    "bis_india": ('BIS India property prices, credit, debt service, policy rate, exchange rates', 'https://data.bis.org/'),
    "tranco_ranks": ("Tranco research web-rank history for listed companies' domains", 'https://tranco-list.eu/'),
    "nasa_re_resource": ('NASA POWER daily solar irradiance and 50 m wind at renewable zones', 'https://power.larc.nasa.gov/'),
    "oecd_cli": ('OECD composite leading indicator and confidence: India and major partners', 'https://sdmx.oecd.org/'),
    "fao_food_prices": ('FAO Food Price Index and sub-indices, monthly since 1990', 'https://www.fao.org/worldfoodsituation/foodpricesindex/'),
    "nse_equity": ("NSE CM bhavcopy, every security and series, daily", "https://nsearchives.nseindia.com/content/historical/EQUITIES/ and /content/cm/"),
    "nse_indices": ("NSE all-indices close with P/E, P/B, dividend yield, daily", "https://nsearchives.nseindia.com/content/indices/"),
    "nse_fo": ("NSE F&O bhavcopy (UDiFF): every futures and options contract, daily", "https://nsearchives.nseindia.com/content/fo/"),
    "nse_mwpl": ("NSE combined open interest vs market-wide position limit, daily", "https://nsearchives.nseindia.com/archives/nsccl/mwpl/"),
    "nse_pvol": ("NSE participant-wise derivatives trading volume, daily", "https://nsearchives.nseindia.com/content/nsccl/"),
    "nse_ca_inferred": ("Splits/bonuses inferred from NSE closing-price discontinuities at standard ratios (for return adjustment; auditable)", "https://nsearchives.nseindia.com/content/historical/EQUITIES/"),
    "nse_ban": ("NSE F&O securities in ban period, daily", "https://nsearchives.nseindia.com/archives/fo/sec_ban/"),
    "bse_equity": ("BSE CM bhavcopy (UDiFF), every BSE security, daily", "https://www.bseindia.com/download/BhavCopy/Equity/"),
    "imd_rain_grid": ("IMD 0.25° daily gridded rainfall, every land cell (Pai et al. 2014)", "https://imdpune.gov.in/cmpg/Griddata/Rainfall_25_Bin.html"),
    "imd_rain_state": ("IMD gridded rainfall averaged to states (Natural Earth admin-1 boundaries)", "https://imdpune.gov.in/cmpg/Griddata/Rainfall_25_Bin.html"),
    "imd_rain_india_parts": ("IMD gridded rainfall, all-India area-weighted daily mean", "https://imdpune.gov.in/cmpg/Griddata/Rainfall_25_Bin.html"),
    "cpi_items": ("MoSPI CPI item index and inflation, All India, base 2012", "https://api.mospi.gov.in/"),
    "wpi_items": ("MoSPI / OEA WPI item index, base 2011-12", "https://api.mospi.gov.in/"),
    "mospi_plfs": ("MoSPI Periodic Labour Force Survey: all indicators, states, gender, age, sector", "https://api.mospi.gov.in/"),
    "mospi_asi": ("MoSPI Annual Survey of Industries, NIC 2-digit x state, latest five years", "https://api.mospi.gov.in/"),
    "mospi_nas": ("MoSPI National Accounts, all indicators, annual and quarterly", "https://api.mospi.gov.in/"),
    "nfhs6_states": ("NFHS-6 (2023-24) key indicators, India and every State/UT", "https://www.nfhsiips.in/"),
    "wb_india": ("World Bank WDI, every indicator for India, all years", "https://api.worldbank.org/v2/country/IND?downloadformat=csv"),
    "wb_meta": ("World Bank WDI indicator metadata", "https://api.worldbank.org/v2/country/IND?downloadformat=csv"),
    "wiki_map": ("Company → Wikipedia article map verified via Wikidata identifiers + name check", "https://query.wikidata.org/"),
    "wiki_views": ("Daily Wikipedia page views for mapped companies", "https://wikimedia.org/api/rest_v1/"),
    "app_charts": ("Apple App Store India charts by genre (top free, top grossing)", "https://itunes.apple.com/in/rss/"),
    "expansion_orders": ("NSE order-win filings 2019+, tagged to build-out themes (5G, fibre, power, rail, roads, defence...) with stated rupee value and % of market cap", "https://www.nseindia.com/companies-listing/corporate-filings-announcements"),
    "cea_capacity_monthly": ("CEA all-India installed power capacity by source, monthly reports from 2014-03 (MW)", "https://cea.nic.in/reports/dashboardView?headingId=107&subHeadingId=1003&subSubHeadingId=10014&title=Installed%20Capacity&lang=en"),
}


def catalog():
    tabs = []
    total_rows = total_cells = 0
    for t in sorted(os.listdir(WH)):
        if not exists(t):
            continue
        src = T(t)
        cols = con.execute(f"describe select * from {src}").fetchall()
        n = con.execute(f"select count(*) from {src}").fetchone()[0]
        datecol = next((c[0] for c in cols if c[0] in ("date", "month", "year")), None)
        rng = con.execute(f"select min({datecol}), max({datecol}) from {src}").fetchone() if datecol else (None, None)
        sample = con.execute(f"select * from {src} limit 3").fetchall()
        size = sum(os.path.getsize(os.path.join(WH, t, x)) for x in os.listdir(os.path.join(WH, t)))
        desc, url = SOURCES.get(t, ("", ""))
        tabs.append(dict(table=t, description=desc, source=url, rows=n, columns=[[c[0], c[1]] for c in cols], cells=n * len(cols),
                         from_=str(rng[0]) if rng[0] is not None else None, to=str(rng[1]) if rng[1] is not None else None, bytes=size,
                         sample=[[str(v)[:40] if v is not None else None for v in row] for row in sample]))
        total_rows += n; total_cells += n * len(cols)
        print("catalog", t, n, flush=True)
    save("warehouse.json", dict(tables=tabs, total_rows=total_rows, total_cells=total_cells, engine="Parquet (zstd) + DuckDB", path="warehouse/"))



# ---------------------------------------------------------------- long-run, corporate-action-adjusted
def longrun():
    e = T("nse_equity"); ix = T("nse_indices")
    con.execute(f"""create or replace temp table px as
        select date, symbol, open, close, prev_close,
               lag(close) over (partition by symbol order by date) lc,
               lag(date) over (partition by symbol order by date) ld
        from {e} where series='EQ' and close is not null""")
    # The bhavcopy's previous close is NOT adjusted on ex-dates (verified: RELIANCE 28 Oct 2024, NESTLEIND 5 Jan 2024).
    # Infer splits/bonuses from price discontinuities: close/prior close within 3% of a standard ratio AND a fall of >=30%.
    ratios = [1/2, 1/3, 2/3, 1/4, 1/5, 2/5, 1/6, 1/8, 1/10, 1/20, 1/25, 1/50, 1/100]
    rev = [2, 3, 4, 5, 10, 20, 50, 100]
    tol = lambda x: 0.03 if 0.5 <= x <= 1 else 0.06
    # a corporate action shows up at the OPEN (open / prior close sits on the ratio); the close can drift with the day's trading
    def case_for(col):
        down = " ".join(f"when abs(({col}/lc)/{x} - 1) <= {tol(x)} then {x}" for x in ratios)
        up = " ".join(f"when abs(({col}/lc)/{x} - 1) <= 0.03 then {x}" for x in rev)
        return f"case when {col}/lc <= 0.70 then (case {down} else 1 end) when {col}/lc >= 1.8 then (case {up} else 1 end) else 1 end"
    con.execute(f"""create or replace temp table adj as
        select *, case when lc is null or lc = 0 then 1
                       when ({case_for('open')}) <> 1 and abs(close/lc - ({case_for('open')}))/({case_for('open')}) <= 0.25 then ({case_for('open')})
                       else ({case_for('close')}) end f from px""")
    ev = con.execute("select symbol, date, f, lc, close from adj where f <> 1 order by date").fetchall()
    from common import write_parquet as _wp
    _wp("nse_ca_inferred", "all", {"symbol": [e_[0] for e_ in ev], "date": [e_[1] for e_ in ev], "ratio": [e_[2] for e_ in ev], "close_before": [e_[3] for e_ in ev], "close_after": [e_[4] for e_ in ev]})
    print("inferred corporate actions", len(ev), flush=True)
    # backward adjustment: earlier prices x product of later event ratios
    con.execute("""create or replace temp table adj2 as
        select date, symbol, close,
               close * exp(coalesce(sum(ln(f)) over (partition by symbol order by date desc rows between unbounded preceding and 1 preceding), 0)) as ac0
        from adj""")
    con.execute("create or replace temp table ac as select date, symbol, coalesce(ac0, close) ac from adj2")
    last = con.execute("select max(date) from ac").fetchone()[0]
    nifty = dict(con.execute(f"select date, close from {ix} where \"index\"='Nifty 50'").fetchall())
    con.execute("create or replace temp table gaps as select symbol, max(date) gstart from px where ld is not null and date - ld > 30 group by 1")
    rows = con.execute("""with s as (select ac.symbol, list(ac order by date) a, list(date order by date) d from ac left join gaps g using(symbol)
                                     where g.gstart is null or ac.date >= g.gstart group by 1 having count(*) >= 250 and max(date) >= ?::date - 7)
                          select symbol, a, d from s""", [last]).fetchall()
    meta = {}
    import csv
    p500 = os.path.join(ROOT, "data", "sources", "nifty500.csv"); p50 = os.path.join(ROOT, "data", "sources", "nifty50.csv")
    if os.path.exists(p500):
        meta = {x["Symbol"]: x["Industry"] for x in csv.DictReader(open(p500, encoding="utf-8-sig"))}
    n50 = {x["Symbol"] for x in csv.DictReader(open(p50, encoding="utf-8-sig"))} if os.path.exists(p50) else set()
    out = []
    for sym, a, d in rows:
        pos = {dd: i for i, dd in enumerate(d)}
        def back(days):
            t = last - dt.timedelta(days)
            k = next((i for i in range(len(d) - 1, -1, -1) if d[i] <= t), None)
            return (a[k], d[k]) if k is not None and (t - d[k]).days < 10 else (None, None)
        def cagr(yrs):
            v, dd = back(int(365.25 * yrs))
            return ((a[-1] / v) ** (365.25 / (last - dd).days) - 1) * 100 if v else None
        peak, mdd = a[0], 0
        for x in a:
            peak = max(peak, x); mdd = min(mdd, x / peak - 1)
        rr = [(a[i] / a[i - 1] - 1) for i in range(max(1, len(a) - 250), len(a)) if a[i - 1]]
        vol = (sum((x - sum(rr) / len(rr)) ** 2 for x in rr) / len(rr)) ** 0.5 * (250 ** 0.5) * 100 if len(rr) > 50 else None
        # beta vs Nifty 50, last ~250 sessions
        pairs = []
        for i in range(max(1, len(d) - 250), len(d)):
            n0, n1 = nifty.get(d[i - 1]), nifty.get(d[i])
            if n0 and n1 and a[i - 1]:
                pairs.append((a[i] / a[i - 1] - 1, n1 / n0 - 1))
        beta = None
        if len(pairs) > 100:
            mx = sum(p[1] for p in pairs) / len(pairs); my = sum(p[0] for p in pairs) / len(pairs)
            cov = sum((p[0] - my) * (p[1] - mx) for p in pairs); var = sum((p[1] - mx) ** 2 for p in pairs)
            beta = cov / var if var else None
        out.append([sym, meta.get(sym, ""), 1 if sym in n50 else 0, 1 if sym in meta else 0, r(a[-1]), r(cagr(1)), r(cagr(3)), r(cagr(5)), r(cagr(10)), r(mdd * 100, 1), r(vol, 1), r(beta), str(d[0])])
    first = con.execute("select min(date) from ac").fetchone()[0]
    save("longrun.json", dict(source="NSE CM bhavcopy archives (EQ series)", tables=["nse_equity", "nse_indices"], last_date=str(last), years=round((last - first).days / 365.25, 1),
                              method="Splits and bonuses are inferred from price discontinuities (the open or close ÷ prior close sits within 3% of 1/2 or 2/3, or 6% of deeper ratios such as 1/5 or 1/10, with a move of at least 30%; reverse splits at ×2–×100 likewise); every inferred event is listed in the warehouse table nse_ca_inferred. Rights issues and demergers are not adjusted. Dividends are not added back. History starts after any trading gap longer than 30 days. CAGR over the stated window; drawdown over full history; beta from daily returns vs Nifty 50, last ~250 sessions.",
                              cols=["symbol", "industry", "n50", "n500", "adj_close", "r1y", "cagr3", "cagr5", "cagr10", "max_dd", "vol1y", "beta", "from"], rows=out))


if __name__ == "__main__":
    jobs = sys.argv[1:] or ["derivs"]
    for j in jobs:
        globals()[j]()
