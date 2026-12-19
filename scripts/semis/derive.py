#!/usr/bin/env python3
"""Build site/db/semis.json: India semiconductor supply-chain map.

Inputs (all local, all sourced):
  data/semis_registry.json            curated units / milestones / supplier edges (scripts/semis/registry.py)
  warehouse/semis_trade               UN Comtrade India trade by HS6 x partner (scripts/semis/trade.py)
  data/sources/semis/usgs_mcs2026.csv USGS Mineral Commodity Summaries 2026 data release
  data/sources/semis/sia_bcg_exhibit2_parsed.json  SIA/BCG (May 2024) Exhibit 2, value added by activity and region, 2022
  data/semis_sites.json               Sentinel-2 built-up indicator per estate (scripts/semis/site_change.py)
  warehouse/nse_equity, nse_indices, nse_ca_inferred   NSE prices for listed participants
"""
import csv, datetime as dt, json, os, re
import duckdb

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
SRC = os.path.join(ROOT, "data", "sources", "semis")
con = duckdb.connect()
T = lambda t: f"read_parquet('{WH}/{t}/*.parquet')"
def num(s):
    if s in ("", "—", "W", "NA", "XX", None):
        return None
    try:
        v = float(re.sub(r"[^\d.\-]", "", s))
    except ValueError:
        return None
    return v if v == v else None

USGS_URL = "https://doi.org/10.5066/P1WKQ63T"
COMTRADE_URL = "https://comtradeplus.un.org/"
SIA_URL = "https://www.semiconductors.org/wp-content/uploads/2024/05/Report_Emerging-Resilience-in-the-Semiconductor-Supply-Chain.pdf"

# mineral -> (USGS commodity, Statistics_detail prefix, role in chipmaking, HS codes in semis_trade that carry it)
MINERALS = [
    ("Gallium", "Gallium", "Primary production", "GaN and GaAs power, RF and LED chips (Crystal Matrix GaN unit)", ["811292"]),
    ("Silicon metal", "Silicon", "Silicon metal", "Feedstock for polysilicon, wafers, silicon carbide", ["280469", "280461"]),
    ("Rare earths", "Rare Earths", "Mine production", "Magnets in tool motors and stages; ceria polishing slurries", ["280530", "284610", "284690", "850511"]),
    ("Tungsten", "Tungsten", "Mine production", "Contact plugs, sputter targets, interconnects", ["810194"]),
    ("Tantalum", "Tantalum", "Mine production", "Barrier layers, capacitors", ["810320"]),
    ("Cobalt", "Cobalt", "Mine production", "Advanced-node contacts and liners", ["810520"]),
    ("Copper (refined)", "Copper", "Refinery production", "Interconnects, lead frames, bonding wire", ["740311"]),
    ("Indium", "Indium", "Refinery production", "InP photonics, solders, ITO", ["811292"]),
    ("Antimony", "Antimony", "Mine production", "Dopant, InSb detectors", ["811010"]),
    ("Arsenic", "Arsenic", "Production (arsenic trioxide", "GaAs, n-type dopant", ["280480"]),
    ("Fluorspar", "Fluorspar", "Mine production", "Source of hydrofluoric acid and fluorinated etch/clean gases", ["281111"]),
    ("Tin", "Tin", "Mine production", "Solders in packaging", []),
    ("Bismuth", "Bismuth", "Refinery production", "Low-temperature solders", []),
    ("Helium", "Helium", "Helium Production", "Wafer cooling, lithography, leak testing", ["280429"]),
    ("Palladium", "Palladium", "Mine production: Palladium", "Plating, lead-frame finishes", ["711021"]),
]


