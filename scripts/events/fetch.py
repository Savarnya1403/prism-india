#!/usr/bin/env python3
"""Events, mobility and disruption feeds for India. Every fetcher is incremental and keyless.

  gdelt     GDELT 1.0 daily event files (data.gdeltproject.org/events), events whose action is located in India.
            Machine-coded from news (CAMEO); each row keeps its source article URL. -> warehouse/gdelt_in/<YYYY-MM>.parquet
  dgca      DGCA monthly domestic traffic reports (public S3): passengers and market share by airline, cancellation rate,
            on-time performance by airline and airport. -> warehouse/dgca_*
  opensky   OpenSky Network live state vectors over India (anonymous API); one snapshot per run, by airline callsign.
            -> warehouse/opensky_snap/<YYYY-MM>.parquet   (history builds as the job is scheduled)
  quakes    USGS earthquake catalogue, M>=3.5, India and neighbourhood box, since 2019. -> warehouse/usgs_quakes
  gdacs     GDACS (EU JRC / UN OCHA) disaster alerts for India since 2019. -> warehouse/gdacs_in
  deals     NSE bulk and block deals for the current day (nsearchives CSV), appended. -> warehouse/nse_deals
  mandi     Agmarknet daily mandi prices via data.gov.in (set DATA_GOV_IN_KEY for full pages). -> warehouse/agmark
Usage: fetch.py [job ...]
"""
import csv, datetime as dt, io, json, os, re, subprocess, sys, time, urllib.parse, zipfile
from concurrent.futures import ThreadPoolExecutor
import pyarrow as pa, pyarrow.parquet as pq
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
RAW = os.path.join(ROOT, "data", "sources", "events")
UA = "PRISM-India-research/1.0"
TODAY = dt.date.today()


def curl(url, out=None, timeout=120, head=False):
    cmd = ["curl", "-sSL", "-m", str(timeout), "-A", UA] + (["-I"] if head else []) + (["-o", out] if out else []) + [url]
    r = subprocess.run(cmd, capture_output=True, text=not out)
    return r


def write(table, part, rows, cols):
    os.makedirs(os.path.join(WH, table), exist_ok=True)
    pq.write_table(pa.table({c: [r.get(c) for r in rows] for c in cols}), os.path.join(WH, table, f"{part}.parquet"), compression="zstd")


def read(table, part):
    p = os.path.join(WH, table, f"{part}.parquet")
    return pq.read_table(p).to_pylist() if os.path.exists(p) else []


# ------------------------------------------------------------------ GDELT
GCOLS = ["date", "event_id", "root", "code", "quad", "goldstein", "mentions", "sources", "articles", "tone", "actor1", "actor1_type", "actor2", "actor2_type",
         "place", "state", "geo_type", "lat", "lon", "url"]
TRANSPORT = re.compile(r"rail|train|railway|metro|highway|road-block|roadblock|blockade|airport|flight|airline|port-|truck|transport|chakka|roko", re.I)


def gdelt_day(d):
    tag = d.strftime("%Y%m%d")
    tmp = os.path.join(RAW, "gdelt", f"{tag}.zip")
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    for _ in range(3):
        curl(f"http://data.gdeltproject.org/events/{tag}.export.CSV.zip", tmp, 300)
        try:
            z = zipfile.ZipFile(tmp); break
        except Exception:
            time.sleep(5); z = None
    if z is None:
        return tag, []
    out = []
    with z.open(z.namelist()[0]) as fh:
        for ln in io.TextIOWrapper(fh, encoding="utf-8", errors="ignore"):
            c = ln.rstrip("\n").split("\t")
            if len(c) < 58 or c[51] != "IN":
                continue
            parts = [p.strip() for p in c[50].split(",")]
            state = parts[-2] if len(parts) >= 3 else (parts[0] if len(parts) == 2 else "")
            f = lambda x: float(x) if x not in ("", None) else None
            out.append(dict(date=dt.date(int(c[1][:4]), int(c[1][4:6]), int(c[1][6:8])), event_id=int(c[0]), root=c[28], code=c[26], quad=int(c[29] or 0),
                            goldstein=f(c[30]), mentions=int(c[31] or 0), sources=int(c[32] or 0), articles=int(c[33] or 0), tone=f(c[34]),
                            actor1=c[6], actor1_type=c[12], actor2=c[16], actor2_type=c[22], place=c[50], state=state, geo_type=int(c[49] or 0),
                            lat=f(c[53]), lon=f(c[54]), url=c[57]))
    os.remove(tmp)
    return tag, out


