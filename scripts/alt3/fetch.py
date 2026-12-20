#!/usr/bin/env python3
"""Trading-proxy feeds from credible open sources (keyless).

  comtrade  UN Comtrade monthly, HS 2-digit: India's exports and imports (partner World) and US-reported imports from India
            (mirror data, the demand side for Indian exporters), 2019 onward.            -> warehouse/comtrade_monthly
  amfi      AMFI monthly industry report (portal.amfiindia.com/spages/am<mon><yyyy>repo.xls): folios, gross inflow,
            redemption, net flow and AUM by fund category, in the current report format.  -> warehouse/amfi_monthly
  bis       Bank for International Settlements statistics API: India residential property prices, credit to the private
            non-financial sector, debt service ratio, policy rate, USD/INR, effective exchange rates. -> warehouse/bis_india
  portwatch IMF PortWatch (IMF and University of Oxford), from AIS vessel positions: daily port calls and import/export
            volume estimates (metric tons) by vessel type for every Indian port, and daily transits through 28 global
            chokepoints (Hormuz, Malacca, Bab el-Mandeb, Suez...), 2019 onward. Public ArcGIS feature services.
                                                                              -> warehouse/portwatch_ports, portwatch_chokepoints
  tranco    Tranco research top-sites list (KU Leuven/Stony Brook), first day of each month since 2019-06: rank of the
            consumer-facing domains of NSE-listed companies (web-traffic proxy).         -> warehouse/tranco_ranks
Usage: fetch.py [job ...]
"""
import time, csv, datetime as dt, io, json, os, re, subprocess, sys, time
import pyarrow as pa, pyarrow.parquet as pq
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
RAW = os.path.join(ROOT, "data", "sources", "alt3")
TMP = os.path.join(ROOT, "data", "raw_tmp")
TODAY = dt.date.today()
os.makedirs(RAW, exist_ok=True); os.makedirs(TMP, exist_ok=True)
UA = "PRISM-India-research/1.0"


def curl(url, out=None, timeout=120, ua=UA):
    return subprocess.run(["curl", "-sSL", "-m", str(timeout), "-A", ua] + (["-o", out] if out else []) + [url], capture_output=True, text=not out)


def write(table, part, rows, cols):
    os.makedirs(os.path.join(WH, table), exist_ok=True)
    pq.write_table(pa.table({c: [r.get(c) for r in rows] for c in cols}), os.path.join(WH, table, f"{part}.parquet"), compression="zstd")


def months(start):
    y, m = start
    while dt.date(y, m, 1) < TODAY.replace(day=1):
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


# ------------------------------------------------------------------ Comtrade monthly
def comtrade():
    ref = json.loads(curl("https://comtradeapi.un.org/files/v1/app/reference/HS.json").stdout)
    desc = {x["id"]: x["text"] for x in ref["results"]}
    rows = []
    cache = os.path.join(RAW, "comtrade_m"); os.makedirs(cache, exist_ok=True)
    for y, m in months((2019, 1)):
        per = f"{y}{m:02d}"
        for rep, partner, flow, label in ((699, 0, "X", "India exports"), (699, 0, "M", "India imports"), (842, 699, "M", "US imports from India")):
            p = os.path.join(cache, f"{rep}_{partner}_{flow}_{per}.json")
            if not os.path.exists(p):
                d = None
                for i in range(4):
                    r = curl(f"https://comtradeapi.un.org/public/v1/preview/C/M/HS?reporterCode={rep}&period={per}&partnerCode={partner}&flowCode={flow}&cmdCode=AG2", timeout=90)
                    time.sleep(2.5)
                    try:
                        d = json.loads(r.stdout)
                        if "data" in d:
                            break
                    except Exception:
                        time.sleep(10 * (i + 1))
                if not d or "data" not in d:
                    continue
                if not d["data"]:   # not yet reported: do not cache, try next run
                    continue
                json.dump(d, open(p, "w"))
            d = json.load(open(p))
            for x in d["data"]:
                if x.get("customsCode") not in (None, "C00") or x.get("motCode") not in (None, 0) or x.get("partner2Code") not in (None, 0):
                    continue
                rows.append(dict(month=f"{y}-{m:02d}", series=label, hs2=x["cmdCode"], description=desc.get(x["cmdCode"], ""), value_usd=x.get("primaryValue")))
        print("comtrade", y, m, len(rows), flush=True)
    write("comtrade_monthly", "all", rows, ["month", "series", "hs2", "description", "value_usd"])
    print("comtrade rows", len(rows))


