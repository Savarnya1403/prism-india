#!/usr/bin/env python3
"""Round-4 open data: shipping, fires, attention, cross-asset. Every source is the original publisher's public file or API.

  nse_lists   NSE index constituent files (nsearchives/content/indices/): company, NSE industry, symbol, ISIN
              -> warehouse/nse_industry
  ports       IMF PortWatch Daily_Ports_Data, every port worldwide (~2,000 ports, 2019 onward): port calls, import and
              export volume by vessel type incl. tankers -> warehouse/portwatch_global/<year>; port metadata ->
              warehouse/portwatch_port_meta
  firms       NASA FIRMS VIIRS (Suomi NPP) archive, India country files, 2012 onward; 'type' 2 = static land source
              (industrial heat, gas flares) -> warehouse/firms_viirs/<year>
  wiki        Wikimedia pageviews (en.wikipedia, user agent) back to 2015-07 for the companies in warehouse/wiki_map
              -> warehouse/wiki_views_hist
  cboe        Cboe daily index history: VIX, OVX (crude-oil implied vol), GVZ (gold implied vol), VXEEM (EM equity vol)
              -> warehouse/cboe_vol
  treasury    US Treasury daily par yield curve, 1990 onward -> warehouse/us_treasury_yields
  ecb         ECB euro reference rates (INR, USD, CNY, JPY, GBP), 1999 onward -> warehouse/ecb_fx; USD/INR cross derived
Usage: fetch.py job [job ...]
"""
import csv, datetime as dt, io, json, os, subprocess, sys, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
import pyarrow as pa, pyarrow.parquet as pq
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
TMP = os.path.join(ROOT, "data", "raw_tmp")
os.makedirs(TMP, exist_ok=True)
TODAY = dt.date.today()
UA = "Mozilla/5.0"
WIKI_UA = "PRISM-India-research/1.0 (open-data research; non-commercial)"


def curl(url, out=None, timeout=180, ua=UA, tries=3):
    for k in range(tries):
        r = subprocess.run(["curl", "-sSL", "--http1.1", "-m", str(timeout), "-A", ua] + (["-o", out] if out else []) + [url], capture_output=True, text=not out)
        if r.returncode == 0:
            return r
        time.sleep(3 * (k + 1))
    return r


def write(table, part, rows, cols):
    os.makedirs(os.path.join(WH, table), exist_ok=True)
    pq.write_table(pa.table({c: [r.get(c) for r in rows] for c in cols}), os.path.join(WH, table, f"{part}.parquet"), compression="zstd")


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ NSE industry map
def nse_lists():
    rows, seen = [], set()
    for f in ("ind_niftytotalmarket_list.csv", "ind_nifty500list.csv", "ind_niftymicrocap250_list.csv", "ind_niftysmallcap250list.csv"):
        r = curl(f"https://nsearchives.nseindia.com/content/indices/{f}")
        if r.returncode or not r.stdout.startswith("Company Name"):
            print("skip", f); continue
        for x in csv.DictReader(io.StringIO(r.stdout)):
            s = (x.get("Symbol") or "").strip()
            if s and s not in seen:
                seen.add(s); rows.append(dict(symbol=s, company=x["Company Name"].strip(), industry=x["Industry"].strip(), isin=x["ISIN Code"].strip(), list=f))
    write("nse_industry", "all", rows, ["symbol", "company", "industry", "isin", "list"])
    print("nse_industry", len(rows), "industries", len({r['industry'] for r in rows}))


# ------------------------------------------------------------------ PortWatch global
PW = "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services"
PW_FIELDS = ["date", "portid", "portname", "country", "ISO3", "portcalls_container", "portcalls_dry_bulk", "portcalls_general_cargo", "portcalls_roro",
             "portcalls_tanker", "portcalls_cargo", "portcalls", "import_container", "import_dry_bulk", "import_general_cargo", "import_roro", "import_tanker",
             "import_cargo", "import", "export_container", "export_dry_bulk", "export_general_cargo", "export_roro", "export_tanker", "export_cargo", "export"]


def _pw_page(lo):
    q = dict(where=f"ObjectId>={lo} AND ObjectId<{lo + 1000}", outFields=",".join(PW_FIELDS), f="json", orderByFields="ObjectId")
    for k in range(5):
        r = curl(f"{PW}/Daily_Ports_Data/FeatureServer/0/query?" + urllib.parse.urlencode(q), timeout=120)
        try:
            return [f["attributes"] for f in json.loads(r.stdout)["features"]]
        except Exception:
            time.sleep(5 * (k + 1))
    raise RuntimeError(f"portwatch page {lo} failed")