def gdelt(days=int(os.environ.get("GDELT_DAYS", "365"))):
    # a day counts as fetched only if its own daily file was read: GDELT rows carry the event date, and articles
    # often mention past dates, so a few rows on a date do not mean that day's file was downloaded (>= 1,000 rows does)
    from collections import Counter
    cnt = Counter()
    for f in os.listdir(os.path.join(WH, "gdelt_in")) if os.path.exists(os.path.join(WH, "gdelt_in")) else []:
        cnt.update(pq.read_table(os.path.join(WH, "gdelt_in", f), columns=["date"]).column("date").to_pylist())
    have = {d for d, n in cnt.items() if n >= 1000}
    todo = [TODAY - dt.timedelta(k) for k in range(1, days + 1)]
    todo = [d for d in todo if d not in have]
    print("gdelt days to fetch", len(todo), flush=True)
    by = {}
    with ThreadPoolExecutor(6) as ex:
        for tag, rows in ex.map(gdelt_day, todo):
            print("gdelt", tag, len(rows), flush=True)
            for r in rows:
                by.setdefault(r["date"].strftime("%Y-%m"), []).append(r)
    for mk, rows in by.items():
        old = read("gdelt_in", mk)
        seen = {r["event_id"] for r in old}
        allr = old + [r for r in rows if r["event_id"] not in seen]
        write("gdelt_in", mk, allr, GCOLS)
    print("gdelt done", sum(len(v) for v in by.values()), flush=True)


# ------------------------------------------------------------------ DGCA
DGCA_S3 = "https://public-prd-dgca.s3.ap-south-1.amazonaws.com/InventoryList/dataReports/aviationDataStatistics/airTransport/domestic/airTraffic/"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
MABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def dgca_find():
    os.makedirs(os.path.join(RAW, "dgca"), exist_ok=True)
    got = []
    for y in range(2023, TODAY.year + 1):
        for mi in range(12):
            if dt.date(y, mi + 1, 1) > TODAY:
                break
            p = os.path.join(RAW, "dgca", f"{y}-{mi + 1:02d}.pdf")
            if os.path.exists(p):
                got.append((y, mi + 1, p)); continue
            m, yy = MONTHS[mi], str(y)[2:]
            for name in {f"traffic Data {m} {yy}.pdf", f"traffic Data {MABBR[mi]} {yy}.pdf", f"traffic Data {m[:4]} {yy}.pdf", f"Traffic Data {m} {yy}.pdf",
                         f"traffic Data {m} {y}.pdf", f"traffic data {m} {yy}.pdf"}:
                u = DGCA_S3 + urllib.parse.quote(name)
                if " 200" in curl(u, head=True, timeout=20).stdout.split("\n")[0]:
                    curl(u, p, 120); got.append((y, mi + 1, p)); print("dgca", y, mi + 1, name, flush=True); break
    return got


def num(s):
    try:
        return float(s.replace(",", ""))
    except Exception:
        return None