def minerals():
    rows = list(csv.DictReader(open(os.path.join(SRC, "usgs_mcs2026.csv"), encoding="cp1252")))
    out = []
    for name, comm, detail, role, hs in MINERALS:
        w = [r for r in rows if r["Commodity"] == comm and "World" in r["Section"] and r["Statistics"] == "Production"
             and r["Statistics_detail"].startswith(detail) and "rounded" not in r["Statistics_detail"]]
        if not w:
            out.append(dict(mineral=name, role=role, hs=hs, note="USGS publishes no world country breakdown")); continue
        yr = max(r["Year"] for r in w)
        w = [r for r in w if r["Year"] == yr]
        tot = [r for r in rows if r["Commodity"] == comm and "World" in r["Section"] and r["Statistics"] == "Production" and r["Year"] == yr
               and r["Statistics_detail"].startswith(detail) and r["Country"].startswith("World")]
        total = num(tot[0]["Value"]) if tot else None
        cs = [(r["Country"], num(r["Value"])) for r in w if not r["Country"].startswith("World") and num(r["Value"])]
        ssum = sum(v for c, v in cs)
        # USGS rounds the world total; when the country figures (incl. "Other countries") exceed it, use their sum
        total = max(total or 0, ssum)
        if not total:
            continue
        cs = sorted(cs, key=lambda x: -x[1])
        named = [(c, v) for c, v in cs if c != "Other countries"]
        share = [(c, round(v / total * 100, 1)) for c, v in named]
        hhi = round(sum((v / total * 100) ** 2 for c, v in named))
        out.append(dict(mineral=name, role=role, hs=hs, year=int(yr), unit=w[0]["Unit"], world=total, top=share[:5],
                        top1=share[0][0], top1_share=share[0][1], hhi=hhi,
                        china_share=next((s for c, s in share if c == "China"), 0.0), india=next((v for c, v in named if c == "India"), None),
                        india_share=next((s for c, s in share if c == "India"), None), detail=w[0]["Statistics_detail"]))
    return sorted(out, key=lambda m: -(m.get("top1_share") or 0))


def trade():
    t = T("semis_trade")
    yrs = [r[0] for r in con.execute(f"select distinct year from {t} order by 1").fetchall()]
    # World rows (partner 0) give totals
    tot = con.execute(f"""select stage, year, flow, sum(value_usd) from {t} where partner_code = 0 group by 1,2,3 order by 1,2,3""").fetchall()
    stage_series = {}
    for s, y, fl, v in tot:
        stage_series.setdefault(s, {}).setdefault(fl, {})[y] = round(v / 1e6, 1)
    latest = max(y for y in yrs if con.execute(f"select count(*) from {t} where year = {y} and partner_code <> 0").fetchone()[0] > 200)
    # partner shares by stage, latest year with full data
    ps = con.execute(f"""with p as (select stage, partner, sum(value_usd) v from {t} where flow='M' and partner_code <> 0 and year = {latest} group by 1,2),
                          s as (select stage, sum(v) tv from p group by 1)
                          select p.stage, partner, v, v / tv * 100 from p join s using(stage) order by stage, v desc""").fetchall()
    partners = {}
    for s, p, v, sh in ps:
        partners.setdefault(s, []).append(dict(partner=p, usd_m=round(v / 1e6, 1), share=round(sh, 1)))
    hhi = {s: round(sum(x["share"] ** 2 for x in v)) for s, v in partners.items()}
    partners = {s: v[:8] for s, v in partners.items()}
    # HS6 detail: imports latest & first year, exports latest, unit value $/kg, top partner
    hs = con.execute(f"""select hs6, any_value(stage), any_value(description),
            sum(case when flow='M' and partner_code=0 and year={latest} then value_usd end),
            sum(case when flow='X' and partner_code=0 and year={latest} then value_usd end),
            sum(case when flow='M' and partner_code=0 and year=2019 then value_usd end),
            sum(case when flow='M' and partner_code=0 and year={latest} then net_kg end),
            sum(case when flow='M' and partner_code=0 and year=2019 then net_kg end),
            sum(case when flow='M' and partner_code=0 and year=2019 then value_usd end)
            from {t} group by 1 order by 4 desc nulls last""").fetchall()
    top = dict((h, (p, sh)) for h, p, sh in con.execute(f"""with p as (select hs6, partner, sum(value_usd) v from {t} where flow='M' and partner_code<>0 and year={latest} group by 1,2),
               r as (select *, v / sum(v) over (partition by hs6) * 100 sh, row_number() over (partition by hs6 order by v desc) rk from p)
               select hs6, partner, sh from r where rk = 1""").fetchall())
    hsrows = []
    for h, s, d, m, x, m19, kg, kg19, v19 in hs:
        uv = (m / kg) if m and kg else None
        uv19 = (v19 / kg19) if v19 and kg19 else None
        tp = top.get(h, (None, None))
        hsrows.append(dict(hs6=h, stage=s, description=d, imports_usd_m=round(m / 1e6, 2) if m else None, exports_usd_m=round(x / 1e6, 2) if x else None,
                           imports_2019_usd_m=round(m19 / 1e6, 2) if m19 else None, usd_per_kg=round(uv, 2) if uv else None,
                           usd_per_kg_2019=round(uv19, 2) if uv19 else None, top_partner=tp[0], top_share=round(tp[1], 1) if tp[1] else None))
    # country x stage matrix (share of India's latest-year imports of each stage)
    mat = con.execute(f"""with p as (select stage, partner, sum(value_usd) v from {t} where flow='M' and partner_code<>0 and year={latest} group by 1,2)
                          select stage, partner, v / sum(v) over (partition by stage) * 100 from p""").fetchall()
    matrix = {}
    for s, p, sh in mat:
        matrix.setdefault(p, {})[s] = round(sh, 1)
    # unit value trend for chips (imports value / quantity units where qty unit is 'u')
    ren = lambda k: "Discretes, LEDs & solar PV" if k == "Discretes & optoelectronics" else k
    stage_series = {ren(k): v for k, v in stage_series.items()}
    partners = {ren(k): v for k, v in partners.items()}
    hhi = {ren(k): v for k, v in hhi.items()}
    matrix = {p_: {ren(k): v for k, v in d.items()} for p_, d in matrix.items()}
    for r in hsrows:
        r["stage"] = ren(r["stage"])
    return dict(years=yrs, latest=latest, stage_series=stage_series, partners=partners, hhi=hhi, hs=hsrows, matrix=matrix,
                source=COMTRADE_URL, note="UN Comtrade, reporter India, values in current US$. Partner 'Other Asia, nes' (UN code 490) is the UN's reporting label used mainly for Taiwan.")


