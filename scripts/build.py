#!/usr/bin/env python3
"""Merge everything the site needs into site/atlas.json and site/notes.json."""
import json, os, collections, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
J = lambda *p: json.load(open(os.path.join(ROOT, *p)))
cat = J("data", "catalog.json")
live = J("data", "live.json")
latest = J("data", "latest.json")
fab = J("data", "fabmap.json")
notes = J("research", "notes.json")

aqi = live["series"].get("aqi")
if aqi:
    rows = [r for r in aqi["rows"] if r.get("avg") is not None]
    aqi["station_count"] = len(rows)
    aqi["city_count"] = len({(r["state"], r["city"]) for r in rows})
    aqi["rows"] = sorted(rows, key=lambda r: -r["avg"])

# attach latest snapshots to catalog assets by name
by_asset = collections.defaultdict(list)
for s in latest["snapshots"]:
    by_asset[s["asset"]].append(s)
names = {a["name"] for a in cat["assets"]}
missing = [k for k in by_asset if k not in names]
assert not missing, f"snapshot assets not in catalog: {missing}"
for a in cat["assets"]:
    a["snapshots"] = [s["title"] for s in by_asset.get(a["name"], [])]

out = dict(
    built_at=max(live["generated_at"], latest["generated_at"]),
    links_checked_at=cat["generated_at"],
    assets=cat["assets"],
    live=live["series"],
    live_errors=live["errors"],
    snapshots=latest["snapshots"],
    snapshot_series=latest.get("series", {}),
    snapshot_errors=latest.get("errors", []),
    fabmap=fab,
    notes=[{k: v for k, v in n.items() if k != "html"} for n in notes["notes"]],
    reference=dict(
        carbonarc_endpoint="https://api.carbonarc.co/v2/public-library/data-library",
        carbonarc_page="https://www.carbonarc.ai/explore-data", carbonarc_asset_count=88, carbonarc_india_assets=1,
        semianalysis_page="https://semianalysis.com/", semianalysis_api="https://semianalysis.com/wp-json/wp/v2/posts",
        rea_repo="https://github.com/morluto/rea"),
)
# ---- database manifest (row counts from the built site/db files)
def L(n):
    f = os.path.join(ROOT, "site", "db", n)
    return json.load(open(f)) if os.path.exists(f) else None
dbs = []
M = L("markets.json")
if M:
    dbs.append(dict(name="NSE markets", view="markets", rows=len(M["screener"]["rows"]) * M["sessions"], unit="stock-sessions",
                    detail=f"{len(M['screener']['rows']):,} stocks × {M['sessions']} sessions, {len(M['indices']['rows'])} indices, FII/DII positioning", asof=M["last_date"]))
F = L("funds.json")
if F:
    dbs.append(dict(name="Mutual funds", view="funds", rows=F["plans_total"], unit="plans", detail=f"{F['direct_growth']:,} direct-growth plans with 1M-3Y returns", asof=F["latest_date"]))
S = L("sectors.json")
if S:
    n = len((S.get("autos") or {}).get("oem_share", [])) + len((S.get("fuel_prices") or {}).get("rows", [])) + len((S.get("power") or {}).get("days", [])) * 720
    dbs.append(dict(name="Sectors", view="sectors", rows=n, unit="records", detail="FADA OEM shares, TRAI operators, CEA 2-minute grid data, PPAC daily prices, RBI rates", asof=(S.get("power") or {}).get("days", [{}])[-1].get("date")))
Mc = L("macro.json")
if Mc:
    n = len((Mc.get("trade_hs") or {}).get("rows", [])) * len((Mc.get("trade_hs") or {}).get("years", [])) + sum(len(r["points"]) for r in (Mc.get("worldbank") or {}).get("rows", [])) + sum(len(r) - 1 for r in (Mc.get("cpi_heat") or {}).get("rows", []))
    dbs.append(dict(name="Macro", view="macro", rows=n, unit="data points", detail="CPI by sub-group and state, IIP and GVA by industry, trade by HS chapter, World Bank WDI", asof=None))
Al = L("alt.json")
if Al:
    n = sum(len(v["views"]) for v in Al["attention"]["series"].values()) + sum(len(v["articles"]) for v in Al["news"]["series"].values())
    dbs.append(dict(name="Alternative data", view="alt", rows=n, unit="daily signals", detail="Wikipedia attention, GDELT news, App Store India charts", asof=Al["attention"]["end"]))
Dv = L("derivs.json")
if Dv:
    dbs.insert(1, dict(name="Derivatives", view="derivs", rows=Dv["fo_rows"], unit="F&O contract-days", detail=f"{Dv['underlyings']} underlyings × {Dv['sessions']} sessions, MWPL, ban list, participant volumes", asof=Dv["last_date"]))
Mo = L("monsoon.json")
if Mo:
    dbs.append(dict(name="Monsoon", view="monsoon", rows=Mo["grid_rows"], unit="IMD grid values", detail=f"0.25° daily rainfall {Mo['years'][0]}–{Mo['years'][1]}, states and all-India", asof=str(Mo["last_year"])))
Bs = L("bse.json")
if Bs:
    dbs.append(dict(name="BSE universe", view="markets", rows=Bs["rows_total"], unit="security-sessions", detail=f"{Bs['securities']:,} BSE securities", asof=Bs["last_date"]))
Wb = L("wb.json")
if Wb:
    dbs.append(dict(name="World Bank", view="macro", rows=Wb["datapoints"], unit="data points", detail=f"all {Wb['indicators']:,} WDI indicators for India", asof=None))
Wh = L("warehouse.json")
if Wh:
    out["warehouse"] = dict(rows=Wh["total_rows"], cells=Wh["total_cells"], tables=len(Wh["tables"]))
out["dbs"] = dbs
site = os.path.join(ROOT, "site")
os.makedirs(site, exist_ok=True)
json.dump(out, open(os.path.join(site, "atlas.json"), "w"), ensure_ascii=False, separators=(",", ":"))
json.dump(dict(css=notes["css"], notes={n["slug"]: n["html"] for n in notes["notes"]}),
          open(os.path.join(site, "notes.json"), "w"), ensure_ascii=False, separators=(",", ":"))
os.makedirs(os.path.join(site, "research"), exist_ok=True)
for n in notes["notes"]:
    for ext in (".html", ".pdf"):
        src = os.path.join(ROOT, "research", n["slug"] + ext)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(site, "research", n["slug"] + ext))
print("assets", len(cat["assets"]), "snapshots", len(latest["snapshots"]), "live", list(live["series"]), "notes", len(notes["notes"]))
for f in ("atlas.json", "notes.json"):
    print(f, os.path.getsize(os.path.join(site, f)) // 1024, "KB")