def ports():
    st = json.loads(curl(f"{PW}/Daily_Ports_Data/FeatureServer/0/query?" + urllib.parse.urlencode(dict(where="1=1", f="json",
                     outStatistics=json.dumps([{"statisticType": "min", "onStatisticField": "ObjectId", "outStatisticFieldName": "a"},
                                               {"statisticType": "max", "onStatisticField": "ObjectId", "outStatisticFieldName": "b"},
                                               {"statisticType": "count", "onStatisticField": "ObjectId", "outStatisticFieldName": "n"}])))).stdout)["features"][0]["attributes"]
    print("portwatch objectids", st, flush=True)
    by = {}
    los = list(range(st["a"], st["b"] + 1, 1000))
    done = 0
    with ThreadPoolExecutor(6) as ex:
        for rows in ex.map(_pw_page, los):
            for a in rows:
                d = dt.datetime.utcfromtimestamp(a["date"] / 1000).date() if isinstance(a["date"], (int, float)) else dt.date.fromisoformat(str(a["date"])[:10])
                a["date"] = d
                by.setdefault(d.year, []).append(a)
            done += 1
            if done % 500 == 0:
                print("portwatch pages", done, "/", len(los), flush=True)
    n = 0
    for y, rows in sorted(by.items()):
        write("portwatch_global", str(y), rows, PW_FIELDS); n += len(rows)
    print("portwatch_global rows", n, "expected", st["n"], flush=True)
    if n != st["n"]:
        print("WARNING row count mismatch", n, st["n"], flush=True)
    # port metadata (location, country, share of vessel types)
    meta = []
    for lo in range(0, 3000, 1000):
        r = curl(f"{PW}/PortWatch_ports_database/FeatureServer/0/query?" + urllib.parse.urlencode(dict(where="1=1", outFields="*", f="json", resultOffset=lo, resultRecordCount=1000)))
        fs = json.loads(r.stdout).get("features", [])
        meta += [f["attributes"] for f in fs]
        if len(fs) < 1000:
            break
    keep = [k for k in (meta[0].keys() if meta else []) if k not in ("ObjectId", "GlobalID")]
    write("portwatch_port_meta", "all", meta, keep)
    print("port meta", len(meta), keep[:20])


# ------------------------------------------------------------------ NASA FIRMS archive
def firms():
    cols = ["acq_date", "acq_time", "latitude", "longitude", "bright_ti4", "bright_ti5", "frp", "confidence", "daynight", "type", "satellite"]
    for y in range(2012, TODAY.year + 1):
        p = os.path.join(WH, "firms_viirs", f"{y}.parquet")
        if os.path.exists(p) and y < TODAY.year - 1:
            continue
        tmp = os.path.join(TMP, f"firms_{y}.csv")
        r = curl(f"https://firms.modaps.eosdis.nasa.gov/data/country/viirs-snpp/{y}/viirs-snpp_{y}_India.csv", tmp, timeout=900)
        if r.returncode or not os.path.exists(tmp) or os.path.getsize(tmp) < 10000:
            print("firms missing", y, flush=True); continue
        rows = []
        with open(tmp) as fh:
            for x in csv.DictReader(fh):
                rows.append(dict(acq_date=dt.date.fromisoformat(x["acq_date"]), acq_time=x["acq_time"], latitude=num(x["latitude"]), longitude=num(x["longitude"]),
                                 bright_ti4=num(x["bright_ti4"]), bright_ti5=num(x["bright_ti5"]), frp=num(x["frp"]), confidence=x["confidence"],
                                 daynight=x["daynight"], type=int(x["type"]) if x.get("type", "").isdigit() else None, satellite=x.get("satellite")))
        os.remove(tmp)
        write("firms_viirs", str(y), rows, cols)
        print("firms", y, len(rows), flush=True)


# ------------------------------------------------------------------ Wikipedia attention history
def wiki():
    import duckdb
    m = duckdb.sql(f"select distinct isin, nse_symbol, article from read_parquet('{WH}/wiki_map/*.parquet')").fetchall()
    end = (TODAY - dt.timedelta(1)).strftime("%Y%m%d")
    def one(t):
        isin, sym, art = t
        u = f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/{urllib.parse.quote(art.replace(' ', '_'), safe='')}/daily/20150701/{end}"
        items = None
        for k in range(5):     # Wikimedia rate-limits bursts (HTTP 429): one request at a time, back off and retry
            r = curl(u, ua=WIKI_UA, timeout=120)
            try:
                d = json.loads(r.stdout)
                if "items" in d or d.get("type", "").endswith("not_found"):
                    items = d.get("items", []); break
            except Exception:
                pass
            time.sleep(5 * (k + 1))
        if items is None:
            print("wiki failed", art, flush=True); items = []
        time.sleep(0.6)
        return [dict(date=dt.date(int(i["timestamp"][:4]), int(i["timestamp"][4:6]), int(i["timestamp"][6:8])), isin=isin, symbol=sym, article=art, views=int(i["views"])) for i in items]
    rows = []
    for t_ in m:
        rows += one(t_)
    write("wiki_views_hist", "all", rows, ["date", "isin", "symbol", "article", "views"])
    print("wiki_views_hist", len(rows), "articles", len(m))


