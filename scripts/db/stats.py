#!/usr/bin/env python3
"""Official-statistics databases from public APIs.

- UN Comtrade public preview: India exports & imports by HS 2-digit chapter, 2021-2025 (partner = World)
- World Bank WDI: ~35 India indicators, full history
- MoSPI eSankhyiki API: CPI by group/sub-group (All India, combined), CPI general index by state,
  IIP by industry (sub-category) monthly, quarterly GVA by industry (base 2022-23)
Output: data/db/stats.json
"""
import datetime as dt, json, os, subprocess, time, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UA = "Mozilla/5.0 (IndiaDataAtlas build script)"
MOSPI = "https://api.mospi.gov.in/api"
MON = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def get(url, tries=4, pause=0.3):
    for i in range(tries):
        r = subprocess.run(["curl", "-sS", "-m", "120", "-A", UA, url], capture_output=True, text=True)
        time.sleep(pause)
        try:
            return json.loads(r.stdout)
        except Exception:
            time.sleep(3 * (i + 1))
    return None


def mospi(path, **params):
    rows, page = [], 1
    while True:
        d = get(f"{MOSPI}/{path}?" + urllib.parse.urlencode(dict(params, page=page, limit=100, Format="JSON")))
        if not d:
            break
        rows += d.get("data") or []
        tp = int((d.get("meta_data") or {}).get("totalPages") or 1)
        if page >= tp:
            break
        page += 1
    return rows


def comtrade():
    ref = get("https://comtradeapi.un.org/files/v1/app/reference/HS.json")
    names = {r["id"]: r["text"].split(" - ", 1)[-1] for r in (ref or {}).get("results", []) if len(r["id"]) == 2}
    out = []
    for flow in ("X", "M"):
        for y in range(2021, 2026):
            d = None
            for attempt in range(4):
                d = get(f"https://comtradeapi.un.org/public/v1/preview/C/A/HS?reporterCode=699&period={y}&partnerCode=0&flowCode={flow}&cmdCode=AG2", pause=4)
                if d and d.get("data"):
                    break
                time.sleep(10)
            for r in (d or {}).get("data", []):
                if r.get("customsCode") == "C00" and r.get("motCode") == 0 and r.get("partner2Code") == 0 and r.get("cmdCode", "").isdigit():
                    out.append(dict(flow="exports" if flow == "X" else "imports", year=y, hs=r["cmdCode"], chapter=names.get(r["cmdCode"], r["cmdCode"]), usd=r.get("primaryValue")))
            print("comtrade", flow, y, flush=True)
    return dict(source="UN Comtrade public API (reporter India, partner World, HS chapters)", rows=out)


WB = {
    "NY.GDP.MKTP.CD": "GDP (current US$)", "NY.GDP.MKTP.KD.ZG": "GDP growth (annual %)", "NY.GDP.PCAP.CD": "GDP per capita (current US$)",
    "NY.GDP.PCAP.PP.CD": "GDP per capita, PPP (current intl $)", "NE.GDI.TOTL.ZS": "Gross capital formation (% of GDP)",
    "NE.CON.PRVT.ZS": "Household consumption (% of GDP)", "NE.EXP.GNFS.ZS": "Exports of goods & services (% of GDP)",
    "NE.IMP.GNFS.ZS": "Imports of goods & services (% of GDP)", "BN.CAB.XOKA.GD.ZS": "Current account balance (% of GDP)",
    "BX.KLT.DINV.CD.WD": "FDI, net inflows (US$)", "BX.TRF.PWKR.CD.DT": "Personal remittances received (US$)",
    "FI.RES.TOTL.CD": "Total reserves incl. gold (US$)", "FP.CPI.TOTL.ZG": "Inflation, consumer prices (annual %)",
    "FR.INR.LEND": "Lending interest rate (%)", "GC.DOD.TOTL.GD.ZS": "Central government debt (% of GDP)",
    "NV.AGR.TOTL.ZS": "Agriculture value added (% of GDP)", "NV.IND.MANF.ZS": "Manufacturing value added (% of GDP)",
    "NV.SRV.TOTL.ZS": "Services value added (% of GDP)", "SP.POP.TOTL": "Population", "SP.URB.TOTL.IN.ZS": "Urban population (%)",
    "SP.POP.1564.TO.ZS": "Population aged 15-64 (%)", "SP.DYN.LE00.IN": "Life expectancy at birth (years)",
    "SP.DYN.TFRT.IN": "Fertility rate (births per woman)", "SL.TLF.CACT.FE.ZS": "Female labour force participation (%)",
    "SL.UEM.TOTL.ZS": "Unemployment, ILO modelled (%)", "SE.TER.ENRR": "Tertiary school enrolment (% gross)",
    "IT.NET.USER.ZS": "Internet users (% of population)", "IT.CEL.SETS.P2": "Mobile subscriptions per 100 people",
    "EG.ELC.ACCS.ZS": "Access to electricity (%)", "EG.USE.PCAP.KG.OE": "Energy use per capita (kg oil eq.)",
    "EN.GHG.CO2.PC.CE.AR5": "CO2 emissions per capita (t)", "SH.XPD.CHEX.GD.ZS": "Health expenditure (% of GDP)",
    "SI.POV.DDAY": "Poverty headcount at $3/day (%)", "TX.VAL.TECH.MF.ZS": "High-tech exports (% of manufactured exports)",
    "GB.XPD.RSDV.GD.ZS": "R&D expenditure (% of GDP)",
}