def equities(reg):
    syms = [x["symbol"] for x in reg["listed"]]
    e, ix, ca = T("nse_equity"), T("nse_indices"), T("nse_ca_inferred")
    q = ",".join(f"'{s}'" for s in syms)
    hi = {(s_, d_): h_ for s_, d_, h_ in con.execute(f"select symbol, date, high from {e} where series='EQ' and symbol in ({','.join(repr(x) for x in syms)}) and date >= '2023-01-01'").fetchall()}
    px = con.execute(f"""select symbol, date, close from {e} where series='EQ' and symbol in ({q}) and date >= '2023-01-01' order by date""").fetchall()
    evs = con.execute(f"select symbol, date, ratio from {ca} where symbol in ({q})").fetchall()
    nifty = dict(con.execute(f"select date, close from {ix} where \"index\"='Nifty 50' and date >= '2023-01-01'").fetchall())
    ser = {}
    for s, d, c in px:
        ser.setdefault(s, []).append([d, c])
    for s, d0, r in evs:  # backward-adjust for inferred splits/bonuses
        for row in ser.get(s, []):
            if row[0] < d0:
                row[1] *= r
    out = {}
    for s, rows in ser.items():
        out[s] = [[d.isoformat(), round(c, 2)] for d, c in rows]
    nf = [[d.isoformat(), round(v, 2)] for d, v in sorted(nifty.items())]
    # event study: day 0 = first session on/after the announcement; announcements after 15:30 IST start the next session
    EVENTS = [("CGPOWER", "2024-02-29", "Cabinet approves CG Semi (PIB 15:39 IST)", True, "https://pib.gov.in/PressReleasePage.aspx?PRID=2010132"),
              ("CGPOWER", "2025-08-28", "CG Semi pilot line inaugurated", True, "https://pib.gov.in/PressReleasePage.aspx?PRID=2161666"),
              ("CGPOWER", "2026-07-04", "Commercial production inaugurated (Saturday)", False, "https://www.pmindia.gov.in/en/news_updates/pm-inaugurates-the-cg-semi-outsourced-semiconductor-assembly-and-test-osat-facility-in-sanand-gujarat/"),
              ("KAYNES", "2024-09-02", "Cabinet approves Kaynes Semicon (PIB 15:32 IST)", True, "https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2050859"),
              ("KAYNES", "2026-03-31", "Plant inaugurated; commercial production", False, "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2247278")]
    study = []
    for s, d, label, after_close, url in EVENTS:
        rows = ser.get(s) or []
        dates = [r[0] for r in rows]
        dd = dt.date.fromisoformat(d) + (dt.timedelta(1) if after_close else dt.timedelta(0))
        k = next((i for i, x in enumerate(dates) if x >= dd), None)
        if k is None or k < 1 or k + 5 >= len(rows):
            continue
        def ret(a, b):
            return (rows[b][1] / rows[a][1] - 1) * 100
        def nret(a, b):
            n0, n1 = nifty.get(dates[a]), nifty.get(dates[b])
            return (n1 / n0 - 1) * 100 if n0 and n1 else None
        r1, r5 = ret(k - 1, k), ret(k - 1, k + 5)
        n1, n5 = nret(k - 1, k), nret(k - 1, k + 5)
        h0 = hi.get((s, dates[k]))
        raw_prev = next(c for s_, d_, c in px if s_ == s and d_ == dates[k - 1])
        study.append(dict(symbol=s, date=d, event=label, day0=dates[k].isoformat(), r0=round(r1, 2), r5=round(r5, 2), hi0=round((h0 / raw_prev - 1) * 100, 2) if h0 else None,
                          ar0=round(r1 - n1, 2) if n1 is not None else None, ar5=round(r5 - n5, 2) if n5 is not None else None, src=url))
    return dict(series=out, nifty=nf, events=study, note="Closing prices, NSE bhavcopy; splits/bonuses backward-adjusted from the inferred-actions audit table. Abnormal return = stock return minus Nifty 50 return.")


