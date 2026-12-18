#!/usr/bin/env python3
"""Fetch live India indicators from official / multilateral APIs.

Every series written to data/live.json carries:
  - source: publisher name
  - source_url: human-readable page for the dataset
  - api_url: the exact query that produced the numbers (re-runnable)
  - retrieved_at: UTC timestamp of the fetch
Raw API responses are saved to data/raw/ for audit.
Nothing is estimated, interpolated or typed in by hand.
"""
import json, os, sys, time, subprocess, urllib.request, urllib.parse, datetime as dt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
os.makedirs(RAW, exist_ok=True)
UA = "Mozilla/5.0 (IndiaDataAtlas build script)"
NOW = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
MOSPI = "https://api.mospi.gov.in/api"
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
# data.gov.in publishes this sample key in its public API documentation.
DGI_KEY = os.environ.get("DATA_GOV_IN_KEY", "579b464db66ec23bdd000001cdd3946e44ce4aad7209ff7b23ac571b")


def get(url, name, tries=5):
    last = None
    for i in range(tries):
        try:
            # curl is used because some government hosts reset Python's TLS client.
            body = subprocess.run(["curl", "-sS", "--fail", "-m", "90", "-A", UA, "-H", "Accept: application/json", url],
                                  check=True, capture_output=True).stdout
            with open(os.path.join(RAW, name + ".json"), "wb") as f:
                f.write(body)
            return json.loads(body)
        except Exception as e:  # noqa
            last = e
            time.sleep(4 * (i + 1))
    raise RuntimeError(f"{name}: {last}")


def mospi_all(path, params, name):
    """Page through a MoSPI eSankhyiki endpoint."""
    rows, page = [], 1
    while True:
        q = dict(params, page=page, Format="JSON")
        url = f"{MOSPI}/{path}?{urllib.parse.urlencode(q)}"
        d = get(url, f"{name}_p{page}")
        rows += d.get("data") or []
        meta = d.get("meta_data") or {}
        if page >= int(meta.get("totalPages") or 1):
            break
        page += 1
    first = f"{MOSPI}/{path}?{urllib.parse.urlencode(dict(params, Format='JSON'))}"
    return rows, first


def mkey(y, m):
    return f"{int(y)}-{MONTHS.index(m) + 1:02d}"


ONLY = set(sys.argv[1:])
LIVE = os.path.join(ROOT, "data", "live.json")
out = {"generated_at": NOW, "series": {}, "errors": []}
if ONLY and os.path.exists(LIVE):
    out = json.load(open(LIVE))
    out["errors"] = [e for e in out.get("errors", []) if e["series"].split(":")[0] not in ONLY]


def add(key, fn):
    if ONLY and key not in ONLY:
        return
    try:
        out["series"][key] = fn()
        print("ok ", key, len(out["series"][key].get("points", out["series"][key].get("rows", []))))
    except Exception as e:  # noqa
        out["errors"].append({"series": key, "error": str(e)})
        print("ERR", key, e, file=sys.stderr)


# ---------- MoSPI ----------
def cpi():
    rows, api = mospi_all("cpi/getCPIIndex", dict(base_year="2012", series="Current",
                          year="2021,2022,2023,2024,2025,2026", state_code="99", sector_code="3",
                          group_code="0"), "mospi_cpi")
    pts = sorted({mkey(r["year"], r["month"]): (float(r["inflation"]), float(r["index"]))
                  for r in rows if r.get("subgroup") == "General-Overall" and r.get("inflation") not in (None, "")}.items())
    return dict(title="CPI headline inflation (All India, Combined)", unit="% y/y",
                frequency="Monthly", note="CPI base 2012=100, General index. MoSPI's API serves the 2012-base series; the newer base-year series is published on mospi.gov.in.",
                source="National Statistics Office, MoSPI", source_url="https://esankhyiki.mospi.gov.in/macroindicators?product=cpi",
                api_url=api, retrieved_at=NOW,
                points=[{"t": k, "v": v[0], "index": v[1]} for k, v in pts])


def iip():
    rows, api = mospi_all("iip/getIIPMonthly", dict(base_year="2011-12", year="2021,2022,2023,2024,2025,2026",
                          type="General"), "mospi_iip")
    pts = sorted({mkey(r["year"], r["month"]): (float(r["growth_rate"]), float(r["index"]))
                  for r in rows if r.get("category") == "General" and r.get("growth_rate") not in (None, "")}.items())
    return dict(title="Index of Industrial Production – General", unit="% y/y", frequency="Monthly",
                note="IIP base 2011-12=100.", source="National Statistics Office, MoSPI",
                source_url="https://esankhyiki.mospi.gov.in/macroindicators?product=iip", api_url=api, retrieved_at=NOW,
                points=[{"t": k, "v": v[0], "index": v[1]} for k, v in pts])


