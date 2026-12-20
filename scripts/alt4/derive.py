#!/usr/bin/env python3
"""NASA FIRMS VIIRS (Suomi NPP) fire archive for India, 2012 onward -> site/db/fires.json, warehouse/firms_state_month.

Detections are assigned to the nearest 0.25-degree cell of IMD's land grid and grouped by state with the same Natural Earth
admin-1 mapping used for rainfall and MODIS (grouping only). FIRMS 'type': 0 presumed vegetation fire, 2 other static land
source (industrial heat: steel, refineries, gas flares, kilns), 3 offshore. Counts are detections (375 m pixels), not fires.
  - crop-residue burning: vegetation detections in Punjab and Haryana, 1 Oct - 30 Nov, each year
  - national vegetation fires by month (seasonality) and year
  - static industrial sources: monthly detections and fire radiative power (FRP, MW) by state; persistent hotspots
"""
import datetime as dt, json, os, sys
import numpy as np, duckdb, pyarrow as pa, pyarrow.parquet as pq
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
sys.path.insert(0, os.path.join(ROOT, "scripts", "wh"))
from imd_rain import states_map
con = duckdb.connect()


def main():
    F = f"read_parquet('{WH}/firms_viirs/*.parquet')"
    f0 = sorted(os.listdir(os.path.join(WH, "imd_rain_grid")))[-1]
    cells = con.execute(f"select distinct lat, lon from read_parquet('{WH}/imd_rain_grid/{f0}')").fetchall()
    ul, uo = sorted({c[0] for c in cells}), sorted({c[1] for c in cells})
    gm = states_map(np.array(ul), np.array(uo))
    li, oi = {round(v, 3): i for i, v in enumerate(ul)}, {round(v, 3): j for j, v in enumerate(uo)}
    rows = [(round(a, 3), round(b, 3), gm[(li[round(a, 3)], oi[round(b, 3)])]) for a, b in cells if (li.get(round(a, 3)), oi.get(round(b, 3))) in gm]
    con.execute("create temp table cs (lat double, lon double, state varchar)")
    con.executemany("insert into cs values (?, ?, ?)", rows)
    lat0, lon0 = min(ul), min(uo)
    con.execute(f"""create temp table fx as select f.*, round({lat0} + round((latitude - {lat0}) / 0.25) * 0.25, 3) glat, round({lon0} + round((longitude - {lon0}) / 0.25) * 0.25, 3) glon from {F} f""")
    con.execute("create temp table fs as select fx.*, cs.state from fx left join cs on cs.lat = fx.glat and cs.lon = fx.glon")
    n_all, n_state = con.execute("select count(*), count(state) from fs").fetchone()
    print("firms detections", n_all, "assigned to a state", n_state)
    out = dict(source="https://firms.modaps.eosdis.nasa.gov/country/", detections=n_all, assigned=n_state)
    out["by_year"] = con.execute("""select year(acq_date), count(*), sum((type = 0)::int), sum((type = 2)::int), sum((type = 3)::int) from fs group by 1 order by 1""").fetchall()
    out["stubble"] = con.execute("""select year(acq_date), sum((state = 'Punjab')::int), sum((state = 'Haryana')::int) from fs
                                    where type = 0 and month(acq_date) in (10, 11) group by 1 order by 1""").fetchall()
    out["season"] = con.execute("""select month(acq_date), round(count(*) / count(distinct year(acq_date))) from fs where type = 0 group by 1 order by 1""").fetchall()
    out["veg_states"] = con.execute("""select state, count(*) n, round(count(*) / count(distinct year(acq_date))) per_year from fs where type = 0 and state is not null group by 1 order by 2 desc limit 15""").fetchall()
    out["industrial_month"] = [[str(m)[:7], n, round(frp or 0)] for m, n, frp in con.execute("""select date_trunc('month', acq_date) m, count(*), sum(frp) from fs where type = 2 group by 1 order by 1""").fetchall()]
    out["industrial_states"] = con.execute("""select state, count(*), round(sum(frp)), round(count(*) / count(distinct year(acq_date))) from fs where type = 2 and state is not null group by 1 order by 2 desc limit 15""").fetchall()
    hot = con.execute("""select round(latitude, 1) la, round(longitude, 1) lo, count(*) n, round(sum(frp)) frp, count(distinct year(acq_date)) yrs, min(state)
                         from fs where type = 2 group by 1, 2 having count(distinct year(acq_date)) >= 10 order by n desc limit 40""").fetchall()
    out["hotspots"] = [list(h) for h in hot]
    # monthly state table for the warehouse
    os.makedirs(os.path.join(WH, "firms_state_month"), exist_ok=True)
    con.execute(f"""copy (select date_trunc('month', acq_date) as "month", coalesce(state, 'Unassigned') state, type, count(*) detections, round(sum(frp), 1) frp_mw
                          from fs group by 1, 2, 3 order by 1, 2, 3) to '{WH}/firms_state_month/all.parquet' (format parquet, compression zstd)""")
    json.dump(out, open(os.path.join(ROOT, "site", "db", "fires.json"), "w"), default=str, separators=(",", ":"))
    print("fires.json", os.path.getsize(os.path.join(ROOT, "site", "db", "fires.json")) // 1024, "KB")
    print("stubble", out["stubble"]); print("industrial states", out["industrial_states"][:6]); print("hotspots", out["hotspots"][:5])


if __name__ == "__main__":
    main()