def dgca_parse(y, m, path):
    import pdfplumber
    share, cancel, otp_air, otp_apt, load = [], [], [], [], []
    with pdfplumber.open(path) as pdf:
        for pg in pdf.pages:
            t = pg.extract_text() or ""
            if "MARKET SHARE OF SCHEDULED DOMESTIC AIRLINES" in t:
                ws = pg.extract_words()
                def vals_of(ln):  # numbers, '-' = no service (kept as an empty column), footnote stars stripped
                    out = []
                    for x in ln.replace("Pax Carried", "").replace("Market Share", "").split():
                        x = x.rstrip("*")
                        if x in ("-", "–"):
                            out.append(None)
                        elif num(x) is not None:
                            out.append(num(x))
                    return out
                tl = [ln.strip() for ln in t.splitlines()]
                # header columns: x-centres of the values on the first Pax Carried row; names from the band above it
                pax_words = [w for w in ws if w["text"] == "Pax"]
                if not pax_words:
                    continue
                ptop = min(w["top"] for w in pax_words)
                first = sorted([w for w in ws if abs(w["top"] - ptop) < 3 and (num(w["text"].rstrip("*")) is not None or w["text"] in ("-", "–"))], key=lambda w: w["x0"])
                cols = [(w["x0"] + w["x1"]) / 2 for w in first]
                cap = [w for w in ws if w["text"].startswith("Passengers") and w["top"] < ptop]
                htop = max(w["top"] for w in cap) + 4 if cap else ptop - 40
                names = [[] for _ in cols]
                for w in sorted([w for w in ws if htop < w["top"] < ptop - 2 and w["text"] != "Month"], key=lambda w: (round(w["top"]), w["x0"])):
                    cx = (w["x0"] + w["x1"]) / 2
                    k = min(range(len(cols)), key=lambda i: abs(cols[i] - cx))
                    if abs(cols[k] - cx) < 40:
                        names[k].append(w["text"])
                names = [re.sub(r"\*+", "", " ".join(n)).replace("Spice Jet", "SpiceJet").strip() for n in names]
                for i, ln in enumerate(tl):
                    mo = next((k for k, ab in enumerate(MABBR) if re.fullmatch(rf"{ab}[a-z]*", ln)), None)
                    if mo is None or i == 0 or i + 1 >= len(tl):
                        continue
                    pv, sv = vals_of(tl[i - 1]), vals_of(tl[i + 1])
                    if tl[i - 1].startswith("Pax Carried") and tl[i + 1].startswith("Market Share") and len(pv) == len(cols) == len(sv):
                        for nm, v1, v2 in zip(names, pv, sv):
                            if v1 is None:
                                continue
                            share.append(dict(month=f"{y}-{mo + 1:02d}", airline=nm, metric="pax", value=v1, report=os.path.basename(path)))
                            share.append(dict(month=f"{y}-{mo + 1:02d}", airline=nm, metric="share", value=v2, report=os.path.basename(path)))
            if "cancellation rate" in t.lower() and "Airline-wise details of cancellations" in t:
                seg = t.split("Airline-wise details of cancellations", 1)[1].split("0.00 10.00", 1)[0]
                for a, v in re.findall(r"\n([A-Za-z][A-Za-z0-9 ]+?)\s+(\d+\.\d+)", seg):
                    cancel.append(dict(month=f"{y}-{m:02d}", airline=a.strip().replace("Spice Jet", "SpiceJet"), value=float(v)))
                mm = re.search(r"overall cancellation rate[^%]*?has been\s+([\d.]+)\s*%", t, re.S)
                if mm:
                    cancel.append(dict(month=f"{y}-{m:02d}", airline="All scheduled", value=float(mm.group(1))))
            if "OTP at Ten Major Airports" in t or "On-Time Performance" in t:
                for blk, target in ((t.split("OTP at Ten Major Airports", 1)[1].split("0 20 40", 1)[0] if "OTP at Ten Major Airports" in t else "", otp_air),
                                    (t.split("OTP of Ten Major Airports", 1)[1].split("0 20 40", 1)[0] if "OTP of Ten Major Airports" in t else "", otp_apt)):
                    for a, v in re.findall(r"\n?([A-Za-z][A-Za-z ]+?)\s+(\d+\.\d)", blk):
                        target.append(dict(month=f"{y}-{m:02d}", name=a.strip().replace("Spice Jet", "SpiceJet"), value=float(v)))
    return share, cancel, otp_air, otp_apt