def plfs():
    rows, api = mospi_all("plfs/getData", dict(indicator_code="3", frequency_code="3", year="2025,2026",
                          state_code="99"), "mospi_plfs")
    sel = {}
    for r in rows:
        if r.get("AgeGroup") == "15 years and above" and r.get("gender") == "person" and r.get("sector") == "rural + urban":
            sel[mkey(r["year"], r["month"])] = float(r["value"])
    youth = {}
    for r in rows:
        if r.get("AgeGroup") == "15-29 years" and r.get("gender") == "person" and r.get("sector") == "urban":
            youth[mkey(r["year"], r["month"])] = float(r["value"])
    return dict(title="Unemployment rate, 15+ (CWS, All India)", unit="%", frequency="Monthly",
                note="PLFS monthly bulletin, Current Weekly Status. Secondary line: urban youth (15–29).",
                source="Periodic Labour Force Survey, MoSPI", source_url="https://esankhyiki.mospi.gov.in/macroindicators?product=plfs",
                api_url=api, retrieved_at=NOW,
                points=[{"t": k, "v": v, "youth_urban": youth.get(k)} for k, v in sorted(sel.items())])


def gdp():
    rows, api = mospi_all("nas/getNASData", dict(series="Current", frequency_code="Quarterly", indicator_code="22"), "mospi_gdp")
    rows = [r for r in rows if r.get("base_year") == "2022-23"]
    pts = sorted({f"{r['year']} {r['quarter']}": (float(r["constant_price"]), float(r["current_price"])) for r in rows}.items(),
                 key=lambda kv: (kv[0].split()[0], kv[0].split()[1]))
    return dict(title="Real GDP growth (quarterly)", unit="% y/y", frequency="Quarterly",
                note="National Accounts, base 2022-23, constant prices. Labels are Indian fiscal years (Apr–Mar).",
                source="National Accounts Statistics, MoSPI", source_url="https://esankhyiki.mospi.gov.in/macroindicators?product=nas",
                api_url=api, retrieved_at=NOW,
                points=[{"t": k, "v": v[0], "nominal": v[1]} for k, v in pts])


def wpi():
    rows, api = mospi_all("wpi/getWpiRecords", dict(Year="2024,2025,2026"), "mospi_wpi")
    pts = sorted({mkey(r["year"], r["month"]): float(r["index_value"]) for r in rows
                  if r.get("majorgroup") == "Wholesale price index" and r.get("group") is None and r.get("index_value")}.items())
    return dict(title="Wholesale Price Index – All commodities", unit="index (2011-12=100)", frequency="Monthly",
                note="Compiled by Office of the Economic Adviser, DPIIT; served via MoSPI eSankhyiki.",
                source="Office of the Economic Adviser, DPIIT (via MoSPI)", source_url="https://eaindustry.nic.in/",
                api_url=api, retrieved_at=NOW, points=[{"t": k, "v": v} for k, v in pts])


# ---------- data.gov.in : CPCB real-time AQI ----------
METROS = ["Delhi", "Mumbai", "Kolkata", "Chennai", "Bengaluru", "Hyderabad", "Ahmedabad", "Pune",
          "Lucknow", "Patna", "Jaipur", "Kanpur", "Gurugram", "Noida", "Ghaziabad"]


def aqi():
    rid = "3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
    sample = DGI_KEY.startswith("579b464db66ec23bdd000001cdd")
    PAGE = 10 if sample else 1000  # the public sample key caps responses at 10 rows and is rate-limited
    base = f"https://api.data.gov.in/resource/{rid}?api-key={DGI_KEY}&format=json&filters%5Bpollutant_id%5D=PM2.5"
    scopes = [f"&filters%5Bcity%5D={urllib.parse.quote(c)}" for c in METROS] if sample else [""]
    rows = []
    for sc in scopes:
        off = 0
        while True:
            d = get(f"{base}{sc}&limit={PAGE}&offset={off}", f"cpcb_aqi{sc[-12:].replace('%','')}_{off}")
            recs = d.get("records") or []
            rows += recs
            off += len(recs)
            time.sleep(1.5 if sample else 0)
            if not recs or off >= int(d.get("total") or 0):
                break
    keep = []
    for r in rows:
        try:
            keep.append(dict(state=r["state"], city=r["city"], station=r["station"], updated=r["last_update"],
                             pollutant=r["pollutant_id"], lat=r.get("latitude"), lon=r.get("longitude"),
                             mn=r.get("min_value"), mx=r.get("max_value"), avg=float(r["avg_value"]) if r.get("avg_value") not in (None, "NA") else None))
        except Exception:
            pass
    return dict(title="Real-time PM2.5 readings – CPCB monitoring stations", unit="avg value as published (dataset: 'Real time Air Quality Index')",
                frequency="Hourly", note="Station-level PM2.5 avg/min/max values from CPCB's continuous monitoring network, exactly as published on data.gov.in. The publisher does not state units in the API; values are shown as-is.",
                source="Central Pollution Control Board via Open Government Data Platform India",
                source_url=f"https://www.data.gov.in/resource/real-time-air-quality-index-various-locations",
                api_url=f"https://api.data.gov.in/resource/{rid}?format=json&filters[pollutant_id]=PM2.5",
                scope=("15 major metros (" + ", ".join(METROS) + ")") if sample else "All reporting stations",
                retrieved_at=NOW, rows=keep)