# ------------------------------------------------------------------ AMFI monthly
MON3 = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def amfi():
    import xlrd
    rows = []
    for y, m in months((2019, 1)):
        p = os.path.join(RAW, "amfi", f"am{MON3[m - 1]}{y}repo.xls")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if not os.path.exists(p):
            curl(f"https://portal.amfiindia.com/spages/am{MON3[m - 1]}{y}repo.xls", p, 90, "Mozilla/5.0"); time.sleep(0.5)
        try:
            wb = xlrd.open_workbook(p)
        except Exception:
            continue
        sh = wb.sheet_by_index(0)
        head = next((i for i in range(min(sh.nrows, 15)) if "Scheme Name" in " ".join(str(v) for v in sh.row_values(i))), None)
        if head is None:
            continue   # older report format
        group = ""
        for i in range(head + 1, sh.nrows):
            r = sh.row_values(i)
            name = str(r[1]).strip()
            if not name:
                continue
            nums = []
            for v in r[2:9]:
                try:
                    nums.append(float(v))
                except (TypeError, ValueError):
                    nums.append(None)
            if all(v is None for v in nums):
                group = name; continue
            rows.append(dict(month=f"{y}-{m:02d}", group=group, category=name, schemes=nums[0], folios=nums[1], gross_inflow_cr=nums[2], redemption_cr=nums[3],
                             net_flow_cr=nums[4], aum_cr=nums[5], avg_aum_cr=nums[6]))
        print("amfi", y, m, len(rows), flush=True)
    write("amfi_monthly", "all", rows, ["month", "group", "category", "schemes", "folios", "gross_inflow_cr", "redemption_cr", "net_flow_cr", "aum_cr", "avg_aum_cr"])
    print("amfi rows", len(rows), "months", len({r['month'] for r in rows}))


# ------------------------------------------------------------------ BIS
BIS = {"Residential property prices, nominal (2010=100)": "WS_SPP/Q.IN.N.628", "Residential property prices, real (2010=100)": "WS_SPP/Q.IN.R.628",
       "Credit to private non-financial sector, % of GDP": "WS_TC/Q.IN.P.A.M.770.A", "Debt service ratio, private non-financial sector, %": "WS_DSR/Q.IN.P",
       "Central bank policy rate, %": "WS_CBPOL/M.IN", "USD/INR, period average": "WS_XRU/M.IN.INR.A", "Real effective exchange rate, broad (2020=100)": "WS_EER/M.R.B.IN",
       "Nominal effective exchange rate, broad (2020=100)": "WS_EER/M.N.B.IN"}


def bis():
    rows = []
    for name, key in BIS.items():
        flow, k = key.split("/")
        r = curl(f"https://stats.bis.org/api/v1/data/{flow}/{k}?format=csv", timeout=90)  # unversioned flow = latest published structure
        for x in csv.DictReader(io.StringIO(r.stdout)):
            v = x.get("OBS_VALUE")
            if v not in (None, "", "NaN"):
                rows.append(dict(series=name, key=key, period=x.get("TIME_PERIOD"), value=float(v)))
        print("bis", name, len(rows), flush=True)
        time.sleep(1)
    write("bis_india", "all", rows, ["series", "key", "period", "value"])


