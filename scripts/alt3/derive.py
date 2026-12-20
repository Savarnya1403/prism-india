#!/usr/bin/env python3
"""Build site/db/proxies.json (trading proxies) and site/db/modis.json (all-India satellite grids) from the warehouse."""
import datetime as dt, json, math, os, statistics as st
import duckdb
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
con = duckdb.connect(); con.execute("set threads=8")
T = lambda t: f"read_parquet('{WH}/{t}/*.parquet')"
ex = lambda t: os.path.isdir(os.path.join(WH, t)) and any(f.endswith(".parquet") for f in os.listdir(os.path.join(WH, t)))
HS_SECTOR = {"30": "Pharma", "71": "Gems & jewellery", "87": "Autos & parts", "85": "Electronics & electricals", "84": "Machinery", "27": "Petroleum products",
             "61": "Apparel (knit)", "62": "Apparel (woven)", "63": "Home textiles", "52": "Cotton", "03": "Seafood (shrimp)", "10": "Cereals (rice)", "29": "Organic chemicals",
             "72": "Iron & steel", "73": "Steel articles", "39": "Plastics", "40": "Rubber & tyres", "94": "Furniture", "09": "Spices, tea, coffee", "88": "Aircraft & parts",
             "89": "Ships", "38": "Misc. chemicals (agrochem)", "33": "Cosmetics", "76": "Aluminium", "74": "Copper", "90": "Instruments, medical devices"}


def fwd_study(rows, horizon=20):
    """rows: [(date, signal, nifty_close)]: decile of signal vs next-horizon Nifty return."""
    rows = [r for r in rows if r[1] is not None and r[2]]
    out = []
    for i in range(len(rows) - horizon):
        out.append((rows[i][1], rows[i + horizon][2] / rows[i][2] - 1))
    if len(out) < 100:
        return None
    s = sorted(out, key=lambda x: x[0])
    n = len(s); q = n // 5
    buckets = [s[k * q:(k + 1) * q] if k < 4 else s[4 * q:] for k in range(5)]
    res = [dict(quintile=k + 1, signal_lo=round(b[0][0], 3), signal_hi=round(b[-1][0], 3), mean_fwd_pct=round(st.mean(x[1] for x in b) * 100, 2), n=len(b)) for k, b in enumerate(buckets)]
    xs, ys = [x[0] for x in out], [x[1] for x in out]
    mx, my = st.mean(xs), st.mean(ys)
    cov = sum((a - mx) * (b - my) for a, b in zip(xs, ys)); vx = sum((a - mx) ** 2 for a in xs); vy = sum((b - my) ** 2 for b in ys)
    return dict(horizon_days=horizon, quintiles=res, corr=round(cov / math.sqrt(vx * vy), 3) if vx and vy else None, n=len(out),
                note="Overlapping windows: the correlation overstates independent evidence; treat as descriptive.")


