#!/usr/bin/env python3
"""India oil supply chain and what moves oil stocks. Output: site/db/oil.json, warehouse/oil_factor_tests.

Chain (each link from its official source):
  crude origins      UN Comtrade, India-reported imports of HS 2709 by partner, monthly
  sea routes         IMF PortWatch chokepoint transits incl. tankers and tanker capacity (average tanker size)
  Indian ports       IMF PortWatch daily tanker import volume at the ports that receive refinery crude
  refineries         PPAC installed capacity (1 Apr 2026) and monthly crude throughput by refinery
  domestic upstream  PPAC monthly crude production (ONGC, OIL, PSC/JV)
  products           PPAC monthly consumption by product; product imports and exports
  prices             PPAC Indian crude basket (monthly), World Bank Pink Sheet (Brent, Dubai, LNG), Cboe OVX (daily
                     oil implied volatility), ECB USD/INR cross (daily)
Stocks: NSE 'Oil Gas & Consumable Fuels' (NSE industry file) plus oil-cost-sensitive consumers (paints, tyres,
aviation, chemicals, lubricants, shipping, ports). Weekly returns from split-adjusted bhavcopy closes.
Tests: weekly return correlation and beta to each factor controlling for the Nifty (Newey-West t), next-week lead,
monthly beta to Brent; all p-values in one Benjamini-Hochberg pool (q = 10%). Ownership links are from MoPNG and the
companies' own disclosures (sources listed in the output).
"""
import datetime as dt, importlib.util, json, math, os, re
import numpy as np, pyarrow as pa, pyarrow.parquet as pq
HERE = os.path.dirname(__file__)
spec = importlib.util.spec_from_file_location("tests", os.path.join(HERE, "tests.py"))
t = importlib.util.module_from_spec(spec); spec.loader.exec_module(t)
con, T, ex, nw_mean, nw_slope, spearman = t.con, t.T, t.ex, t.nw_mean, t.nw_slope, t.spearman
ROOT, WH = t.ROOT, t.WH