def worldbank():
    rows = []
    for code, label in WB.items():
        d = get(f"https://api.worldbank.org/v2/country/IND/indicator/{code}?format=json&per_page=80", tries=5, pause=0.5)
        pts = sorted([(int(x["date"]), x["value"]) for x in ((d or [None, None])[1] or []) if x.get("value") is not None])
        rows.append(dict(code=code, label=label, points=[{"t": t, "v": v} for t, v in pts], ok=bool(d)))
        print("wb", code, len(pts), flush=True)
    return dict(source="World Bank World Development Indicators API", rows=rows)


def mkey(y, m):
    return f"{int(y)}-{MON.index(m) + 1:02d}"


def cpi():
    groups = []
    for y in range(2014, 2026):
        for r in mospi("cpi/getCPIIndex", base_year="2012", series="Current", year=y, state_code=99, sector_code=3):
            if r.get("inflation") not in (None, "") and r.get("index") not in (None, ""):
                groups.append([mkey(r["year"], r["month"]), r["group"], r["subgroup"], float(r["index"]), float(r["inflation"])])
        print("cpi groups", y, len(groups), flush=True)
    states = []
    for y in (2024, 2025):
        for r in mospi("cpi/getCPIIndex", base_year="2012", series="Current", year=y, sector_code=3, group_code=0):
            if r.get("subgroup") == "General-Overall" and r.get("inflation") not in (None, "") and r.get("index") not in (None, ""):
                states.append([mkey(r["year"], r["month"]), r["state"], float(r["index"]), float(r["inflation"])])
    return dict(source="MoSPI CPI API (base 2012, current series)", cols_groups=["month", "group", "subgroup", "index", "inflation"], groups=groups,
                cols_states=["month", "state", "index", "inflation"], states=states)


def iip():
    rows = []
    for y in range(2022, 2027):
        for r in mospi("iip/getIIPMonthly", base_year="2011-12", year=y):
            if r.get("growth_rate") not in (None, ""):
                rows.append([mkey(r["year"], r["month"]), r.get("type"), r.get("category"), r.get("sub_category") or "", float(r["index"]), float(r["growth_rate"])])
        print("iip", y, len(rows), flush=True)
    return dict(source="MoSPI IIP API (base 2011-12)", cols=["month", "type", "category", "sub_category", "index", "growth"], rows=rows)


def gva():
    rows = []
    for r in mospi("nas/getNASData", series="Current", frequency_code="Quarterly", indicator_code=21):
        if r.get("base_year") == "2022-23" and r.get("constant_price") not in (None, ""):
            rows.append([r["year"], r["quarter"], r.get("industry"), float(r["constant_price"])])
    lvl = []
    for r in mospi("nas/getNASData", series="Current", frequency_code="Quarterly", indicator_code=1):
        if r.get("base_year") == "2022-23" and r.get("constant_price") not in (None, ""):
            lvl.append([r["year"], r["quarter"], r.get("industry"), float(r["constant_price"]), float(r["current_price"])])
    return dict(source="MoSPI National Accounts API (base 2022-23)", cols_growth=["fy", "quarter", "industry", "real_growth"], growth=rows,
                cols_levels=["fy", "quarter", "industry", "gva_constant_cr", "gva_current_cr"], levels=lvl)


def main():
    import sys
    only = set(sys.argv[1:])
    path = os.path.join(ROOT, "data", "db", "stats.json")
    out = json.load(open(path)) if only and os.path.exists(path) else {}
    out["generated_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    errs = []
    for k, fn in (("gva", gva), ("iip", iip), ("cpi", cpi), ("trade_hs", comtrade), ("worldbank", worldbank)):
        if only and k not in only:
            continue
        try:
            out[k] = fn()
        except Exception as e:
            errs.append(f"{k}: {e}"); print("ERR", k, e, flush=True)
    out["errors"] = errs
    json.dump(out, open(os.path.join(ROOT, "data", "db", "stats.json"), "w"), separators=(",", ":"), ensure_ascii=False)
    print({k: len(v.get("rows", v.get("groups", v.get("growth", [])))) for k, v in out.items() if isinstance(v, dict)}, errs)


if __name__ == "__main__":
    main()