# ------------------------------------------------------------------ Tranco
DOMAINS = {  # consumer-facing domain -> NSE symbol of the listed owner (checked against the warehouse at derive time)
    "zomato.com": "ETERNAL", "blinkit.com": "ETERNAL", "swiggy.com": "SWIGGY", "nykaa.com": "NYKAA", "paytm.com": "PAYTM", "policybazaar.com": "POLICYBZR",
    "naukri.com": "NAUKRI", "99acres.com": "NAUKRI", "shiksha.com": "NAUKRI", "indiamart.com": "INDIAMART", "justdial.com": "JUSTDIAL", "irctc.co.in": "IRCTC",
    "easemytrip.com": "EASEMYTRIP", "ixigo.com": "IXIGO", "cartrade.com": "CARTRADE", "carwale.com": "CARTRADE", "bikewale.com": "CARTRADE", "angelone.in": "ANGELONE",
    "groww.in": "GROWW", "5paisa.com": "5PAISA", "motilaloswal.com": "MOTILALOFS", "hdfcbank.com": "HDFCBANK", "icicibank.com": "ICICIBANK", "onlinesbi.sbi": "SBIN",
    "axisbank.com": "AXISBANK", "kotak.com": "KOTAKBANK", "bajajfinserv.in": "BAJFINANCE", "jio.com": "RELIANCE", "ajio.com": "RELIANCE", "jiomart.com": "RELIANCE",
    "airtel.in": "BHARTIARTL", "myvi.in": "IDEA", "dmart.in": "DMART", "lenskart.com": "LENSKART", "urbancompany.com": "URBANCO", "meesho.com": "MEESHO",
    "firstcry.com": "FIRSTCRY", "zee5.com": "ZEEL", "ndtv.com": "NDTV", "indiatoday.in": "TVTODAY", "hindustantimes.com": "HTMEDIA", "moneycontrol.com": "NETWORK18",
    "news18.com": "NETWORK18", "delhivery.com": "DELHIVERY", "nazara.com": "NAZARA", "infoedge.in": "NAUKRI", "tatamotors.com": "TATAMOTORS", "marutisuzuki.com": "MARUTI",
    "heromotocorp.com": "HEROMOTOCO", "olaelectric.com": "OLAELEC", "titan.co.in": "TITAN", "tanishq.co.in": "TITAN", "asianpaints.com": "ASIANPAINT",
    "licindia.in": "LICI", "hdfclife.com": "HDFCLIFE", "sbilife.co.in": "SBILIFE", "iciciprulife.com": "ICICIPRULI", "starhealth.in": "STARHEALTH",
    "pvrcinemas.com": "PVRINOX", "inoxmovies.com": "PVRINOX", "jubilantfoodworks.com": "JUBLFOOD", "dominos.co.in": "JUBLFOOD", "infosys.com": "INFY", "tcs.com": "TCS",
    "wipro.com": "WIPRO", "hcltech.com": "HCLTECH", "zensar.com": "ZENSARTECH", "mapmyindia.com": "MAPMYINDIA", "mobikwik.com": "MOBIKWIK", "bseindia.com": "BSE",
    "mcxindia.com": "MCX", "cdslindia.com": "CDSL", "camsonline.com": "CAMS", "kfintech.com": "KFINTECH"}


def tranco():
    rows = []
    cache = os.path.join(RAW, "tranco"); os.makedirs(cache, exist_ok=True)
    for y, m in months((2019, 6)):
        p = os.path.join(cache, f"{y}-{m:02d}.json")
        if not os.path.exists(p):
            meta = json.loads(curl(f"https://tranco-list.eu/api/lists/date/{y}-{m:02d}-01", timeout=60).stdout or "{}")
            if not meta.get("download"):
                print("tranco no list", y, m, flush=True); continue
            tmp = os.path.join(TMP, "tranco.csv")
            curl(meta["download"], tmp, 600)
            found = {}
            try:
                for ln in open(tmp, encoding="utf-8", errors="ignore"):
                    rk, dom = ln.strip().split(",", 1)
                    if dom in DOMAINS:
                        found[dom] = int(rk)
            except Exception as e:
                print("tranco parse", y, m, e); continue
            os.remove(tmp)
            json.dump(dict(list_id=meta.get("list_id"), ranks=found), open(p, "w"))
            time.sleep(1)
        d = json.load(open(p))
        for dom, sym in DOMAINS.items():
            rows.append(dict(month=f"{y}-{m:02d}", domain=dom, symbol=sym, rank=d["ranks"].get(dom), list_id=d["list_id"]))
        print("tranco", y, m, len(d["ranks"]), flush=True)
    write("tranco_ranks", "all", rows, ["month", "domain", "symbol", "rank", "list_id"])