def dgca():
    sh, ca, oa, op = {}, [], [], []
    for y, m, p in sorted(dgca_find()):
        try:
            s, c, a, o = dgca_parse(y, m, p)
        except Exception as e:
            print("dgca parse error", p, e); continue
        for r in s:  # later reports restate earlier months of the same year; keep the latest report's value
            sh[(r["month"], r["airline"], r["metric"])] = r
        ca += c; oa += a; op += o
        print("dgca parsed", y, m, len(s), len(c), len(a), len(o), flush=True)
    write("dgca_share", "all", list(sh.values()), ["month", "airline", "metric", "value", "report"])
    write("dgca_cancel", "all", ca, ["month", "airline", "value"])
    write("dgca_otp_airline", "all", oa, ["month", "name", "value"])
    write("dgca_otp_airport", "all", op, ["month", "name", "value"])
    print("dgca rows", len(sh), len(ca), len(oa), len(op))


# ------------------------------------------------------------------ OpenSky
def opensky():
    r = curl("https://opensky-network.org/api/states/all?lamin=6.5&lomin=68&lamax=37.5&lomax=97.5", timeout=60)
    try:
        j = json.loads(r.stdout)
    except Exception:
        print("opensky failed", r.stdout[:200]); return
    ts = dt.datetime.utcfromtimestamp(j["time"])
    rows = []
    for s in j.get("states") or []:
        cs = (s[1] or "").strip()
        rows.append(dict(ts=ts, icao24=s[0], callsign=cs, airline=cs[:3] if re.match(r"^[A-Z]{3}\d", cs) else "", origin=s[2], lon=s[5], lat=s[6],
                         baro_alt=s[7], on_ground=bool(s[8]), velocity=s[9], heading=s[10]))
    mk = ts.strftime("%Y-%m")
    old = read("opensky_snap", mk)
    write("opensky_snap", mk, old + rows, ["ts", "icao24", "callsign", "airline", "origin", "lon", "lat", "baro_alt", "on_ground", "velocity", "heading"])
    print("opensky", ts, len(rows), "aircraft", flush=True)


# ------------------------------------------------------------------ USGS / GDACS
def quakes():
    rows = []
    for y in range(2019, TODAY.year + 1):
        u = ("https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&minmagnitude=3.5&minlatitude=6&maxlatitude=37.5&minlongitude=68&maxlongitude=97.5"
             f"&starttime={y}-01-01&endtime={y}-12-31T23:59:59")
        j = json.loads(curl(u, timeout=120).stdout)
        for f in j["features"]:
            p = f["properties"]; g = f["geometry"]["coordinates"]
            rows.append(dict(time=dt.datetime.utcfromtimestamp(p["time"] / 1000), mag=p["mag"], place=p["place"], lon=g[0], lat=g[1], depth_km=g[2],
                             felt=p.get("felt"), alert=p.get("alert"), tsunami=p.get("tsunami"), url=p["url"]))
        time.sleep(1)
    write("usgs_quakes", "all", rows, ["time", "mag", "place", "lon", "lat", "depth_km", "felt", "alert", "tsunami", "url"])
    print("quakes", len(rows))


def gdacs():
    rows = []
    for y in range(2019, TODAY.year + 1):
        u = f"https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH?country=India&fromDate={y}-01-01&toDate={y}-12-31&pageSize=100"
        for page in range(1, 6):
            try:
                j = json.loads(curl(u + f"&pageNumber={page}", timeout=120).stdout)
            except Exception:
                break
            fs = j.get("features") or []
            for f in fs:
                p = f["properties"]
                rows.append(dict(event_id=f"{p.get('eventtype')}{p.get('eventid')}", type=p.get("eventtype"), name=p.get("name") or p.get("eventname"), alert=p.get("alertlevel"),
                                 score=p.get("alertscore"), start=p.get("fromdate"), end=p.get("todate"), country=p.get("country"), severity=(p.get("severitydata") or {}).get("severitytext"),
                                 url=(p.get("url") or {}).get("report") if isinstance(p.get("url"), dict) else p.get("url")))
            if len(fs) < 100:
                break
            time.sleep(1)
    uniq = {r["event_id"]: r for r in rows}
    write("gdacs_in", "all", list(uniq.values()), ["event_id", "type", "name", "alert", "score", "start", "end", "country", "severity", "url"])
    print("gdacs", len(uniq))


