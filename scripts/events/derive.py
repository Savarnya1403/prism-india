#!/usr/bin/env python3
"""Build site/db/events.json and warehouse/events_daily (a modelling-ready daily feature table).

events_daily columns: date, protests, demonstrations, strikes, blockades, riots, violence, coercion, transport_protests,
  protest_articles, goldstein_mean, tone_mean, quakes_m4, fires_viirs, nifty_ret_pct, nifty_next_ret_pct
CAMEO codes (GDELT): 14x protest (141 demonstrate, 143 strike/boycott, 144 obstruct/blockade, 145 riot), 17 coerce,
18-20 assault/fight/mass violence. Counts are distinct GDELT events located in India; GDELT is machine-coded from news,
so levels carry media-coverage bias; use changes and z-scores.
"""
import datetime as dt, json, math, os, re, statistics as st
import duckdb, pyarrow as pa, pyarrow.parquet as pq
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
con = duckdb.connect()
T = lambda t: f"read_parquet('{WH}/{t}/*.parquet')"
ex = lambda t: os.path.exists(os.path.join(WH, t)) and any(f.endswith(".parquet") for f in os.listdir(os.path.join(WH, t)))
TRANSPORT = r"(^|[-/_.])(rail-roko|railway|railways|train|trains|highway|highways|blockade|blockades|roadblock|road-blockade|chakka-jam|rasta-roko|rail|truckers|transport-strike|bus-strike|toll-plaza)([-/_.]|$)"
AIRLINE_CODES = {"IGO": "IndiGo", "AIC": "Air India", "AXB": "Air India Express", "AKJ": "Akasa Air", "SEJ": "SpiceJet", "LLR": "Alliance Air", "SDG": "Star Air",
                 "FLY": "Fly91"}


def tstat(xs):
    if len(xs) < 5:
        return None
    s = st.stdev(xs)
    return round(st.mean(xs) / (s / math.sqrt(len(xs))), 2) if s else None