PW = "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services"


def _arcgis(layer, where):
    rows, off = [], 0
    while True:
        u = f"{PW}/{layer}/FeatureServer/0/query?" + __import__("urllib.parse").parse.urlencode({"where": where, "outFields": "*", "resultOffset": off, "resultRecordCount": 2000,
                                                                                                    "orderByFields": "ObjectId", "f": "json"})
        d = None
        for i in range(4):
            try:
                d = json.loads(curl(u, timeout=120).stdout); break
            except Exception:
                time.sleep(5 * (i + 1))
        fs = (d or {}).get("features") or []
        rows += [f["attributes"] for f in fs]
        if not fs:   # the service caps pages (often 1,000 rows); keep paging until a page comes back empty
            return rows
        off += len(fs)
        if off % 20000 == 0:
            print(layer, off, flush=True)


def portwatch():
    ports = _arcgis("Daily_Ports_Data", "country='India'")
    cols = [c for c in ports[0] if c not in ("ObjectId", "year", "month", "day")]
    write("portwatch_ports", "all", ports, cols)
    print("portwatch ports rows", len(ports), flush=True)
    ch = _arcgis("Daily_Chokepoints_Data", "1=1")
    ccols = [c for c in ch[0] if c not in ("ObjectId", "year", "month", "day")]
    write("portwatch_chokepoints", "all", ch, ccols)
    print("portwatch chokepoints rows", len(ch), ccols[:12], flush=True)


RE_ZONES = [("Bhadla, Rajasthan (solar)", 27.53, 71.91), ("Khavda, Gujarat (solar+wind)", 24.12, 69.50), ("Pavagada, Karnataka (solar)", 14.25, 77.43),
            ("Muppandal, Tamil Nadu (wind)", 8.26, 77.55), ("Jaisalmer, Rajasthan (wind)", 26.91, 70.91), ("Anantapur, AP (solar+wind)", 14.68, 77.60),
            ("Rewa, MP (solar)", 24.50, 81.53), ("Kutch coast, Gujarat (wind)", 23.05, 69.00)]


def re_resource():
    """NASA POWER daily all-sky surface shortwave irradiance (kWh/m2/day) and 50 m wind speed (m/s) at renewable zones."""
    rows = []
    end = (TODAY - dt.timedelta(5)).strftime("%Y%m%d")
    for name, la, lo in RE_ZONES:
        d = json.loads(curl(f"https://power.larc.nasa.gov/api/temporal/daily/point?parameters=ALLSKY_SFC_SW_DWN,WS50M&community=RE&longitude={lo}&latitude={la}&start=20190101&end={end}&format=JSON", timeout=120).stdout or "{}")
        pp = d.get("properties", {}).get("parameter", {})
        for k, v in (pp.get("ALLSKY_SFC_SW_DWN") or {}).items():
            w = pp["WS50M"].get(k)
            rows.append(dict(zone=name, date=dt.date(int(k[:4]), int(k[4:6]), int(k[6:])), ghi_kwh_m2=None if v == -999 else v, wind50_ms=None if w == -999 else w))
        print("re", name, len(rows), flush=True); time.sleep(1)
    write("nasa_re_resource", "all", rows, ["zone", "date", "ghi_kwh_m2", "wind50_ms"])