def main():
    P = dict(as_of=dt.date.today().isoformat())
    nifty = dict(con.execute(f"select date, close from {T('nse_indices')} where \"index\"='Nifty 50'").fetchall())
    # ---------------- FII positioning (participant OI)
    if ex("nse_poi"):
        poi = con.execute(f"""select date, fut_idx_long, fut_idx_short, opt_idx_call_long - opt_idx_call_short, opt_idx_put_long - opt_idx_put_short
                              from {T('nse_poi')} where participant='FII' order by date""").fetchall()
        ser = [[str(d), round(l / (l + s) * 100, 2) if l and s else None, int(l - s) if l is not None else None, cn, pn] for d, l, s, cn, pn in poi]
        study = fwd_study([(d, (l / (l + s) * 100) if l and s else None, nifty.get(d)) for d, l, s, _, _ in poi])
        P["fii_positioning"] = dict(series=ser, study=study, latest=ser[-1] if ser else None, source="https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_DDMMYYYY.csv")
    # ---------------- PCR history (NIFTY index options), both file formats
    if ex("nse_fo"):
        pcr = con.execute(f"""select date, sum(oi) filter (where option_type='PE') / nullif(sum(oi) filter (where option_type='CE'), 0), sum(oi) filter (where option_type in ('PE','CE'))
                              from {T('nse_fo')} where symbol='NIFTY' and instrument in ('OPTIDX','IDO') group by 1 order by 1""").fetchall()
        P["pcr"] = dict(series=[[str(d), round(r, 3) if r else None, v] for d, r, v in pcr], study=fwd_study([(d, r, nifty.get(d)) for d, r, _ in pcr]),
                        rows=con.execute(f"select count(*), min(date)::varchar, max(date)::varchar from {T('nse_fo')}").fetchall()[0])
    if ex("nse_fii_stats"):
        fs = con.execute(f"""select date, sum(buy_value_cr - sell_value_cr) filter (where product='Index Futures'), sum(buy_value_cr - sell_value_cr) filter (where product='Stock Futures'),
                             sum(oi_value_cr) filter (where product='Index Futures') from {T('nse_fii_stats')} group by 1 order by 1""").fetchall()
        P["fii_stats"] = dict(series=[[str(d), round(a or 0, 1), round(b or 0, 1), round(c or 0, 1)] for d, a, b, c in fs])
    # ---------------- delivery
    if ex("nse_delivery"):
        mkt = con.execute(f"""select date, sum(deliverable_qty) / nullif(sum(traded_qty), 0) * 100 from {T('nse_delivery')} where series='EQ' group by 1 order by 1""").fetchall()
        last = mkt[-1][0]
        spikes = con.execute(f"""with d as (select date, symbol, traded_qty, delivery_pct, avg(delivery_pct) over w avg20, avg(traded_qty) over w q20
                              from {T('nse_delivery')} where series='EQ' and date > ?::date - 60 window w as (partition by symbol order by date rows between 20 preceding and 1 preceding)),
                              v as (select symbol, any_value(close) px, any_value(value) val from {T('nse_equity')} where date = ? and series='EQ' group by 1)
                              select d.symbol, round(delivery_pct,1), round(avg20,1), round(traded_qty / nullif(q20,0), 2), round(v.val/1e7, 2) from d join v using(symbol)
                              where date = ? and v.val > 5e7 and avg20 is not null order by delivery_pct - avg20 desc limit 25""", [last, last, last]).fetchall()
        P["delivery"] = dict(market=[[str(d), round(v, 2)] for d, v in mkt], spikes=[list(x) for x in spikes], last=str(last),
                             source="https://nsearchives.nseindia.com/archives/equities/mto/")
    # ---------------- trade demand
    if ex("comtrade_monthly"):
        cm = con.execute(f"select month, series, hs2, description, value_usd from {T('comtrade_monthly')}").fetchall()
        by = {}
        for m, s, h, d, v in cm:
            by.setdefault((s, h), {})[m] = v
        rows = []
        for s in ("India exports", "US imports from India", "India imports"):
            ms = sorted({m for (ss, _), mm in by.items() if ss == s for m in mm})
            if not ms:
                continue
            last = ms[-1]; ly = f"{int(last[:4]) - 1}{last[4:]}"
            l3 = [x for x in ms if x <= last][-3:]; p3 = [f"{int(x[:4]) - 1}{x[4:]}" for x in l3]
            for (ss, h), mm in by.items():
                if ss != s or h == "TOTAL" or h not in HS_SECTOR:
                    continue
                cur, prv = sum(mm.get(x) or 0 for x in l3), sum(mm.get(x) or 0 for x in p3)
                rows.append([s, h, HS_SECTOR[h], last, round(cur / 1e6, 1), round((cur / prv - 1) * 100, 1) if prv else None])
        tot = {s: [[m, round(v / 1e9, 2)] for m, v in sorted(by.get((s, "TOTAL"), {}).items())] for s in ("India exports", "US imports from India", "India imports")}
        P["trade"] = dict(rows=rows, totals=tot, source="https://comtradeplus.un.org/", note="Latest three months vs the same three months a year earlier; HS chapter to sector is a product mapping, not a company mapping.")
    # ---------------- AMFI
    if ex("amfi_monthly"):
        a = con.execute(f"select month, \"group\", category, folios, net_flow_cr, aum_cr from {T('amfi_monthly')} order by month").fetchall()
        last = a[-1][0]
        # the report carries its own subtotal rows; use them for totals and keep them out of the category table
        is_sub = lambda c: c.lower().startswith(("sub total", "total", "grand total"))
        eq = {}
        for m, g, c, f_, n, u in a:
            if c.replace(" ", "").lower() in ("subtotal-ii",) and "equity" in g.lower() and n is not None:
                eq[m] = n
        P["amfi"] = dict(last=last, latest=[[g, c, f_, n, u] for m, g, c, f_, n, u in a if m == last and not is_sub(c)],
                         equity_net=[[m, round(v, 1)] for m, v in sorted(eq.items())],
                         source="https://www.amfiindia.com/research-information/amfi-monthly")
    # ---------------- BIS
    if ex("bis_india"):
        b = con.execute(f"select series, period, value from {T('bis_india')} order by series, period").fetchall()
        ser = {}
        for s, p, v in b:
            ser.setdefault(s, []).append([p, v])
        P["bis"] = dict(series={s: v[-80:] for s, v in ser.items()}, latest={s: v[-1] for s, v in ser.items()}, source="https://data.bis.org/")
    # ---------------- Tranco
    if ex("tranco_ranks"):
        syms = {r[0] for r in con.execute(f"select distinct symbol from {T('nse_equity')} where date > current_date - 30").fetchall()}
        tr = con.execute(f"select month, domain, symbol, rank from {T('tranco_ranks')} order by month").fetchall()
        dom = {}
        for m, d, s, r in tr:
            dom.setdefault((d, s), {})[m] = r
        ms = sorted({m for m, *_ in tr}); last = ms[-1]; ago = ms[-13] if len(ms) > 12 else ms[0]
        rows = []
        for (d, s), mm in dom.items():
            if s not in syms:
                continue
            rows.append([d, s, mm.get(last), mm.get(ago), (mm[ago] - mm[last]) if mm.get(last) and mm.get(ago) else None])
        P["tranco"] = dict(last=last, ago=ago, rows=sorted(rows, key=lambda r: (r[2] is None, r[2] or 0)), series={d: [[m, mm.get(m)] for m in ms] for (d, s), mm in dom.items() if s in syms},
                           dropped=sorted({s for (d, s) in dom if s not in syms}), source="https://tranco-list.eu/")

    # ---------------- ports (IMF PortWatch) and chokepoints
    if ex("portwatch_ports"):
        W_ = T("portwatch_ports")
        last = con.execute(f"select max(date) from {W_}").fetchall()[0][0]
        top = con.execute(f"""with a as (select portname, sum("import" + "export") v, sum(portcalls) c from {W_} where date::date > ?::date - 90 group by 1),
                              b as (select portname, sum("import" + "export") v from {W_} where date::date > ?::date - 455 and date::date <= ?::date - 365 group by 1)
                              select a.portname, round(a.v/1e6, 2), a.c, round((a.v / nullif(b.v,0) - 1) * 100, 1) from a left join b using(portname) order by 2 desc limit 20""", [last, last, last]).fetchall()
        wk = con.execute(f"""select date_trunc('week', date::date) w, round(sum("import")/1e6, 3), round(sum("export")/1e6, 3), sum(portcalls), round(sum(import_tanker)/1e6, 3), round(sum(import_dry_bulk)/1e6, 3), round(sum(import_container + export_container)/1e6, 3)
                             from {W_} group by 1 order by 1""").fetchall()
        P["ports"] = dict(last=str(last), top=[list(x) for x in top], weekly=[[str(a)] + list(r) for a, *r in wk], source="https://portwatch.imf.org/")
    if ex("portwatch_chokepoints"):
        C_ = T("portwatch_chokepoints")
        last = con.execute(f"select max(date) from {C_}").fetchall()[0][0]
        ch = con.execute(f"""with a as (select portname, avg(n_total) v from {C_} where date::date > ?::date - 30 group by 1),
                             b as (select portname, avg(n_total) v from {C_} where date::date > ?::date - 395 and date::date <= ?::date - 365 group by 1)
                             select a.portname, round(a.v,1), round(b.v,1), round((a.v/nullif(b.v,0)-1)*100,1) from a join b using(portname)
                             where a.portname in ('Strait of Hormuz','Malacca Strait','Bab el-Mandeb Strait','Suez Canal','Cape of Good Hope','Panama Canal','Taiwan Strait','Gibraltar Strait')
                             order by 4""", [last, last, last]).fetchall()
        hz = con.execute(f"select date_trunc('week', date::date), round(avg(n_total),1), round(avg(n_tanker),1) from {C_} where portname='Strait of Hormuz' group by 1 order by 1").fetchall()
        P["chokepoints"] = dict(last=str(last), rows=[list(x) for x in ch], hormuz=[[str(a), b, c] for a, b, c in hz])
    # ---------------- NSE daily bundle: circuit hits, 52-week, announcements
    if ex("nse_band_hits"):
        bh = con.execute(f"select date, count(*) filter (where band='H'), count(*) filter (where band='L') from {T('nse_band_hits')} group by 1 order by 1").fetchall()
        hl = con.execute(f"select date, count(*) filter (where status='H'), count(*) filter (where status='L') from {T('nse_52w')} group by 1 order by 1").fetchall() if ex("nse_52w") else []
        streak = con.execute(f"""with h as (select symbol, date, band, row_number() over (partition by symbol order by date) rn from {T('nse_band_hits')} where band='H' and date > (select max(date) from {T('nse_band_hits')}) - 10)
                                 select symbol, count(*) from h group by 1 having count(*) >= 3 order by 2 desc limit 25""").fetchall()
        P["circuits"] = dict(daily=[[str(d), u, l] for d, u, l in bh], hi52=[[str(d), u, l] for d, u, l in hl], streaks=[list(x) for x in streak], source="https://nsearchives.nseindia.com/archives/equities/bhavcopy/pr/")
    if ex("nse_announcements"):
        A_ = T("nse_announcements")
        cats = con.execute(f"select category, count(*) from {A_} where date > (select max(date) from {A_}) - 30 group by 1 order by 2 desc limit 15").fetchall()
        kw = con.execute(f"""select date, symbol, category, text from {A_} where date > (select max(date) from {A_}) - 7
                             and regexp_matches(lower(category || ' ' || text), '(acquisition|buy ?back|order|award|bonus|split|fund rais|preferential|merger|demerger|resignation)')
                             order by date desc limit 60""").fetchall()
        monthly = con.execute(f"select strftime(date, '%Y-%m'), count(*) from {A_} group by 1 order by 1").fetchall()
        P["announcements"] = dict(categories=[list(x) for x in cats], flagged=[[str(a), b, c, d] for a, b, c, d in kw], monthly=[list(x) for x in monthly],
                                  n=con.execute(f"select count(*) from {A_}").fetchall()[0][0])
    # ---------------- microstructure: India VIX regimes, NIFTY basis, speculation index
    vix = dict(con.execute(f"select date, close from {T('nse_indices')} where \"index\" = 'India VIX'").fetchall())
    if vix:
        nd = sorted(set(nifty) & set(vix))
        reg = []
        for i in range(len(nd) - 5):
            v = vix[nd[i]]; r5 = nifty[nd[i + 5]] / nifty[nd[i]] - 1
            reg.append(("<12" if v < 12 else "12-16" if v < 16 else "16-20" if v < 20 else "20+", r5))
        tab = []
        for k in ("<12", "12-16", "16-20", "20+"):
            xs = [r for kk, r in reg if kk == k]
            if len(xs) > 20:
                tab.append([k, len(xs), round(st.mean(xs) * 100, 2), round(st.pstdev(xs) * 100, 2), round(sum(1 for x in xs if x > 0) / len(xs) * 100, 1)])
        P["vix"] = dict(regimes=tab, latest=[str(nd[-1]), vix[nd[-1]]], series=[[str(d), vix[d]] for d in nd[::5]])
    if ex("nse_fo"):
        basis = con.execute(f"""with fut as (select date, arg_min(close, expiry_d) fclose, sum(contracts) vol, sum(oi) oi from
                                 (select date, close, contracts, oi, try_strptime(expiry, ['%d-%b-%Y','%Y-%m-%d']) expiry_d from {T('nse_fo')} where symbol='NIFTY' and instrument in ('FUTIDX','IDF')) group by 1)
                                select date, fclose, vol, oi from fut order by date""").fetchall()
        P["basis"] = [[str(d), round((f_ / nifty[d] - 1) * 100, 3) if nifty.get(d) and f_ else None, round(v / o, 3) if o else None] for d, f_, v, o in basis][::2]
    # ---------------- renewable resource and plant thermal
    if ex("nasa_re_resource"):
        R_ = T("nasa_re_resource")
        P["re"] = dict(monthly=[list(x) for x in con.execute(f"select zone, strftime(date, '%Y-%m') m, round(avg(ghi_kwh_m2),2), round(avg(wind50_ms),2) from {R_} group by 1,2 order by 1,2").fetchall()],
                       anomaly=[list(x) for x in con.execute(f"""with l as (select zone, avg(ghi_kwh_m2) g, avg(wind50_ms) w from {R_} where date > (select max(date) from {R_}) - 30 group by 1),
                                b as (select zone, avg(ghi_kwh_m2) g, avg(wind50_ms) w from {R_} where dayofyear(date) between dayofyear((select max(date) from {R_})) - 30 and dayofyear((select max(date) from {R_}))
                                and year(date) < year((select max(date) from {R_})) group by 1)
                                select l.zone, round(l.g,2), round((l.g/b.g-1)*100,1), round(l.w,2), round((l.w/b.w-1)*100,1) from l join b using(zone)""").fetchall()],
                       source="https://power.larc.nasa.gov/")
    if ex("landsat_thermal"):
        L_ = T("landsat_thermal")
        th = con.execute(f"""with s as (select plant, name, kind, symbol, date, max(p99_c - bg_c) contrast, max(hot_km2_10) hot from {L_} group by 1,2,3,4,5)
                             select plant, name, kind, symbol, strftime(date::date, '%Y') y, round(median(contrast),2), round(median(hot),3), count(*) from s group by 1,2,3,4,5 order by 1,5""").fetchall()
        P["thermal"] = dict(by_year=[list(x) for x in th], scenes=con.execute(f"select count(*) from {L_}").fetchall()[0][0], source="https://planetarycomputer.microsoft.com/dataset/landsat-c2-l2")
    if ex("oecd_cli"):
        O_ = T("oecd_cli")
        ser = {}
        for a, m, pdt, v in con.execute(f"select area, measure, period, value from {O_} where period >= '2018-01' order by period").fetchall():
            ser.setdefault(m, {}).setdefault(a, []).append([pdt, round(v, 2)])
        P["oecd"] = dict(series=ser, source="https://www.oecd.org/en/data/indicators/composite-leading-indicators-cli.html")
    if ex("fao_food_prices"):
        F_ = T("fao_food_prices")
        P["fao"] = dict(series={k: [[m, v] for m, v in con.execute(f"select month, value from {F_} where \"index\" = ? and month >= '2015-01' order by month", [k]).fetchall()]
                                for k in ("Food Price Index", "Cereals", "Oils", "Sugar", "Dairy", "Meat")}, source="https://www.fao.org/worldfoodsituation/foodpricesindex/")
    json.dump(P, open(os.path.join(ROOT, "site", "db", "proxies.json"), "w"), separators=(",", ":"), default=str)
    print("proxies.json", os.path.getsize(os.path.join(ROOT, "site", "db", "proxies.json")) // 1024, "KB", list(P))
    # ---------------- MODIS grids
    M = dict(as_of=dt.date.today().isoformat())
    for kind, col in (("ndvi", "ndvi"), ("lst", "lst_c")):
        if not ex(f"modis_{kind}_state"):
            continue
        S = T(f"modis_{kind}_state")
        last = con.execute(f"select max(date) from {S}").fetchall()[0][0]
        doy = last.timetuple().tm_yday
        # anomaly of the latest composite vs the same composite period in earlier years (±8 days)
        an = con.execute(f"""with cur as (select state, {col} v from {S} where date = ?),
                              base as (select state, avg({col}) b, stddev_samp({col}) s from {S} where year(date) < year(?::date) and abs(dayofyear(date) - {doy}) <= 8 group by 1)
                              select cur.state, round(v,3), round(b,3), round(v - b, 3), round((v - b) / nullif(s,0), 2) from cur join base using(state) order by 4""", [last, last]).fetchall()
        nat = con.execute(f"select date, round(avg({col}), 4) from {S} group by 1 order by 1").fetchall()
        G = T(f"modis_{kind}_grid")
        cells = con.execute(f"""with cur as (select lat, lon, {col} v from {G} where date = ?),
                                base as (select lat, lon, avg({col}) b from {G} where year(date) < year(?::date) and abs(dayofyear(date) - {doy}) <= 8 group by 1, 2)
                                select lat, lon, round(v - b, 3) from cur join base using(lat, lon)""", [last, last]).fetchall()
        yrs = con.execute(f"select year(date) y, count(distinct date) from {G} group by 1 order by 1").fetchall()
        full = max(n for _, n in yrs)
        M[kind + "_coverage"] = dict(base_from=yrs[0][0], short_years=[[y, n, full] for y, n in yrs if n < full - 2 and y < last.year])
        M[kind] = dict(last=str(last), states=[list(x) for x in an], national=[[str(d), v] for d, v in nat], cells=[list(x) for x in cells],
                       rows=con.execute(f"select count(*) from {G}").fetchall()[0][0])
    M["source"] = "https://planetarycomputer.microsoft.com/dataset/modis-13A1-061"
    json.dump(M, open(os.path.join(ROOT, "site", "db", "modis.json"), "w"), separators=(",", ":"), default=str)
    print("modis.json", os.path.getsize(os.path.join(ROOT, "site", "db", "modis.json")) // 1024, "KB", [k for k in M if k in ("ndvi", "lst")])


if __name__ == "__main__":
    main()