def main():
    out = dict(as_of=dt.date.today().isoformat())
    # ---------------- GDELT
    if ex("gdelt_in"):
        G = T("gdelt_in")
        con.execute(f"create or replace temp table g as select * from {G} where date >= (select min(date) + 3 from (select distinct date from {G} order by date desc limit 2600))")  # fetched window only (GDELT also dates old events that articles mention)
        span = con.execute("select min(date), max(date), count(*), count(distinct date) from g").fetchone()
        daily = con.execute(f"""select date,
            count(*) filter (where root='14') protests, count(*) filter (where code like '141%') demonstrations,
            count(*) filter (where code like '143%') strikes, count(*) filter (where code like '144%') blockades,
            count(*) filter (where code like '145%') riots, count(*) filter (where root in ('18','19','20')) violence,
            count(*) filter (where root='17') coercion,
            count(*) filter (where root='14' and regexp_matches(lower(url), '{TRANSPORT}')) transport_protests,
            sum(articles) filter (where root='14') protest_articles, round(avg(goldstein),3) goldstein_mean, round(avg(tone),3) tone_mean, count(*) events
            from g group by 1 order by 1""").fetchall()
        cols = ["date", "protests", "demonstrations", "strikes", "blockades", "riots", "violence", "coercion", "transport_protests", "protest_articles", "goldstein_mean", "tone_mean", "events"]
        D = [dict(zip(cols, r)) for r in daily]
        last = span[1]
        by_state = con.execute(f"""select state, count(*) filter (where root='14') p, count(*) filter (where code like '144%') b, count(*) filter (where code like '143%') s,
            count(*) filter (where root in ('18','19','20')) v from g where date > ?::date - 30 and state <> '' and state <> 'India' group by 1 order by 2 desc limit 20""", [last]).fetchall()
        prev = dict(con.execute("""select state, count(*) filter (where root='14') from g where date > ?::date - 60 and date <= ?::date - 30 group by 1""", [last, last]).fetchall())
        top_tr = con.execute(f"""select date, code, state, articles, url from g where root='14' and regexp_matches(lower(url), '{TRANSPORT}') and date > ?::date - 30
                                 qualify row_number() over (partition by url order by articles desc) = 1 order by articles desc limit 25""", [last]).fetchall()
        top_p = con.execute("""select date, code, state, articles, url from g where root='14' and date > ?::date - 7
                               qualify row_number() over (partition by url order by articles desc) = 1 order by articles desc limit 25""", [last]).fetchall()
        out["gdelt"] = dict(first=str(span[0]), last=str(last), events=span[2], days=span[3], daily=[[str(d["date"])] + [d[c] for c in cols[1:]] for d in D], daily_cols=cols,
                            by_state=[[s_, p, b, sk, v, prev.get(s_)] for s_, p, b, sk, v in by_state], top_transport=[[str(a), b, c, d, e] for a, b, c, d, e in top_tr],
                            top_protests=[[str(a), b, c, d, e] for a, b, c, d, e in top_p], source="https://www.gdeltproject.org/data.html")
    else:
        D = []
    # ---------------- market join + feature table
    nifty = dict(con.execute(f"select date, close from {T('nse_indices')} where \"index\"='Nifty 50'").fetchall())
    nd = sorted(nifty)
    ret = {nd[i]: (nifty[nd[i]] / nifty[nd[i - 1]] - 1) * 100 for i in range(1, len(nd))}
    nxt = {nd[i]: ret.get(nd[i + 1]) for i in range(len(nd) - 1)}
    quakes = dict(con.execute(f"select time::date, count(*) from {T('usgs_quakes')} where mag >= 4 group by 1").fetchall()) if ex("usgs_quakes") else {}
    fires = dict(con.execute(f"select acq_date::date, count(*) from {T('sat_fires')} group by 1").fetchall()) if ex("sat_fires") else {}
    feat = []
    for d in D:
        dd = d["date"]
        feat.append(dict(d, quakes_m4=quakes.get(dd, 0), fires_viirs=fires.get(dd), nifty_ret_pct=round(ret[dd], 3) if dd in ret else None,
                         nifty_next_ret_pct=round(nxt[dd], 3) if nxt.get(dd) is not None else None))
    if feat:
        fc = list(feat[0].keys())
        os.makedirs(os.path.join(WH, "events_daily"), exist_ok=True)
        pq.write_table(pa.table({c: [r[c] for r in feat] for c in fc}), os.path.join(WH, "events_daily", "all.parquet"), compression="zstd")
        # event study: high-protest trading days (top decile of protest count vs trailing 60-day mean) -> next-day Nifty return
        rows = [r for r in feat if r["nifty_next_ret_pct"] is not None]
        for i, r in enumerate(rows):
            w = [x["protests"] for x in rows[max(0, i - 60):i]]
            r["_z"] = (r["protests"] - st.mean(w)) / st.pstdev(w) if len(w) >= 20 and st.pstdev(w) else None
        zs = [r for r in rows if r["_z"] is not None]
        study = {}
        if zs:
            cut = sorted(x["_z"] for x in zs)[int(len(zs) * 0.9)]
            hi = [r["nifty_next_ret_pct"] for r in zs if r["_z"] >= cut]; lo = [r["nifty_next_ret_pct"] for r in zs if r["_z"] < cut]
            study = dict(n_high=len(hi), n_rest=len(lo), mean_high=round(st.mean(hi), 3), mean_rest=round(st.mean(lo), 3),
                         diff=round(st.mean(hi) - st.mean(lo), 3), t_high=tstat(hi), z_cut=round(cut, 2))
            pairs = [(r["_z"], r["nifty_next_ret_pct"]) for r in zs]
            mx, my = st.mean(p[0] for p in pairs), st.mean(p[1] for p in pairs)
            cov = sum((a - mx) * (b - my) for a, b in pairs); va = sum((a - mx) ** 2 for a, _ in pairs); vb = sum((b - my) ** 2 for _, b in pairs)
            study["corr"] = round(cov / math.sqrt(va * vb), 3) if va and vb else None
        out["features"] = dict(cols=fc, rows=[[str(r[c]) if c == "date" else r[c] for c in fc] for r in feat], study=study)
    # ---------------- DGCA
    if ex("dgca_share"):
        sh = con.execute(f"select month, airline, value from {T('dgca_share')} where metric='share' order by month").fetchall()
        px = con.execute(f"select month, sum(value) from {T('dgca_share')} where metric='pax' group by 1 order by 1").fetchall()
        canc = con.execute(f"select month, airline, value from {T('dgca_cancel')} order by month").fetchall()
        otpa = con.execute(f"select month, name, value from {T('dgca_otp_airline')} order by month").fetchall()
        otpp = con.execute(f"select month, name, value from {T('dgca_otp_airport')} order by month").fetchall()
        # IndiGo (INDIGO) monthly price return vs change in IndiGo share
        ind = con.execute(f"""select strftime(date, '%Y-%m') m, last(close order by date) from {T('nse_equity')} where symbol='INDIGO' and series='EQ' and date >= '2023-12-01' group by 1 order by 1""").fetchall()
        out["dgca"] = dict(share=[list(x) for x in sh], pax=[[m, round(v, 2)] for m, v in px], cancel=[list(x) for x in canc], otp_airline=[list(x) for x in otpa],
                           otp_airport=[list(x) for x in otpp], indigo_px=[[m, round(v, 2)] for m, v in ind],
                           source="https://www.dgca.gov.in/digigov-portal/ (monthly domestic traffic reports, public S3 mirror)")
    # ---------------- OpenSky
    if ex("opensky_snap"):
        snaps = con.execute(f"select ts, count(*), count(*) filter (where not on_ground) from {T('opensky_snap')} group by 1 order by 1").fetchall()
        lastts = snaps[-1][0]
        by_al = con.execute(f"select airline, count(*) from {T('opensky_snap')} where ts = ? and not on_ground group by 1 order by 2 desc", [lastts]).fetchall()
        out["opensky"] = dict(snapshots=[[str(a), b, c] for a, b, c in snaps], latest=str(lastts),
                              by_airline=[[AIRLINE_CODES.get(a, a or "unknown/other"), a, n] for a, n in by_al if a][:15],
                              source="https://opensky-network.org/ (ADS-B state vectors, anonymous API)")
    # ---------------- hazards
    if ex("usgs_quakes"):
        out["quakes"] = dict(annual=[list(x) for x in con.execute(f"select year(time), count(*) filter (where mag>=4), count(*) filter (where mag>=5), max(mag) from {T('usgs_quakes')} group by 1 order by 1").fetchall()],
                             big=[[str(a), b, c, d] for a, b, c, d in con.execute(f"select time::date, mag, place, url from {T('usgs_quakes')} where mag >= 5.5 order by time desc limit 15").fetchall()],
                             source="https://earthquake.usgs.gov/fdsnws/event/1/")
    if ex("gdacs_in"):
        out["gdacs"] = dict(events=[[str(a)[:10], b, c, d, e] for a, b, c, d, e in con.execute(f"select start, type, name, alert, url from {T('gdacs_in')} order by start desc").fetchall()],
                            source="https://www.gdacs.org/")
    if ex("nse_deals"):
        out["deals"] = dict(rows=[[str(a), b, c, d, e, f, g_] for a, b, c, d, e, f, g_ in con.execute(f"""select date, kind, symbol, client, side, qty, price from {T('nse_deals')}
                                  order by date desc, qty*price desc limit 60""").fetchall()], n=con.execute(f"select count(*) from {T('nse_deals')}").fetchone()[0],
                            source="https://nsearchives.nseindia.com/content/equities/bulk.csv")
    if ex("agmark"):
        out["mandi"] = dict(n=con.execute(f"select count(*) from {T('agmark')}").fetchone()[0],
                            latest=[list(x) for x in con.execute(f"""select commodity, count(*), round(median(modal_price)), min(date)::varchar, max(date)::varchar from {T('agmark')}
                                    group by 1 order by 2 desc limit 15""").fetchall()], source="https://www.data.gov.in/resource/current-daily-price-various-commodities-various-markets-mandi")
    json.dump(out, open(os.path.join(ROOT, "site", "db", "events.json"), "w"), separators=(",", ":"), default=str)
    print("events.json", os.path.getsize(os.path.join(ROOT, "site", "db", "events.json")) // 1024, "KB", {k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in out.items()})


if __name__ == "__main__":
    main()