# ------------------------------------------------------------------ cross-asset (Cboe, US Treasury, ECB)
def cboe():
    rows = []
    for ix in ("VIX", "OVX", "GVZ", "VXEEM"):
        r = curl(f"https://cdn.cboe.com/api/global/us_indices/daily_prices/{ix}_History.csv")
        if r.returncode or not r.stdout.startswith("DATE"):
            print("cboe skip", ix); continue
        for x in csv.DictReader(io.StringIO(r.stdout)):
            c = num(x.get("CLOSE") or x.get(ix))
            if c is not None:
                rows.append(dict(index=ix, date=dt.datetime.strptime(x["DATE"], "%m/%d/%Y").date(), close=c))
    write("cboe_vol", "all", rows, ["index", "date", "close"])
    print("cboe", len(rows), sorted({r['index'] for r in rows}))


def treasury():
    rows = []
    for y in range(1990, TODAY.year + 1):
        r = curl(f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
        if r.returncode or not r.stdout.startswith("Date"):
            print("treasury skip", y); continue
        for x in csv.DictReader(io.StringIO(r.stdout)):
            d = dt.datetime.strptime(x["Date"], "%m/%d/%Y").date()
            for k, v in x.items():
                if k != "Date" and num(v) is not None:
                    rows.append(dict(date=d, tenor=k, yield_pct=num(v)))
    write("us_treasury_yields", "all", rows, ["date", "tenor", "yield_pct"])
    print("treasury", len(rows))


def ecb():
    r = curl("https://data-api.ecb.europa.eu/service/data/EXR/D.INR+USD+CNY+JPY+GBP.EUR.SP00.A?format=csvdata&startPeriod=1999-01-01", timeout=300)
    rows = [dict(date=dt.date.fromisoformat(x["TIME_PERIOD"]), currency=x["CURRENCY"], per_eur=num(x["OBS_VALUE"])) for x in csv.DictReader(io.StringIO(r.stdout)) if num(x["OBS_VALUE"])]
    write("ecb_fx", "all", rows, ["date", "currency", "per_eur"])
    print("ecb", len(rows))


def comtrade_oil():
    """UN Comtrade (public preview API): India's monthly imports of crude (HS 2709), petroleum products (2710) and
    petroleum gases incl. LNG/LPG (2711) by partner country, India-reported. Resumable: months already stored are skipped;
    when the public quota is exhausted the job waits for it to refill (the API states the wait), so no month is stored empty.
    -> warehouse/comtrade_oil_partner"""
    import re as _re
    import duckdb
    ref = json.loads(curl("https://comtradeapi.un.org/files/v1/app/reference/partnerAreas.json").stdout)
    names = {int(r["id"]): r["text"] for r in ref.get("results", []) if str(r.get("id", "")).lstrip("-").isdigit()}
    cols = ["month", "hs", "partner_code", "partner", "value_usd", "net_kg"]
    have, rows = set(), []
    if os.path.isdir(os.path.join(WH, "comtrade_oil_partner")):
        old = duckdb.sql(f"select * from read_parquet('{WH}/comtrade_oil_partner/*.parquet')").fetchall()
        rows = [dict(zip(cols, r)) for r in old]
        have = {(r["month"], r["hs"]) for r in rows}
    y, m = 2019, 1
    while dt.date(y, m, 1) < TODAY.replace(day=1):
        per, d0 = f"{y}{m:02d}", dt.date(y, m, 1)
        for cmd in ("2709", "2710", "2711"):
            if (d0, cmd) in have:
                continue
            data = None
            for k in range(8):
                r = curl(f"https://comtradeapi.un.org/public/v1/preview/C/M/HS?reporterCode=699&period={per}&cmdCode={cmd}&flowCode=M", timeout=90)
                try:
                    d = json.loads(r.stdout)
                except Exception:
                    time.sleep(10); continue
                if d.get("statusCode") == 403 and "quota" in str(d.get("message", "")).lower():
                    mt = _re.search(r"(\d+):(\d+):(\d+)", d["message"])
                    wait = (int(mt.group(1)) * 3600 + int(mt.group(2)) * 60 + int(mt.group(3)) + 30) if mt else 900
                    print("comtrade quota; waiting", wait, "s", flush=True); time.sleep(wait); continue
                if "data" in d:
                    data = d["data"]; break
                time.sleep(10)
            if data is None:
                print("comtrade failed", per, cmd, flush=True); continue
            for x in data:
                pc = x.get("partnerCode")
                rows.append(dict(month=d0, hs=cmd, partner_code=pc, partner=names.get(pc, str(pc)), value_usd=x.get("primaryValue"), net_kg=x.get("netWgt")))
            if not data:
                print("comtrade empty (not yet reported)", per, cmd, flush=True)
            time.sleep(1.5)
        write("comtrade_oil_partner", "all", rows, cols)
        print("comtrade_oil", per, len(rows), flush=True)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    print("comtrade_oil_partner", len(rows))


JOBS = dict(comtrade_oil=comtrade_oil, nse_lists=nse_lists, ports=ports, firms=firms, wiki=wiki, cboe=cboe, treasury=treasury, ecb=ecb)
if __name__ == "__main__":
    for j in sys.argv[1:]:
        try:
            JOBS[j]()
        except Exception as e:
            print("JOB FAILED", j, repr(e)[:200], flush=True)
        print("DONE", j, flush=True)