def navhist(start=(2013, 1)):
    """AMFI historical NAV report (portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx), every open- and close-ended
    scheme, month by month. -> warehouse/amfi_nav/<year>.parquet (scheme_code, date, nav) and amfi_schemes (master)."""
    import collections
    master = {}
    by_year = collections.defaultdict(list)
    done_years = {int(f[:4]) for f in os.listdir(os.path.join(WH, "amfi_nav"))} if os.path.isdir(os.path.join(WH, "amfi_nav")) else set()
    for y, m in months(start):
        if y in done_years and y < TODAY.year:
            continue
        a = dt.date(y, m, 1); b = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(1))
        tmp = os.path.join(TMP, "nav.txt")
        for _ in range(4):
            curl(f"https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt={a:%d-%b-%Y}&todt={b:%d-%b-%Y}", tmp, 900, "Mozilla/5.0")
            if os.path.exists(tmp) and os.path.getsize(tmp) > 100_000:
                break
            time.sleep(20)
        else:
            raise RuntimeError(f"navhist {y}-{m:02d} download failed; rerun to resume")   # never write a year with a missing month
        amc = cat = ""; n = 0
        ix = None   # column positions from the header row (the file layout changed over the years)
        for ln in open(tmp, encoding="utf-8", errors="ignore"):
            ln = ln.strip()
            if not ln:
                continue
            c = ln.split(";")
            if c[0].strip() == "Scheme Code":
                h = [x.strip() for x in c]
                ix = (h.index("Net Asset Value"), h.index("Date"), next(i for i, x in enumerate(h) if x.startswith("ISIN Div Payout")))
                continue
            if ix and len(c) > max(ix) and c[0].isdigit():
                try:
                    nav = float(c[ix[0]]); d = dt.datetime.strptime(c[ix[1]].strip(), "%d-%b-%Y").date()
                except ValueError:
                    continue
                code = int(c[0])
                by_year[d.year].append((code, d, nav)); n += 1
                master[code] = (c[1].strip(), c[ix[2]].strip(), amc, cat)
            elif len(c) == 1:
                if "Schemes" in ln and "(" in ln:
                    cat = ln
                elif "Mutual Fund" in ln:
                    amc = ln
        os.remove(tmp)
        print("navhist", y, m, n, flush=True)
        if m == 12 or (y, m) == (TODAY.year, TODAY.month - 1 if TODAY.month > 1 else 12):
            rows = by_year.pop(y, [])
            if rows:
                write("amfi_nav", str(y), [dict(scheme_code=a_, date=b_, nav=c_) for a_, b_, c_ in rows], ["scheme_code", "date", "nav"])
    for y, rows in by_year.items():
        write("amfi_nav", str(y), [dict(scheme_code=a_, date=b_, nav=c_) for a_, b_, c_ in rows], ["scheme_code", "date", "nav"])
    write("amfi_schemes", "all", [dict(scheme_code=k, name=v[0], isin=v[1], amc=v[2], category=v[3]) for k, v in master.items()], ["scheme_code", "name", "isin", "amc", "category"])
    print("navhist schemes", len(master))


OECD_CLI = "https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_CLI,4.1/IND+CHN+USA+G20+OECD+EA20+JPN+GBR.M.LI+BCICP+CCICP...AA...H?startPeriod=2000-01&format=csvfilewithlabels"


def oecd():
    """OECD composite leading indicator (amplitude adjusted), business and consumer confidence: India and main partners."""
    r = curl(OECD_CLI, timeout=180)
    rows = []
    for x in csv.DictReader(io.StringIO(r.stdout)):
        v = x.get("OBS_VALUE")
        if v not in (None, ""):
            rows.append(dict(area=x.get("Reference area") or x.get("REF_AREA"), measure=x.get("Measure") or x.get("MEASURE"), period=x.get("TIME_PERIOD"), value=float(v)))
    write("oecd_cli", "all", rows, ["area", "measure", "period", "value"])
    print("oecd rows", len(rows), sorted({r['area'] for r in rows}), sorted({r['measure'] for r in rows}))