# refinery code (PPAC row prefix) -> operator, listed exposure, typical crude receipt port (PortWatch port name)
REF = [
    ("RIL,JAMNAGAR", "RIL, Jamnagar", "Reliance Industries", "RELIANCE", "Gulf of Kutch"),
    ("RIL-(SEZ)", "RPL (SEZ), Jamnagar", "Reliance Industries", "RELIANCE", "Gulf of Kutch"),
    ("NEL-VADINAR", "NEL, Vadinar", "Nayara Energy (unlisted)", "", "Gulf of Kutch"),
    ("IOCL-KOYALI", "IOC, Koyali", "Indian Oil", "IOC", "Gulf of Kutch"),
    ("IOCL-PANIPAT", "IOC, Panipat", "Indian Oil", "IOC", "Gulf of Kutch"),
    ("IOCL-MATHURA", "IOC, Mathura", "Indian Oil", "IOC", "Gulf of Kutch"),
    ("IOCL-PARADIP", "IOC, Paradip", "Indian Oil", "IOC", "Paradip"),
    ("IOCL-HALDIA", "IOC, Haldia", "Indian Oil", "IOC", "Paradip"),
    ("IOCL-BARAUNI", "IOC, Barauni", "Indian Oil", "IOC", "Paradip"),
    ("IOCL-GUWAHATI", "IOC, Guwahati", "Indian Oil", "IOC", ""),
    ("IOCL-DIGBOI", "IOC, Digboi", "Indian Oil", "IOC", ""),
    ("IOCL-BONGAIGAON", "IOC, Bongaigaon", "Indian Oil", "IOC", ""),
    ("BPCL-MUMBAI", "BPC, Mumbai", "Bharat Petroleum", "BPCL", "Mumbai"),
    ("BPCL-KOCHI", "BPC, Kochi", "Bharat Petroleum", "BPCL", "Kochi"),
    ("BPCL-BINA", "BPC, Bina", "Bharat Petroleum", "BPCL", "Gulf of Kutch"),
    ("BORL-BINA", "BPC, Bina", "Bharat Petroleum", "BPCL", "Gulf of Kutch"),
    ("HPCL-MUMBAI", "HPC, Mumbai", "Hindustan Petroleum", "HINDPETRO", "Mumbai"),
    ("HPCL-VISAKH", "HPC, Vizag", "Hindustan Petroleum", "HINDPETRO", "Visakhapatnam"),
    ("HMEL-GGSR", "HMEL, GGSR", "HPCL-Mittal Energy (JV, unlisted)", "HINDPETRO", "Gulf of Kutch"),
    ("HRRL", "HRRL, Pachpadra", "HPCL Rajasthan Refinery (JV, unlisted)", "HINDPETRO", ""),
    ("CPCL-MANALI", "CPCL,Manali", "Chennai Petroleum", "CHENNPETRO", "Chennai"),
    ("MRPL-MANGALORE", "MRPL, Mangalore", "Mangalore Refinery & Petrochemicals", "MRPL", "New Mangalore"),
    ("NRL-NUMALIGARH", "NRL, Numaligarh", "Numaligarh Refinery (unlisted)", "OIL", ""),
    ("ONGC-TATIPAKA", "ONGC, Tatipaka", "ONGC", "ONGC", ""),
]
OWNERSHIP = [
    ("HINDPETRO", "Subsidiary of ONGC since ONGC bought the government's 51.11% stake (January 2018)", "https://www.business-standard.com/article/pti-stories/hpcl-refuses-to-recognise-ongc-as-its-promoter-119072200681_1.html"),
    ("MRPL", "ONGC holds 71.63% and HPCL about 16.95%", "https://mopng.gov.in/en/refining/mrpl"),
    ("CHENNPETRO", "Indian Oil is the majority shareholder", "https://mopng.gov.in/en/refining/cpcl"),
    ("OIL", "Holds 69.63% of Numaligarh Refinery (3 MMTPA, Assam)", "https://www.oil-india.com/integrated-energy-company/downstream"),
    ("HINDPETRO", "Joint ventures: HPCL-Mittal Energy (Bathinda) and HPCL Rajasthan Refinery (Pachpadra)", "https://hindustanpetroleum.com/joint-ventures-and-subsidiaries"),
]
CONSUMERS = {"ASIANPAINT": "Paints (crude derivatives are a large raw material)", "BERGEPAINT": "Paints", "KANSAINER": "Paints", "PIDILITIND": "Adhesives and chemicals (VAM, petrochemical inputs)",
             "INDIGO": "Airline (jet fuel)", "APOLLOTYRE": "Tyres (synthetic rubber, carbon black)", "MRF": "Tyres", "CEATLTD": "Tyres", "JKTYRE": "Tyres", "BALKRISIND": "Tyres",
             "SUPREMEIND": "Plastic pipes (PVC, polymers)", "ASTRAL": "Plastic pipes", "UPL": "Agrochemicals", "DEEPAKNTR": "Chemicals",
             "SCI": "Shipping (tankers)", "GESHIP": "Shipping (tankers)", "ADANIPORTS": "Ports", "CONCOR": "Logistics"}
# PortWatch ports grouped by coast: the Gulf of Kutch terminals (Sikka, Kandla/Vadinar, Mundra) are close together and feed
# both coastal refineries and inland ones by pipeline, so they are treated as one group; the validation table tests each group
GROUPS = {"Gulf of Kutch": ["Sikka", "Kandla", "Mundra"], "Mumbai": ["Mumbai-Jawaharlal Nehru (Nhava Sheva)"], "Paradip": ["Paradip"], "Kochi": ["Cochin (Kochi)"],
          "New Mangalore": ["New Mangalore"], "Visakhapatnam": ["Visakhapatnam"], "Chennai": ["Chennai (Madras)", "Kamarajar Port"]}
P2G = {p_: g for g, ps in GROUPS.items() for p_ in ps}
CHOKE = ["Strait of Hormuz", "Bab el-Mandeb Strait", "Suez Canal", "Cape of Good Hope", "Malacca Strait"]
GULF_INSIDE = {"Iraq", "Kuwait", "Qatar", "Iran", "Bahrain"}          # sea exports can only leave through Hormuz
GULF_PARTLY = {"Saudi Arabia", "United Arab Emirates"}               # also export from Red Sea (Yanbu) / Fujairah ports
TESTS = []


def add(fam, test, metric, value, tt, n, **kw):
    TESTS.append(dict(family=fam, test=test, metric=metric, value=None if value is None else round(float(value), 6), t=None if tt is None else round(float(tt), 3), p=t.pval(tt), n=int(n), **kw))


def weekly_prices(symbols):
    q = ",".join(f"'{s}'" for s in symbols)
    rows = con.execute(f"""select symbol, date_trunc('week', date) w, arg_max(ac, date) from adj where symbol in ({q}) group by 1, 2 order by 2""").fetchall()
    px = {}
    for s, w, v in rows:
        px.setdefault(s, {})[w.date() if hasattr(w, 'date') else w] = v
    return px


