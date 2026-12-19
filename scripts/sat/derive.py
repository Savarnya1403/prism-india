#!/usr/bin/env python3
"""Build site/db/sat.json from the satellite warehouse tables (sat_obs, sat_fires, cwc_reservoirs)."""
import datetime as dt, json, math, os, statistics as st, sys, urllib.parse
import duckdb
sys.path.insert(0, os.path.dirname(__file__))
from sites import SITES, THEMES
import engine
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
con = duckdb.connect()
MET = ["water_km2", "roof_km2", "dark_km2", "panel_km2", "bare_km2", "ndvi_mean", "veg_share"]
CWC_NAME = {"bhakra": "GOBIND SAGAR", "sardar_sarovar": "SARDAR", "indira_sagar": "INDIRA SAGAR", "nagarjuna_sagar": "NAGARJUNA", "srisailam": "SRISAILAM",
            "hirakud": "HIRAKUD", "tehri": "TEHRI", "koyna": "KOYNA", "ukai": "UKAI", "mettur": "METTUR"}
GOOD = 0.6  # minimum clear-pixel share for an observation to count in signals


def pearson(a, b):
    if len(a) < 6:
        return None
    ma, mb = st.mean(a), st.mean(b)
    sa = math.sqrt(sum((x - ma) ** 2 for x in a)); sb = math.sqrt(sum((y - mb) ** 2 for y in b))
    return round(sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb), 3) if sa and sb else None


def signals(rows, m, months=None):
    g = [r for r in rows if r["valid_share"] >= GOOD and r[m] is not None and (not months or int(r["month"][5:]) in months)]
    if not g:
        return {}
    last = g[-1]; mo = last["month"][5:]
    prior = [r[m] for r in g if r["month"][5:] == mo and r["month"] < last["month"]]
    yago = next((r[m] for r in g if r["month"] == f"{int(last['month'][:4]) - 1}-{mo}"), None)
    z = None
    if len(prior) >= 3 and st.pstdev(prior) > 0:
        z = round((last[m] - st.mean(prior)) / st.pstdev(prior), 2)
    first = g[0]
    return dict(latest=last[m], month=last["month"], date=last["date"], yoy=round(last[m] - yago, 4) if yago is not None else None,
                yoy_pct=round((last[m] / yago - 1) * 100, 1) if yago else None, z=z, n_same_month=len(prior),
                first=first[m], first_month=first["month"], since_first=round(last[m] - first[m], 4))