def fao():
    """FAO Food Price Index and sub-indices, monthly, from FAO's current download (base read from the file header: 2014-2016 = 100)."""
    r = curl("https://www.fao.org/media/docs/worldfoodsituationlibraries/wfs-library/food_price_indices_data.csv?download=true", timeout=120)
    lines = r.stdout.splitlines()
    hi = next(i for i, l in enumerate(lines) if l.lower().startswith("date"))
    rows = []
    for x in csv.DictReader(lines[hi:]):
        d = (x.get("Date") or "").strip()
        mo = None
        for fmt in ("%Y-%m", "%b-%y"):
            try:
                mo = dt.datetime.strptime(d, fmt).strftime("%Y-%m"); break
            except ValueError:
                pass
        if not mo:
            continue
        for k, v in x.items():
            if k and k != "Date" and (v or "").strip():
                try:
                    rows.append(dict(month=mo, index=k.strip(), value=float(v)))
                except ValueError:
                    pass
    write("fao_food_prices", "all", rows, ["month", "index", "value"])
    print("fao rows", len(rows), sorted({r['index'] for r in rows}))


def navmaster(start=(2013, 1)):
    """Scheme master with plan (Direct/Regular) and option (Growth/IDCW): one day per month from the AMFI NAV history
    report, so schemes that later closed or merged are included. -> warehouse/amfi_schemes (replaces the name-only master)."""
    master = {}
    for y, m in months(start):
        d0 = dt.date(y, m, 1)
        for k in range(7):          # first weekday with data
            d = d0 + dt.timedelta(k)
            if d.weekday() >= 5:
                continue
            tmp = os.path.join(TMP, "navm.txt")
            curl(f"https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt={d:%d-%b-%Y}&todt={d:%d-%b-%Y}", tmp, 600, "Mozilla/5.0")
            if not os.path.exists(tmp) or os.path.getsize(tmp) < 50_000:
                continue
            amc = cat = ""; ix = None; n = 0
            for ln in open(tmp, encoding="utf-8", errors="ignore"):
                ln = ln.strip()
                if not ln:
                    continue
                c = ln.split(";")
                if c[0].strip() == "Scheme Code":
                    h = [x.strip() for x in c]
                    ix = {k_: (h.index(k_) if k_ in h else None) for k_ in ("Scheme Name", "Plan", "Option")}
                    ix["isin"] = next(i for i, x in enumerate(h) if x.startswith("ISIN Div Payout"))
                    continue
                if ix and c[0].isdigit() and len(c) > ix["isin"]:
                    g = lambda k_: c[ix[k_]].strip() if ix.get(k_) is not None and ix[k_] < len(c) else ""
                    master[int(c[0])] = (g("Scheme Name"), g("Plan"), g("Option"), c[ix["isin"]].strip(), amc, cat, f"{y}-{m:02d}")
                    n += 1
                elif len(c) == 1:
                    if "Schemes" in ln and "(" in ln:
                        cat = ln
                    elif "Mutual Fund" in ln:
                        amc = ln
            os.remove(tmp)
            print("navmaster", y, m, n, flush=True)
            break
    write("amfi_schemes", "all", [dict(scheme_code=k, name=v[0], plan=v[1], option=v[2], isin=v[3], amc=v[4], category=v[5], last_seen=v[6]) for k, v in master.items()],
          ["scheme_code", "name", "plan", "option", "isin", "amc", "category", "last_seen"])
    print("navmaster schemes", len(master))


JOBS = dict(navmaster=navmaster, navhist=navhist, oecd=oecd, fao=fao, re_resource=re_resource, portwatch=portwatch, comtrade=comtrade, amfi=amfi, bis=bis, tranco=tranco)
if __name__ == "__main__":
    for j in sys.argv[1:] or list(JOBS):
        try:
            JOBS[j]()
        except Exception as e:
            import traceback; traceback.print_exc(); print("JOB FAILED", j, repr(e)[:200], flush=True)
        print("DONE", j, flush=True)