def main():
    t.index_canon(); t.panel()
    out = dict(as_of=dt.date.today().isoformat())
    # ---------------- refineries
    cap = {r[1].replace(" ", ""): r for r in con.execute(f"select company, refinery, state, capacity_tmt, as_of from {T('ppac_refinery_capacity')}").fetchall() if r[1]}
    thr = con.execute(f"""select item, month, value from {T('ppac_monthly')} where dataset = 'crude_processing' and unit = '000 t' order by month""").fetchall()
    last_m = max(m for _, m, _ in thr)
    l12 = [m for m in sorted({m for _, m, _ in thr})][-12:]
    p12 = [m for m in sorted({m for _, m, _ in thr})][-24:-12]
    refs = []
    for code, capname, op, sym, port in REF:
        v12 = sum(v for it, m, v in thr if it.upper().replace(" ", "").startswith(code.replace(" ", "")) and m in l12)
        v_p = sum(v for it, m, v in thr if it.upper().replace(" ", "").startswith(code.replace(" ", "")) and m in p12)
        c = cap.get(capname.replace(" ", ""))
        refs.append(dict(code=code, refinery=capname, operator=op, listed=sym, port=port, state=c[2] if c else "", capacity_tmt=c[3] if c else None,
                         thr_12m=round(v12), thr_prev=round(v_p), util=round(v12 / c[3] * 100, 1) if c and c[3] else None))
    # merge BORL into BPCL Bina row
    bina = [r for r in refs if r["refinery"] == "BPC, Bina"]
    if len(bina) == 2:
        bina[0]["thr_12m"] += bina[1]["thr_12m"]; bina[0]["thr_prev"] += bina[1]["thr_prev"]
        bina[0]["util"] = round(bina[0]["thr_12m"] / bina[0]["capacity_tmt"] * 100, 1) if bina[0]["capacity_tmt"] else None
        refs.remove(bina[1])
    total_cap = con.execute(f"select capacity_tmt from {T('ppac_refinery_capacity')} where refinery ilike '%ALL INDIA TOTAL%'").fetchone()
    comp = {}
    for r in refs:
        k = r["operator"]
        c = comp.setdefault(k, dict(operator=k, listed=r["listed"], capacity=0, thr_12m=0, thr_prev=0, refineries=0))
        c["capacity"] += r["capacity_tmt"] or 0; c["thr_12m"] += r["thr_12m"]; c["thr_prev"] += r["thr_prev"]; c["refineries"] += 1
    tot12 = sum(c["thr_12m"] for c in comp.values())
    for c in comp.values():
        c["share"] = round(c["thr_12m"] / tot12 * 100, 1) if tot12 else None
        c["yoy"] = round((c["thr_12m"] / c["thr_prev"] - 1) * 100, 1) if c["thr_prev"] else None
        c["util"] = round(c["thr_12m"] / c["capacity"] * 100, 1) if c["capacity"] else None
    out["refineries"] = dict(rows=sorted(refs, key=lambda r: -(r["thr_12m"] or 0)), companies=sorted(comp.values(), key=lambda c: -c["thr_12m"]),
                             months=[str(l12[0]), str(l12[-1])], total_capacity=total_cap[0] if total_cap else None,
                             source="https://ppac.gov.in/production/crude-processing", cap_source="https://ppac.gov.in/infrastructure/installed-refinery-capacity")
    # monthly throughput by listed exposure
    tm = {}
    for it, m, v in thr:
        for code, capname, op, sym, port in REF:
            if it.upper().replace(" ", "").startswith(code.replace(" ", "")):
                tm.setdefault(op, {}).setdefault(str(m), 0); tm[op][str(m)] += v
    out["throughput_monthly"] = {k: sorted(v.items()) for k, v in tm.items()}
    # ---------------- upstream, products, prices (PPAC)
    def ppac(ds, unit=None):
        q = f"select item, grp, month, value from {T('ppac_monthly')} where dataset = '{ds}'" + (f" and unit = '{unit}'" if unit else "") + " order by month"
        return con.execute(q).fetchall()
    prod = {}
    for it, g, m, v in ppac("crude_production"):
        if it in ("ONGC", "OIL", "PSC/RSC -PSU/Pvt/JV", "JVC/ Private", "Total crude oil", "Condensate"):
            prod.setdefault(it, {})[str(m)] = v
    out["upstream"] = dict(series={k: sorted(v.items()) for k, v in prod.items()}, source="https://ppac.gov.in/production/indigenous-crude-oil", unit="million tonnes a month")
    cons = {}
    for it, g, m, v in ppac("consumption"):
        k = re.sub(r"[^A-Za-z /()&-]", "", it).strip()
        if k:
            cons.setdefault(k, {})[str(m)] = v
    out["consumption"] = dict(series={k: sorted(v.items()) for k, v in cons.items() if len(v) >= 12}, source="https://ppac.gov.in/consumption/products-wise", unit="'000 tonnes a month")
    icb = sorted((str(m), v) for it, g, m, v in ppac("crude_price") if v and v > 0 and re.match(r"\d{4}-\d{2}$", it or ""))
    out["icb"] = dict(series=icb, source="https://ppac.gov.in/prices/international-prices-of-crude-oil", unit="US$/bbl, Indian crude basket")
    # ---------------- crude origins (Comtrade)
    if ex("comtrade_oil_partner"):
        rows = con.execute(f"""select month, partner, sum(net_kg) / 1e9 mt, sum(value_usd) / 1e9 usd from {T('comtrade_oil_partner')}
                               where hs = '2709' and partner_code <> 0 and partner not in ('World', 'Areas, nes') group by 1, 2""").fetchall()
        by = {}
        for m, p_, mt, usd in rows:
            by.setdefault(str(m)[:7], {})[p_] = (mt or 0, usd or 0)
        ms = sorted(by)
        last12 = ms[-12:]
        tot = {}
        for m in last12:
            for p_, (mt, usd) in by[m].items():
                tot.setdefault(p_, [0, 0]); tot[p_][0] += mt; tot[p_][1] += usd
        allmt = sum(v[0] for v in tot.values())
        top = sorted(tot.items(), key=lambda x: -x[1][0])[:12]
        share_hist = {}
        for p_ in [x[0] for x in top[:8]]:
            share_hist[p_] = [[m, round(by[m].get(p_, (0, 0))[0] / max(1e-9, sum(v[0] for v in by[m].values())) * 100, 1)] for m in ms]
        hormuz = lambda m: sum(v[0] for p_, v in by[m].items() if p_ in GULF_INSIDE) / max(1e-9, sum(v[0] for v in by[m].values())) * 100
        partly = lambda m: sum(v[0] for p_, v in by[m].items() if p_ in GULF_PARTLY) / max(1e-9, sum(v[0] for v in by[m].values())) * 100
        out["origins"] = dict(months=[last12[0], last12[-1]], total_mt=round(allmt, 1), top=[[p_, round(v[0], 2), round(v[0] / allmt * 100, 1), round(v[1], 2)] for p_, v in top],
                              share_hist=share_hist, gulf_inside=[[m, round(hormuz(m), 1), round(partly(m), 1)] for m in ms],
                              source="https://comtradeplus.un.org/", note="India-reported imports of crude petroleum (HS 2709), net weight; Comtrade revises recent months.")
    # ---------------- shipping: chokepoints, Indian refinery ports, Gulf exporters
    ship = {}
    if ex("portwatch_chokepoints"):
        rows = con.execute(f"""select portname, date_trunc('week', cast(date as date)) w, avg(n_tanker), avg(capacity_tanker) / nullif(avg(n_tanker), 0)
                               from {T('portwatch_chokepoints')} where portname in ({",".join("'" + c + "'" for c in CHOKE)}) group by 1, 2 order by 2""").fetchall()
        for c, w, n, sz in rows:
            ship.setdefault("choke", {}).setdefault(c, []).append([str(w)[:10], round(n or 0, 2), None if sz is None else round(sz)])
    if ex("portwatch_global"):
        ports = sorted(GROUPS)
        q = ",".join("'" + p_ + "'" for p_ in P2G)
        rows = con.execute(f"""select portname, date_trunc('week', date) w, sum(import_tanker), sum(portcalls_tanker) from {T('portwatch_global')}
                               where ISO3 = 'IND' and portname in ({q}) group by 1, 2 order by 2""").fetchall()
        acc = {}
        for p_, w, v, n in rows:
            k = (P2G[p_], str(w)[:10]); a_ = acc.setdefault(k, [0, 0]); a_[0] += v or 0; a_[1] += n or 0
        for (g, w), (v, n) in sorted(acc.items(), key=lambda x: x[0][1]):
            ship.setdefault("ports", {}).setdefault(g, []).append([w, round(v), int(n)])
        rows = con.execute(f"""select ISO3, date_trunc('week', date) w, sum(export_tanker) from {T('portwatch_global')}
                               where ISO3 in ('SAU','IRQ','ARE','KWT','QAT','IRN','RUS','USA','NGA','BRA') group by 1, 2 order by 2""").fetchall()
        for c, w, v in rows:
            ship.setdefault("exporters", {}).setdefault(c, []).append([str(w)[:10], round(v or 0)])
        # validation: monthly tanker imports at a refinery's port vs PPAC throughput of refineries served by that port
        val = []
        pm = {}
        for p_, w, v, n in con.execute(f"""select portname, date_trunc('month', date) m, sum(import_tanker), 0 from {T('portwatch_global')} where ISO3 = 'IND' and portname in ({q}) group by 1, 2""").fetchall():
            g = P2G[p_]; pm.setdefault(g, {}); pm[g][str(w)[:7]] = pm[g].get(str(w)[:7], 0) + (v or 0)
        for p_ in ports:
            served = [r for r in REF if r[4] == p_]
            tser = {}
            for it, m, v in thr:
                if any(it.upper().replace(" ", "").startswith(r[0].replace(" ", "")) for r in served):
                    tser[str(m)[:7]] = tser.get(str(m)[:7], 0) + v
            common = sorted(set(tser) & set(pm.get(p_, {})))
            if len(common) >= 12:
                rho = spearman([pm[p_][m] for m in common], [tser[m] for m in common])
                tt = t.tcorr(rho, len(common))
                val.append(dict(port=p_, refineries=", ".join(r[1] for r in served), months=len(common), rho=round(rho, 2), t=None if tt is None else round(tt, 2),
                                port_kt=round(sum(pm[p_][m] for m in common[-12:]) / 1e3, 1), ppac_kt=round(sum(tser[m] for m in common[-12:]), 0)))
        ship["validation"] = val
    out["shipping"] = ship
    # ---------------- stocks and factors
    oil_syms = [r[0] for r in con.execute(f"select symbol from {T('nse_industry')} where industry = 'Oil Gas & Consumable Fuels'").fetchall()] if ex("nse_industry") else []
    syms = sorted(set(oil_syms) | set(CONSUMERS))
    names = dict(con.execute(f"select symbol, company from {T('nse_industry')}").fetchall()) if ex("nse_industry") else {}
    px = weekly_prices(syms)
    nf = {}
    for w, c in con.execute("select date_trunc('week', date) w, arg_max(close, date) from ixc where index = 'Nifty 50' group by 1 order by 1").fetchall():
        nf[w.date() if hasattr(w, 'date') else w] = c
    weeks = sorted(nf)
    def wret(series):
        ks = sorted(series)
        return {ks[i]: math.log(series[ks[i]] / series[ks[i - 1]]) for i in range(1, len(ks)) if series[ks[i - 1]] and series[ks[i]] and (ks[i] - ks[i - 1]).days <= 8}
    R = {s: wret(px.get(s, {})) for s in syms}
    RN = wret(nf)
    F = {}
    def weekly_level(rows):
        d = {}
        for dd, v in rows:
            if v is None:
                continue
            w = dd - dt.timedelta(dd.weekday())
            d.setdefault(w, []).append(v)
        return {w: float(np.mean(v)) for w, v in d.items()}
    if ex("cboe_vol"):
        lv = weekly_level(con.execute(f"select date, close from {T('cboe_vol')} where index = 'OVX'").fetchall())
        F["Oil implied volatility (Cboe OVX), weekly change"] = {w: math.log(lv[w] / lv[p_]) for p_, w in zip(sorted(lv), sorted(lv)[1:]) if lv[p_] > 0}
        lv = weekly_level(con.execute(f"select date, close from {T('cboe_vol')} where index = 'VIX'").fetchall())
        F["US VIX, weekly change"] = {w: math.log(lv[w] / lv[p_]) for p_, w in zip(sorted(lv), sorted(lv)[1:]) if lv[p_] > 0}
    if ex("ecb_fx"):
        lv = weekly_level(con.execute(f"""select date, max(case when currency = 'INR' then per_eur end) / max(case when currency = 'USD' then per_eur end) from {T('ecb_fx')} group by 1""").fetchall())
        F["USD/INR, weekly change"] = {w: math.log(lv[w] / lv[p_]) for p_, w in zip(sorted(lv), sorted(lv)[1:])}
    if "choke" in ship:
        for c in ("Strait of Hormuz", "Bab el-Mandeb Strait", "Cape of Good Hope"):
            s_ = {dt.date.fromisoformat(w): n for w, n, _ in ship["choke"].get(c, [])}
            F[f"{c} tanker transits, weekly change"] = {w: math.log((s_[w] + 0.5) / (s_[p_] + 0.5)) for p_, w in zip(sorted(s_), sorted(s_)[1:])}
    if "ports" in ship:
        agg = {}
        for p_, ser in ship["ports"].items():
            for w, v, n in ser:
                agg[dt.date.fromisoformat(w)] = agg.get(dt.date.fromisoformat(w), 0) + v
        F["Tanker imports at India's refinery ports, weekly change"] = {w: math.log((agg[w] + 1) / (agg[p_] + 1)) for p_, w in zip(sorted(agg), sorted(agg)[1:])}
    if "exporters" in ship:
        agg = {}
        for c in ("SAU", "IRQ", "ARE", "KWT", "QAT", "IRN"):
            for w, v in ship["exporters"].get(c, []):
                agg[dt.date.fromisoformat(w)] = agg.get(dt.date.fromisoformat(w), 0) + v
        F["Gulf producers' tanker exports, weekly change"] = {w: math.log((agg[w] + 1) / (agg[p_] + 1)) for p_, w in zip(sorted(agg), sorted(agg)[1:])}
    # align week keys to Monday dates (duckdb week starts Monday)
    def norm(d):
        return {(k if isinstance(k, dt.date) else k.date()) - dt.timedelta((k if isinstance(k, dt.date) else k.date()).weekday()): v for k, v in d.items()}
    RN = norm(RN); R = {s: norm(v) for s, v in R.items()}; F = {k: norm(v) for k, v in F.items()}
    rows = []
    for s in syms:
        r = R.get(s, {})
        ws = sorted(set(r) & set(RN))
        if len(ws) < 150:
            continue
        y = np.array([r[w] for w in ws]); xm = np.array([RN[w] for w in ws])
        b_m, t_m, _, _ = nw_slope(y, xm, 2)
        rec = dict(symbol=s, name=names.get(s, s), group="Oil & gas" if s in oil_syms else CONSUMERS.get(s, ""), weeks=len(ws), beta_nifty=round(b_m, 2), t_nifty=round(t_m, 2), factors={})
        resid = y - b_m * xm
        for fname, fs in F.items():
            ww = [w for w in ws if w in fs]
            if len(ww) < 100:
                continue
            idx = [ws.index(w) for w in ww]
            x = np.array([fs[w] for w in ww]); e = resid[idx]
            x = (x - x.mean()) / x.std()
            b, tt, r2, n = nw_slope(e, x, 2)
            # lead: factor this week -> stock's Nifty-adjusted return next week
            nxt = {ws[i]: resid[i + 1] for i in range(len(ws) - 1) if (ws[i + 1] - ws[i]).days == 7}
            wl = [w for w in ww if w in nxt]
            bl, tl, _, nl = nw_slope(np.array([nxt[w] for w in wl]), np.array([(fs[w] - np.mean([fs[v] for v in wl])) / np.std([fs[v] for v in wl]) for w in wl]), 2) if len(wl) > 100 else (None, None, None, 0)
            rec["factors"][fname] = dict(b=round(b * 100, 2), t=round(tt, 2), n=n, lead_b=None if bl is None else round(bl * 100, 2), lead_t=None if tl is None else round(tl, 2))
            add("oil_factor", f"{s}: {fname}", "same-week excess % per 1 sd", b * 100, tt, n, symbol=s)
            if tl is not None:
                add("oil_lead", f"{s}: {fname} (next week)", "next-week excess % per 1 sd", bl * 100, tl, nl, symbol=s)
        rows.append(rec)
    # monthly beta to Brent (World Bank) and to the Indian basket where available
    if ex("wb_pinksheet"):
        br = dict(con.execute(f"select month, price from {T('wb_pinksheet')} where commodity = 'Crude oil, Brent'").fetchall())
        mp = {}
        for s, m, c in con.execute(f"""select symbol, strftime(date, '%Y-%m'), arg_max(ac, date) from adj where symbol in ({",".join("'" + x + "'" for x in syms)}) group by 1, 2""").fetchall():
            mp.setdefault(s, {})[m] = c
        nm = dict(con.execute("select strftime(date, '%Y-%m'), arg_max(close, date) from ixc where index = 'Nifty 50' group by 1").fetchall())
        bm = sorted(br)
        brr = {bm[i]: math.log(br[bm[i]] / br[bm[i - 1]]) for i in range(1, len(bm)) if br[bm[i - 1]]}
        for rec in rows:
            s = rec["symbol"]; ms = sorted(mp.get(s, {}))
            ret = {ms[i]: math.log(mp[s][ms[i]] / mp[s][ms[i - 1]]) - math.log(nm[ms[i]] / nm[ms[i - 1]]) for i in range(1, len(ms)) if ms[i] in nm and ms[i - 1] in nm}
            com = [m for m in ret if m in brr]
            if len(com) >= 36:
                b, tt, r2, n = nw_slope(np.array([ret[m] for m in com]), np.array([brr[m] for m in com]), 2)
                rec["brent_beta"] = round(b, 3); rec["brent_t"] = round(tt, 2); rec["brent_months"] = n
                add("oil_brent", f"{s}: monthly excess return vs Brent % change", "beta", b, tt, n, symbol=s)
    # BH across the oil pool
    ps = sorted([(i, r["p"]) for i, r in enumerate(TESTS) if r["p"] is not None], key=lambda x: x[1])
    m = len(ps); cut = 0
    for k, (i, p_) in enumerate(ps, 1):
        if p_ <= 0.10 * k / m:
            cut = k
    keep = {i for i, _ in ps[:cut]}
    for i, r in enumerate(TESTS):
        r["fdr_pass"] = i in keep
    out["stocks"] = rows
    out["factors"] = list(F)
    out["tests"] = dict(n=m, survivors=cut, findings=sorted([r for r in TESTS if r["fdr_pass"]], key=lambda r: -abs(r["t"] or 0))[:40])
    # weekly correlation matrix among oil & gas names (last 3 years)
    og = [r["symbol"] for r in rows if r["group"] == "Oil & gas"]
    w3 = [w for w in sorted(RN) if w >= weeks[-1] - dt.timedelta(days=3 * 365)]
    mat = []
    for a in og:
        mat.append([round(float(np.corrcoef([R[a].get(w, np.nan) for w in w3 if w in R[a] and w in R[b]], [R[b].get(w, np.nan) for w in w3 if w in R[a] and w in R[b]])[0, 1]), 2)
                    if sum(1 for w in w3 if w in R[a] and w in R[b]) > 50 else None for b in og])
    out["corr"] = dict(symbols=og, matrix=mat, weeks=len(w3))
    # Hormuz shock: first 2026 week when tanker transits fell below half their trailing 8-week mean
    if "choke" in ship and "Strait of Hormuz" in ship["choke"]:
        hz = ship["choke"]["Strait of Hormuz"]
        shock = None
        for i in range(8, len(hz)):
            base = np.mean([x[1] for x in hz[i - 8:i]])
            if hz[i][0] >= "2025-06-01" and base > 0 and hz[i][1] < 0.5 * base:
                shock = hz[i][0]; break
        if shock:
            d0 = dt.date.fromisoformat(shock)
            ev = []
            for s in syms:
                ser = sorted((d, v) for d, v in con.execute("select date, ac from adj where symbol = ? and date between ? and ?", [s, d0 - dt.timedelta(10), d0 + dt.timedelta(120)]).fetchall())
                nser = dict(con.execute("select date, close from ixc where index = 'Nifty 50' and date between ? and ?", [d0 - dt.timedelta(10), d0 + dt.timedelta(120)]).fetchall())
                pre = [x for x in ser if x[0] < d0]
                if not pre or len(ser) < 30:
                    continue
                b0 = pre[-1]; post = [x for x in ser if x[0] >= d0]
                def at(k):
                    if len(post) <= k:
                        return None
                    d1, v1 = post[k]
                    return round(((v1 / b0[1]) / (nser.get(d1, np.nan) / nser.get(b0[0], np.nan)) - 1) * 100, 1)
                ev.append([s, names.get(s, s), "Oil & gas" if s in oil_syms else CONSUMERS.get(s, ""), at(4), at(19), at(59)])
            ev.sort(key=lambda r: -(r[4] if r[4] is not None else -999))
            out["hormuz_shock"] = dict(week=shock, rows=ev)
    # ---------------- price series for charts
    pr = {}
    if ex("wb_pinksheet"):
        for c_ in ("Crude oil, Brent", "Crude oil, Dubai", "Liquefied natural gas, Japan", "Natural gas, US"):
            pr[c_] = [[m, v] for m, v in con.execute(f"select month, price from {T('wb_pinksheet')} where commodity = ? and month >= '2015-01' order by month", [c_]).fetchall()]
    if ex("cboe_vol"):
        pr["OVX"] = [[str(w)[:10], round(v, 2)] for w, v in con.execute(f"select date_trunc('week', date) w, avg(close) from {T('cboe_vol')} where index = 'OVX' and date >= '2015-01-01' group by 1 order by 1").fetchall()]
    if ex("ecb_fx"):
        pr["USD/INR"] = [[str(w)[:10], round(v, 3)] for w, v in con.execute(f"""select date_trunc('week', date) w, avg(r) from (select date, max(case when currency = 'INR' then per_eur end) / max(case when currency = 'USD' then per_eur end) r
                                                                                  from {T('ecb_fx')} where date >= '2015-01-01' group by 1) group by 1 order by 1""").fetchall()]
    out["prices"] = pr
    # ---------------- universe scan: which liquid stocks co-move with shipping and oil factors
    liq = [r[0] for r in con.execute("""select symbol from (select symbol, avg(value) v from pe where date >= current_date - 365 group by 1) order by v desc limit 500""").fetchall()]
    pxu = weekly_prices(liq)
    Ru = {sy: norm(wret(pxu.get(sy, {}))) for sy in liq}
    scan = []
    for fname, fs in F.items():
        for sy in liq:
            r = Ru.get(sy, {})
            ws = sorted(set(r) & set(RN) & set(fs))
            if len(ws) < 100:
                continue
            y = np.array([r[w] for w in ws]); xm = np.array([RN[w] for w in ws]); x = np.array([fs[w] for w in ws])
            bm = np.polyfit(xm, y, 1)[0]; e = y - bm * xm
            x = (x - x.mean()) / x.std()
            b, tt, _, n = nw_slope(e, x, 2)
            nxt = [(ws[i], e[i + 1]) for i in range(len(ws) - 1) if (ws[i + 1] - ws[i]).days == 7]
            bl, tl, _, nl = nw_slope(np.array([v for _, v in nxt]), np.array([x[ws.index(w)] for w, _ in nxt]), 2) if len(nxt) > 100 else (None, None, None, 0)
            scan.append(dict(symbol=sy, factor=fname, b=b * 100, t=tt, n=n, lb=None if bl is None else bl * 100, lt=tl, p=t.pval(tt), lp=t.pval(tl)))
    pool = [(i, "p", r["p"]) for i, r in enumerate(scan) if r["p"] is not None] + [(i, "lp", r["lp"]) for i, r in enumerate(scan) if r["lp"] is not None]
    pool.sort(key=lambda x: x[2]); mm = len(pool); cut = 0
    for k, (_, _, p_) in enumerate(pool, 1):
        if p_ <= 0.10 * k / mm:
            cut = k
    surv = pool[:cut]
    top = []
    for i, kind, p_ in surv:
        r = scan[i]
        top.append(dict(symbol=r["symbol"], name=names.get(r["symbol"], r["symbol"]), factor=r["factor"], timing="same week" if kind == "p" else "next week",
                        b=round(r["b"] if kind == "p" else r["lb"], 2), t=round(r["t"] if kind == "p" else r["lt"], 2), n=r["n"]))
    out["universe_scan"] = dict(stocks=len(liq), tests=mm, survivors=cut, top=sorted(top, key=lambda r: -abs(r["t"]))[:60],
                                best_by_factor={f_: sorted([dict(symbol=r["symbol"], b=round(r["b"], 2), t=round(r["t"], 2)) for r in scan if r["factor"] == f_], key=lambda r: -abs(r["t"]))[:8] for f_ in F})
    print("universe scan", len(liq), "stocks", mm, "tests", cut, "survive", flush=True)
    out["ownership"] = [dict(symbol=a, text=b, source=c) for a, b, c in OWNERSHIP]
    out["consumers"] = CONSUMERS
    out["method"] = __doc__.strip()
    os.makedirs(os.path.join(WH, "oil_factor_tests"), exist_ok=True)
    cols = ["family", "test", "metric", "value", "t", "p", "n", "fdr_pass"]
    pq.write_table(pa.table({c: [r.get(c) for r in TESTS] for c in cols}), os.path.join(WH, "oil_factor_tests", "all.parquet"), compression="zstd")
    json.dump(out, open(os.path.join(ROOT, "site", "db", "oil.json"), "w"), default=str, separators=(",", ":"))
    print("oil.json", os.path.getsize(os.path.join(ROOT, "site", "db", "oil.json")) // 1024, "KB; tests", m, "survive", cut)
    for r in out["tests"]["findings"][:25]:
        print("  ", r["test"][:80], r["value"], r["t"])
    print("validation", ship.get("validation"))
    print("hormuz", out.get("hormuz_shock", {}).get("week"), (out.get("hormuz_shock") or {}).get("rows", [])[:5])


if __name__ == "__main__":
    main()