# ------------------------------------------------------------------ NSE deals
def deals():
    rows = []
    for kind in ("bulk", "block"):
        r = curl(f"https://nsearchives.nseindia.com/content/equities/{kind}.csv", timeout=60)
        for x in csv.DictReader(io.StringIO(r.stdout)):
            x = {k.strip(): (v or "").strip() for k, v in x.items() if k}
            try:
                d = dt.datetime.strptime(x.get("Date", ""), "%d-%b-%Y").date()
            except ValueError:
                continue
            rows.append(dict(date=d, kind=kind, symbol=x.get("Symbol"), name=x.get("Security Name"), client=x.get("Client Name"), side=x.get("Buy/Sell"),
                             qty=num(x.get("Quantity Traded", "")), price=num(x.get("Trade Price / Wght. Avg. Price", ""))))
    old = read("nse_deals", "all")
    key = lambda r: (str(r["date"]), r["kind"], r["symbol"], r["client"], r["side"], r["qty"], r["price"])
    seen = {key(r) for r in old}
    allr = old + [r for r in rows if key(r) not in seen]
    write("nse_deals", "all", allr, ["date", "kind", "symbol", "name", "client", "side", "qty", "price"])
    print("nse deals new", len(allr) - len(old), "total", len(allr))


# ------------------------------------------------------------------ Agmarknet
def mandi(max_calls=int(os.environ.get("MANDI_CALLS", "120"))):
    key = os.environ.get("DATA_GOV_IN_KEY", "579b464db66ec23bdd000001cdd3946e44ce4aad7209ff7b23ac571b")
    rows, off = [], 0
    for _ in range(max_calls):
        u = f"https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070?api-key={key}&format=json&limit=1000&offset={off}"
        try:
            j = json.loads(curl(u, timeout=60).stdout)
        except Exception:
            break
        recs = j.get("records") or []
        for x in recs:
            try:
                d = dt.datetime.strptime(x["arrival_date"], "%d/%m/%Y").date()
            except Exception:
                continue
            rows.append(dict(date=d, state=x.get("state"), district=x.get("district"), market=x.get("market"), commodity=x.get("commodity"), variety=x.get("variety"),
                             min_price=num(str(x.get("min_price"))), max_price=num(str(x.get("max_price"))), modal_price=num(str(x.get("modal_price")))))
        off += len(recs)
        if not recs or off >= int(j.get("total") or 0):
            break
        time.sleep(0.5)
    if not rows:
        print("mandi none"); return
    mk = rows[0]["date"].strftime("%Y-%m")
    old = read("agmark", mk)
    key_ = lambda r: (str(r["date"]), r["market"], r["commodity"], r["variety"])
    seen = {key_(r) for r in old}
    write("agmark", mk, old + [r for r in rows if key_(r) not in seen], ["date", "state", "district", "market", "commodity", "variety", "min_price", "max_price", "modal_price"])
    print("mandi rows", len(rows))


JOBS = dict(gdelt=gdelt, dgca=dgca, opensky=opensky, quakes=quakes, gdacs=gdacs, deals=deals, mandi=mandi)
if __name__ == "__main__":
    for j in sys.argv[1:] or ["opensky", "deals", "mandi", "quakes", "gdacs", "dgca", "gdelt"]:
        try:
            JOBS[j]()
        except Exception as e:
            print("JOB FAILED", j, repr(e)[:300], flush=True)
        print("DONE", j, flush=True)