# ---------- World Bank WDI ----------
WB = [
    ("SP.POP.TOTL", "Population, total", "people"),
    ("SP.URB.TOTL.IN.ZS", "Urban population", "% of total"),
    ("NY.GDP.PCAP.CD", "GDP per capita", "current US$"),
    ("IT.NET.USER.ZS", "Individuals using the Internet", "% of population"),
    ("NE.EXP.GNFS.ZS", "Exports of goods & services", "% of GDP"),
    ("BX.KLT.DINV.CD.WD", "FDI, net inflows", "current US$"),
    ("SL.TLF.CACT.FE.ZS", "Female labour force participation (ILO est.)", "% of female pop. 15+"),
    ("SH.XPD.CHEX.GD.ZS", "Current health expenditure", "% of GDP"),
    ("EG.ELC.ACCS.ZS", "Access to electricity", "% of population"),
    ("BX.TRF.PWKR.CD.DT", "Personal remittances received", "current US$"),
]


def worldbank():
    res = []
    for code, label, unit in WB:
        url = f"https://api.worldbank.org/v2/country/IND/indicator/{code}?format=json&per_page=70"
        try:
            d = get(url, f"wb_{code}")
        except Exception as e:  # one slow indicator should not sink the rest
            out["errors"].append({"series": f"worldbank:{code}", "error": str(e)[:200]})
            continue
        pts = sorted([(int(x["date"]), x["value"]) for x in (d[1] or []) if x["value"] is not None])
        src = (d[1][0].get("indicator") or {}).get("value") if d[1] else label
        res.append(dict(code=code, label=label, unit=unit, wb_name=src, points=[{"t": t, "v": v} for t, v in pts],
                        source_url=f"https://data.worldbank.org/indicator/{code}?locations=IN", api_url=url))
    return dict(title="World Development Indicators – India", source="World Bank WDI",
                source_url="https://data.worldbank.org/country/india", api_url="https://api.worldbank.org/v2/country/IND/indicator/",
                retrieved_at=NOW, rows=res)


# ---------- UN Comtrade: India's export partners ----------
def comtrade():
    ref = get("https://comtradeapi.un.org/files/v1/app/reference/partnerAreas.json", "comtrade_partners")
    names = {int(r["id"]): r["text"] for r in ref["results"]}
    year = None
    for y in (2025, 2024, 2023):
        url = f"https://comtradeapi.un.org/public/v1/preview/C/A/HS?reporterCode=699&period={y}&flowCode=X&cmdCode=TOTAL"
        d = get(url, f"comtrade_exp_{y}")
        if d.get("data"):
            year = y
            break
    rows = [r for r in d["data"] if r["partnerCode"] not in (0,) and r.get("customsCode") == "C00" and r.get("motCode") == 0
            and r.get("partner2Code") == 0]
    agg = {}
    for r in rows:
        agg[r["partnerCode"]] = agg.get(r["partnerCode"], 0) + (r.get("primaryValue") or 0)
    world = sum(r.get("primaryValue") or 0 for r in d["data"] if r["partnerCode"] == 0 and r.get("customsCode") == "C00"
                and r.get("motCode") == 0 and r.get("partner2Code") == 0)
    top = sorted(agg.items(), key=lambda kv: -kv[1])
    top = [dict(partner=names.get(k, str(k)), usd=v) for k, v in top if not names.get(k, "").lower().startswith(("areas,", "other"))][:15]
    return dict(title=f"India merchandise exports by partner, {year}", unit="US$", frequency="Annual",
                note="As reported by India to UN Comtrade (HS, all commodities). Free preview endpoint; values in current US$.",
                source="UN Comtrade", source_url="https://comtradeplus.un.org/TradeFlow?Frequency=A&Flows=X&CommodityCodes=TOTAL&Partners=0&Reporters=699",
                api_url=url, retrieved_at=NOW, year=year, world_usd=world, rows=top)


add("cpi", cpi)
add("iip", iip)
add("plfs", plfs)
add("gdp", gdp)
# WPI: MoSPI endpoint ignores group filters (146k item rows); headline not fetched live.
add("aqi", aqi)
add("worldbank", worldbank)
add("comtrade", comtrade)

with open(LIVE, "w") as f:
    json.dump(out, f, indent=1, ensure_ascii=False)
print("errors:", out["errors"])