def india_grid():
    """India land mask from IMD's official 0.25-degree gridded rainfall (cells with data on one day)."""
    f = sorted(os.listdir(os.path.join(WH, "imd_rain_grid")))[-1]
    cells = con.execute(f"select distinct lat, lon from read_parquet('{WH}/imd_rain_grid/{f}') where rain_mm is not null").fetchall()
    return [[round(a, 2), round(b, 2)] for a, b in cells]


def main():
    reg = json.load(open(os.path.join(ROOT, "data", "semis_registry.json")))
    sia = json.load(open(os.path.join(SRC, "sia_bcg_exhibit2_parsed.json")))
    # keep only rows where all seven regions have a printed label (geometry is unambiguous); others carry the US share only
    sia_rows = []
    for k, v in sia.items():
        full = all(x > 0 for x in v.values())
        sia_rows.append(dict(activity=k, shares=v if full else {"USA": v["USA"]}, complete=full))
    sites_p = os.path.join(ROOT, "data", "semis_sites.json")
    sites = json.load(open(sites_p)) if os.path.exists(sites_p) else None
    out = dict(as_of=dt.date.today().isoformat(), registry=reg, minerals=minerals(), minerals_source=USGS_URL, trade=trade(),
               sia=dict(rows=sia_rows, overall={"USA": 38, "EU": 11, "Japan": 12, "South Korea": 12, "Taiwan": 11, "Mainland China": 11, "RoW": 5},
                        source=SIA_URL, note="SIA/BCG, 'Emerging Resilience in the Semiconductor Supply Chain' (May 2024), Exhibit 2, 2022. Design/EDA/equipment/materials by company HQ revenue; fab and ATP by installed capacity location."),
               sites=sites, equities=equities(reg), grid=india_grid())
    os.makedirs(os.path.join(ROOT, "site", "db"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "site", "db", "semis.json"), "w"), separators=(",", ":"), default=str)
    print("semis.json", os.path.getsize(os.path.join(ROOT, "site", "db", "semis.json")) // 1024, "KB; minerals", len(out["minerals"]), "events", len(out["equities"]["events"]))


if __name__ == "__main__":
    main()