def main():
    obs = con.execute(f"select * from read_parquet('{WH}/sat_obs/*.parquet') order by site, month").fetch_df().to_dict("records")
    by = {}
    for r in obs:
        r["date"] = str(r["date"])
        if r["ndvi_mean"] is not None and not -1 <= r["ndvi_mean"] <= 1:  # physically impossible; drop the value
            r["ndvi_mean"] = None
        by.setdefault(r["site"], []).append(r)
    cwc = []
    if os.path.exists(f"{WH}/cwc_reservoirs/all.parquet"):
        cwc = con.execute(f"select * from read_parquet('{WH}/cwc_reservoirs/all.parquet') order by date").fetch_df().to_dict("records")
        for r in cwc:
            r["date"] = str(r["date"])[:10]
    sites = []
    for sid, theme, name, lat, lon, km in SITES:
        rows = by.get(sid, [])
        m = THEMES[theme]["metric"]
        b = engine.bbox(lat, lon, km)
        stac = engine.STAC + "?" + urllib.parse.urlencode({"collections": "sentinel-2-l2a", "bbox": ",".join(f"{x:.4f}" for x in b), "sortby": "-properties.datetime", "limit": 10})
        img = {t: json.load(open(os.path.join(ROOT, "site", "sat", f"{sid}_{t}.json")))["date"] for t in ("first", "last") if os.path.exists(os.path.join(ROOT, "site", "sat", f"{sid}_{t}.json"))}
        s = dict(id=sid, theme=theme, name=name, lat=lat, lon=lon, km=km, metric=m, unit=THEMES[theme]["unit"], stac=stac, img=img, n=len(rows),
                 n_good=sum(1 for r in rows if r["valid_share"] >= GOOD),
                 series={k: [r[k] if k in ("month", "date") else (None if r[k] is None else round(float(r[k]), 4)) for r in rows] for k in ["month", "date", "valid_share"] + MET},
                 sig=signals(rows, m, THEMES[theme].get("months")), months=THEMES[theme].get("months"))
        # validation against CWC weekly bulletins (nearest bulletin within 7 days of the scene)
        if theme == "reservoir" and cwc and sid in CWC_NAME:
            ser = [c for c in cwc if c["reservoir"].startswith(CWC_NAME[sid])]
            pairs = []
            for r in rows:
                if r["valid_share"] < 0.9:
                    continue
                d = dt.date.fromisoformat(r["date"])
                near = min(ser, key=lambda c: abs((dt.date.fromisoformat(c["date"]) - d).days), default=None)
                if near and abs((dt.date.fromisoformat(near["date"]) - d).days) <= 7:
                    pairs.append((r["water_km2"], near["pct_live"], r["date"], near["date"]))
            s["cwc"] = dict(name=ser[0]["reservoir"] if ser else None, series=[[c["date"], c["pct_live"], c["pct_live_last_year"], c["pct_live_normal"]] for c in ser],
                            pairs=[[round(a, 2), b_, c_, d_] for a, b_, c_, d_ in pairs], r=pearson([p[0] for p in pairs], [p[1] for p in pairs]))
        sites.append(s)
    # national CWC storage per bulletin
    nat = {}
    for c in cwc:
        x = nat.setdefault(c["date"], [0, 0, 0])
        x[0] += c["live_bcm"]; x[1] += c["live_cap_bcm"]; x[2] += 1
    national = [[d, round(v[0], 2), round(v[1], 2), v[2], round(v[0] / v[1] * 100, 1)] for d, v in sorted(nat.items()) if v[1]]
    latest_cwc = [c for c in cwc if cwc and c["date"] == cwc[-1]["date"]]
    # fires
    fires = {}
    if os.path.exists(f"{WH}/sat_fires"):
        F = f"read_parquet('{WH}/sat_fires/*.parquet')"
        span = con.execute(f"select min(acq_date), max(acq_date), count(*) from {F}").fetchone()
        last7 = con.execute(f"select state, count(*) n, round(sum(frp)) frp from {F} where acq_date::date > (select max(acq_date)::date from {F}) - 7 group by 1 order by 2 desc").fetchall()
        daily = con.execute(f"select acq_date, count(*) from {F} group by 1 order by 1").fetchall()
        daily_state = con.execute(f"select acq_date, state, count(*) from {F} group by 1,2 order by 1").fetchall()
        # persistent hotspots: same ~1 km cell seen on 3+ distinct days -> likely industrial or coal-seam fires, not crop burning
        hot = con.execute(f"""select round(latitude,2) la, round(longitude,2) lo, any_value(state) st, count(distinct acq_date) ndays, count(*) n, round(avg(frp),1) mfrp
                              from {F} group by 1,2 having count(distinct acq_date) >= 3 order by ndays desc, n desc limit 40""").fetchall()
        in_site = []
        for sid, theme, name, lat, lon, km in SITES:
            bb = engine.bbox(lat, lon, km)
            n = con.execute(f"select count(*) from {F} where longitude between {bb[0]} and {bb[2]} and latitude between {bb[1]} and {bb[3]}").fetchone()[0]
            if n:
                in_site.append([sid, name, n])
        fires = dict(first=str(span[0]), last=str(span[1]), n=span[2], last7=[list(x) for x in last7], daily=[[str(d), n] for d, n in daily],
                     daily_state=[[str(d), s_, n] for d, s_, n in daily_state], hotspots=[list(h) for h in hot], in_site=in_site,
                     source="https://firms.modaps.eosdis.nasa.gov/active_fire/")
    flat = [[r["site"], r["theme"], r["month"], r["date"], r["valid_share"]] + [None if r[k] is None else round(float(r[k]), 4) for k in MET] for r in obs]
    out = dict(as_of=dt.date.today().isoformat(), themes=THEMES, sites=sites, cwc=dict(national=national, latest=[[c["reservoir"], c["pct_live"], c["pct_live_last_year"], c["pct_live_normal"], c["live_bcm"], c["live_cap_bcm"]] for c in latest_cwc],
               date=cwc[-1]["date"] if cwc else None, n_rows=len(cwc), n_bulletins=len(national), source="https://rsms.cwc.gov.in/"),
               fires=fires, flat_cols=["site", "theme", "month", "date", "valid_share"] + MET, flat=flat, method=engine.__doc__)
    up = os.path.join(ROOT, "data", "sat_urban.json")
    if os.path.exists(up):
        out["urban"] = json.load(open(up))
        out["urban"]["metros"].sort(key=lambda m: -m["new_ha"])
    json.dump(out, open(os.path.join(ROOT, "site", "db", "sat.json"), "w"), separators=(",", ":"), default=str)
    print("sat.json", os.path.getsize(os.path.join(ROOT, "site", "db", "sat.json")) // 1024, "KB; obs", len(obs), "cwc", len(cwc), "fires", fires.get("n"))


if __name__ == "__main__":
    main()
