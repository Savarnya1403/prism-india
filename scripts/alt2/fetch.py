#!/usr/bin/env python3
"""Fiscal, healthcare/R&D, company-filing, weather and commodity feeds. All keyless official sources.

  cga       Controller General of Accounts, monthly 'Union Government Accounts at a Glance' (cga.nic.in): budget estimate
            and year-to-date actuals for major subsidies (food, urea, nutrient-based fertiliser, petroleum), tax and
            non-tax revenue, capital expenditure, interest, fiscal and revenue deficit.     -> warehouse/cga_accounts
  fda       US FDA openFDA: drug application approvals (ANDA/NDA, original and supplements, approved and tentative)
            and enforcement recalls for Indian pharma companies, mapped to NSE symbols by explicit sponsor-name
            patterns.                                                         -> warehouse/fda_approvals, fda_recalls
  trials    ClinicalTrials.gov API v2 (US NIH/NLM): trials led by the same companies; India-site trials per year.
                                                                              -> warehouse/ct_trials, ct_india_year
  edgar     SEC EDGAR XBRL company facts for India-headquartered SEC registrants (annual 20-F/10-K values).
                                                                              -> warehouse/sec_facts
  weather   NASA POWER daily max temperature and precipitation for 12 cities since 2019.  -> warehouse/nasa_power
  pinksheet World Bank Commodity Price Data (Pink Sheet), monthly.            -> warehouse/wb_pinksheet
Usage: fetch.py [job ...]
"""
import datetime as dt, html, io, json, os, re, subprocess, sys, time, urllib.parse
import pyarrow as pa, pyarrow.parquet as pq
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
RAW = os.path.join(ROOT, "data", "sources", "alt2")
UA = "PRISM-India-research/1.0 (open-data research; contact via repository)"
TODAY = dt.date.today()
os.makedirs(RAW, exist_ok=True)


def curl(url, out=None, timeout=120, ua=UA):
    r = subprocess.run(["curl", "-sSL", "-m", str(timeout), "-A", ua] + (["-o", out] if out else []) + [url], capture_output=True, text=not out)
    return r


def getj(url, tries=3, pause=0.3):
    for i in range(tries):
        r = curl(url)
        time.sleep(pause)
        try:
            return json.loads(r.stdout)
        except Exception:
            time.sleep(3 * (i + 1))
    return None


def write(table, part, rows, cols):
    os.makedirs(os.path.join(WH, table), exist_ok=True)
    pq.write_table(pa.table({c: [r.get(c) for r in rows] for c in cols}), os.path.join(WH, table, f"{part}.parquet"), compression="zstd")


# ------------------------------------------------------------------ CGA
CGA_LINES = ["Food Subsidy", "Nutrient Based Fertilizers Subsidy", "Urea Subsidy", "Petroleum", "Total Major Subsidies", "Tax Revenue (Net)", "Non-Tax Revenue",
             "Interest Payments", "Capital Expenditure", "Fiscal Deficit", "Revenue Deficit", "Total Expenditure", "Total Receipts"]


def cga_page(y, m):
    fy = f"{y}-{y + 1}" if m >= 4 else f"{y - 1}-{y}"
    p = os.path.join(RAW, "cga", f"{y}-{m:02d}.html")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if not os.path.exists(p) or os.path.getsize(p) < 20000:
        curl(f"https://cga.nic.in/MonthlyReport/Published/{m}/{fy}.aspx", p, 90, "Mozilla/5.0")
        time.sleep(0.5)
    if not os.path.exists(p) or os.path.getsize(p) < 20000:
        return []
    t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " | ", open(p, errors="ignore").read())))
    # CGA pages sometimes split one number across two cells ("60 | | 000.00" = 60000.00); genuine neighbouring cells are
    # separated by six or more boundaries, split numbers by exactly two
    t = re.sub(r"(?<![\d.])(\d{1,3}) \| \| (\d{2,6}\.\d+)(?![\d])", r"\1\2", t)
    rows = []
    for lab in CGA_LINES:
        i = t.find(" " + lab + " ")
        if i < 0:
            continue
        nums = re.findall(r"\|\s*\(?(-?\d[\d,]*\.?\d*)\s*%?\)?\s*(?=\|)", t[i + len(lab) + 1:i + len(lab) + 700])
        vals = [float(x.replace(",", "")) for x in nums]
        if len(vals) >= 2:
            rows.append(dict(month=f"{y}-{m:02d}", fy=fy, line=lab.replace("Petroleum", "Petroleum Subsidy"), be_crore=vals[0], actual_ytd_crore=vals[1],
                             source=f"https://cga.nic.in/MonthlyReport/Published/{m}/{fy}.aspx"))
    return rows


def cga():
    rows = []
    y, m = 2019, 4
    while dt.date(y, m, 1) < TODAY.replace(day=1):
        r = cga_page(y, m)
        # reconciliation: the four subsidy lines must sum to Total Major Subsidies within 1%, else drop that month's subsidy lines
        d = {x["line"]: x for x in r}
        k4 = ["Food Subsidy", "Nutrient Based Fertilizers Subsidy", "Urea Subsidy", "Petroleum Subsidy"]
        if "Total Major Subsidies" in d and all(k in d for k in k4):
            for col in ("actual_ytd_crore", "be_crore"):
                s4, tot = sum(d[k][col] for k in k4), d["Total Major Subsidies"][col]
                if tot and abs(s4 - tot) / tot > 0.01:
                    print("cga reconcile fail", y, m, col, round(s4), round(tot), flush=True)
                    r = [x for x in r if x["line"] not in k4]
                    break
        rows += r
        print("cga", y, m, len(r), flush=True)
        m += 1
        if m == 13:
            y, m = y + 1, 1
    write("cga_accounts", "all", rows, ["month", "fy", "line", "be_crore", "actual_ytd_crore", "source"])
    print("cga rows", len(rows))


# ------------------------------------------------------------------ FDA
PHARMA = [  # NSE symbol, openFDA wildcard, sponsor-name regex (case-insensitive), note
    ("SUNPHARMA", "SUN*", r"^SUN PHARM", ""), ("AUROPHARMA", "AUROBINDO*", r"^AUROBINDO", ""), ("AUROPHARMA", "EUGIA*", r"^EUGIA", "Eugia: Aurobindo subsidiary"),
    ("ZYDUSLIFE", "ZYDUS*", r"^ZYDUS", ""), ("ZYDUSLIFE", "CADILA*", r"^CADILA (HLTHCARE|HEALTHCARE)", "Cadila Healthcare: Zydus's former name"),
    ("DRREDDY", "DR*REDDY*", r"^DR\.? REDDY", ""), ("LUPIN", "LUPIN*", r"^LUPIN", ""), ("CIPLA", "CIPLA*", r"^CIPLA", ""), ("GLENMARK", "GLENMARK*", r"^GLENMARK", ""),
    ("ALKEM", "ALKEM*", r"^ALKEM", ""), ("TORNTPHARM", "TORRENT*", r"^TORRENT", ""), ("APLLTD", "ALEMBIC*", r"^ALEMBIC", ""), ("AJANTPHARM", "AJANTA*", r"^AJANTA", ""),
    ("NATCOPHARM", "NATCO*", r"^NATCO", ""), ("GRANULES", "GRANULES*", r"^GRANULES", ""), ("BIOCON", "BIOCON*", r"^BIOCON", ""), ("GLAND", "GLAND*", r"^GLAND( PHARMA|$)", ""),
    ("IPCALAB", "IPCA*", r"^IPCA", ""), ("LAURUSLABS", "LAURUS*", r"^LAURUS", ""), ("STAR", "STRIDES*", r"^STRIDES", "Strides Pharma Science"),
    ("WOCKPHARMA", "WOCKHARDT*", r"^WOCKHARDT", ""), ("JUBLPHARMA", "JUBILANT*", r"^JUBILANT", ""), ("MARKSANS", "MARKSANS*", r"^MARKSANS", ""),
    ("CAPLIPOINT", "CAPLIN*", r"^CAPLIN", "Caplin Steriles: Caplin Point subsidiary"), ("SHILPAMED", "SHILPA*", r"^SHILPA", ""), ("MANKIND", "MANKIND*", r"^MANKIND", ""),
    ("EMCURE", "EMCURE*", r"^EMCURE", ""), ("UNICHEMLAB", "UNICHEM*", r"^UNICHEM", ""),
]


def fda():
    appr, rec = [], []
    for sym, wc, rx, note in PHARMA:
        skip = 0
        while True:
            d = getj(f"https://api.fda.gov/drug/drugsfda.json?search=sponsor_name:{urllib.parse.quote(wc)}&limit=1000&skip={skip}")
            res = (d or {}).get("results") or []
            for a in res:
                if not re.search(rx, a.get("sponsor_name", ""), re.I):
                    continue
                kind = re.match(r"[A-Z]+", a["application_number"]).group(0)
                for s in a.get("submissions") or []:
                    if s.get("submission_status") in ("AP", "TA") and s.get("submission_status_date"):
                        appr.append(dict(symbol=sym, sponsor=a["sponsor_name"], application=a["application_number"], app_type=kind, sub_type=s.get("submission_type"),
                                         status=s.get("submission_status"), date=dt.datetime.strptime(s["submission_status_date"], "%Y%m%d").date(),
                                         product=((a.get("products") or [{}])[0].get("brand_name") or "")[:80]))
            if len(res) < 1000:
                break
            skip += 1000
        d = getj(f"https://api.fda.gov/drug/enforcement.json?search=recalling_firm:{urllib.parse.quote(wc)}&limit=1000")
        for r in (d or {}).get("results") or []:
            if not re.search(rx, r.get("recalling_firm", "").upper(), re.I):
                continue
            rec.append(dict(symbol=sym, firm=r["recalling_firm"], date=dt.datetime.strptime(r["report_date"], "%Y%m%d").date(), classification=r.get("classification"),
                            status=r.get("status"), reason=(r.get("reason_for_recall") or "")[:240], product=(r.get("product_description") or "")[:160], recall_number=r.get("recall_number")))
        print("fda", sym, wc, len(appr), len(rec), flush=True)
    write("fda_approvals", "all", appr, ["symbol", "sponsor", "application", "app_type", "sub_type", "status", "date", "product"])
    write("fda_recalls", "all", rec, ["symbol", "firm", "date", "classification", "status", "reason", "product", "recall_number"])


# ------------------------------------------------------------------ ClinicalTrials.gov
def trials():
    rows, seen = [], set()
    names = {}
    for sym, wc, rx, note in PHARMA:
        names.setdefault(sym, []).append((wc.rstrip("*").replace("*", " "), rx))
    for sym, pats in names.items():
        for q, rx in pats:
            tok = None
            for _ in range(10):
                u = "https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode({"query.spons": q, "pageSize": 1000, "fields": "NCTId,LeadSponsorName,StartDate,Phase,OverallStatus,Condition,EnrollmentCount", **({"pageToken": tok} if tok else {})})
                d = getj(u)
                for s in (d or {}).get("studies") or []:
                    ps = s.get("protocolSection", {})
                    sp = ps.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name", "")
                    nid = ps.get("identificationModule", {}).get("nctId")
                    if nid in seen or not re.search(rx.replace("^", r"^\W*"), sp.upper(), re.I):
                        continue
                    seen.add(nid)
                    sd = ps.get("statusModule", {}).get("startDateStruct", {}).get("date", "")
                    rows.append(dict(symbol=sym, nct_id=nid, sponsor=sp, start=sd, phase=",".join(ps.get("designModule", {}).get("phases") or []),
                                     status=ps.get("statusModule", {}).get("overallStatus"), condition=", ".join((ps.get("conditionsModule", {}).get("conditions") or [])[:3])[:120],
                                     enrollment=ps.get("designModule", {}).get("enrollmentInfo", {}).get("count")))
                tok = (d or {}).get("nextPageToken")
                if not tok:
                    break
        print("trials", sym, len(rows), flush=True)
    write("ct_trials", "all", rows, ["symbol", "nct_id", "sponsor", "start", "phase", "status", "condition", "enrollment"])
    yr = []
    for y in range(2015, TODAY.year + 1):
        for ph in ("", "PHASE1", "PHASE2", "PHASE3"):
            adv = f"AREA[StartDate]RANGE[{y}-01-01,{y}-12-31]" + (f" AND AREA[Phase]{ph}" if ph else "")
            d = getj("https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode({"query.locn": "India", "filter.advanced": adv, "countTotal": "true", "pageSize": 1, "fields": "NCTId"}))
            yr.append(dict(year=y, phase=ph or "ALL", trials=(d or {}).get("totalCount")))
    write("ct_india_year", "all", yr, ["year", "phase", "trials"])
    print("trials rows", len(rows), "india-year rows", len(yr))


# ------------------------------------------------------------------ SEC EDGAR
SEC_TICKERS = ["INFY", "WIT", "RDY", "HDB", "IBN", "MMYT", "SIFY", "YTRA", "AZRE"]
SEC_CONCEPTS = {"revenue": ["RevenueFromContractsWithCustomers", "Revenue", "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"],
                "operating_cash_flow": ["CashFlowsFromUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivities"],
                "capex": ["PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", "PurchaseOfPropertyPlantAndEquipment", "PaymentsToAcquirePropertyPlantAndEquipment",
                          "PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets",
                          "PurchaseOfPropertyPlantAndEquipmentAndIntangibleAssets", "PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities"],
                "net_income": ["ProfitLoss", "NetIncomeLoss"], "rd_expense": ["ResearchAndDevelopmentExpense"], "employee_cost": ["EmployeeBenefitsExpense"],
                "dividends_paid": ["DividendsPaidClassifiedAsFinancingActivities", "PaymentsOfDividends"],
                "buybacks": ["PaymentsToAcquireOrRedeemEntitysShares", "PaymentsForRepurchaseOfCommonStock"], "employees": ["EntityNumberOfEmployees", "NumberOfEmployees"]}


def edgar():
    UAe = "PRISM-India-research research@prism-india.example"
    tk = json.loads(curl("https://www.sec.gov/files/company_tickers.json", ua=UAe).stdout)
    cik = {v["ticker"]: (str(v["cik_str"]).zfill(10), v["title"]) for v in tk.values()}
    rows = []
    for t in SEC_TICKERS:
        if t not in cik:
            print("sec ticker not listed", t); continue
        c, title = cik[t]
        d = {}
        for i in range(4):
            try:
                d = json.loads(curl(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{c}.json", ua=UAe).stdout or "{}"); break
            except Exception:
                time.sleep(5 * (i + 1))
        time.sleep(0.5)
        facts = d.get("facts", {})
        for key, concepts in SEC_CONCEPTS.items():
            for ns in facts:
                for cpt in concepts:
                    if cpt not in facts[ns]:
                        continue
                    for unit, vals in facts[ns][cpt]["units"].items():
                        for v in vals:
                            if v.get("form") not in ("20-F", "10-K", "20-F/A", "10-K/A") or not v.get("end"):
                                continue
                            if v.get("start") and (dt.date.fromisoformat(v["end"]) - dt.date.fromisoformat(v["start"])).days < 300:
                                continue
                            rows.append(dict(ticker=t, cik=c, company=title, metric=key, concept=f"{ns}:{cpt}", unit=unit, period_end=v["end"], value=float(v["val"]),
                                             form=v["form"], filed=v.get("filed"), accn=v.get("accn")))
        print("sec", t, title, len(rows), flush=True)
    # keep the latest filing's value per (ticker, metric, unit, period_end)
    rank = {f"{ns}:{c}": i for key, cs in SEC_CONCEPTS.items() for i, c in enumerate(cs) for ns in ("ifrs-full", "us-gaap", "dei")}
    best = {}
    for r in rows:
        k = (r["ticker"], r["metric"], r["unit"], r["period_end"])
        o = best.get(k)
        if o is None or rank.get(r["concept"], 99) < rank.get(o["concept"], 99) or (rank.get(r["concept"], 99) == rank.get(o["concept"], 99) and (r["filed"] or "") > (o["filed"] or "")):
            best[k] = r
    write("sec_facts", "all", list(best.values()), ["ticker", "cik", "company", "metric", "concept", "unit", "period_end", "value", "form", "filed", "accn"])
    print("sec rows", len(best))


# ------------------------------------------------------------------ NASA POWER
CITIES = [("Delhi", 28.61, 77.21), ("Mumbai", 19.08, 72.88), ("Kolkata", 22.57, 88.36), ("Chennai", 13.08, 80.27), ("Bengaluru", 12.97, 77.59), ("Hyderabad", 17.39, 78.49),
          ("Ahmedabad", 23.02, 72.57), ("Pune", 18.52, 73.86), ("Lucknow", 26.85, 80.95), ("Jaipur", 26.91, 75.79), ("Nagpur", 21.15, 79.09), ("Patna", 25.59, 85.14)]


def weather():
    rows = []
    end = (TODAY - dt.timedelta(3)).strftime("%Y%m%d")
    for name, la, lo in CITIES:
        d = getj(f"https://power.larc.nasa.gov/api/temporal/daily/point?parameters=T2M_MAX,T2M_MIN,PRECTOTCORR&community=RE&longitude={lo}&latitude={la}&start=20190101&end={end}&format=JSON", pause=1)
        p = (d or {}).get("properties", {}).get("parameter", {})
        for k, v in (p.get("T2M_MAX") or {}).items():
            if v == -999:
                continue
            rows.append(dict(city=name, date=dt.date(int(k[:4]), int(k[4:6]), int(k[6:])), tmax_c=v, tmin_c=p["T2M_MIN"].get(k), precip_mm=p["PRECTOTCORR"].get(k)))
        print("weather", name, len(rows), flush=True)
    write("nasa_power", "all", rows, ["city", "date", "tmax_c", "tmin_c", "precip_mm"])


# ------------------------------------------------------------------ World Bank Pink Sheet
PINK = "https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx"  # 2026 release; the doc id changes each year
KEEP = ["Crude oil, Brent", "Coal, Australian", "Natural gas, Europe", "Liquefied natural gas, Japan", "Urea", "DAP", "Palm oil", "Soybean oil", "Sugar, world",
        "Cotton, A Index", "Rubber, TSR20", "Aluminum", "Copper", "Iron ore, cfr spot", "Gold", "Silver", "Rice, Thai 5%", "Wheat, US HRW", "Tea, avg 3 auctions", "Coffee, Arabica"]


def pinksheet():
    import openpyxl
    p = os.path.join(RAW, "pinksheet.xlsx")
    curl(PINK, p, 120)
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    ws = wb["Monthly Prices"]
    rows = list(ws.iter_rows(values_only=True))
    hi = next(i for i, r in enumerate(rows) if r and any(isinstance(c, str) and c.startswith("Crude oil, average") for c in r))
    head = [str(c).strip() if c else "" for c in rows[hi]]
    units = [str(c).strip() if c else "" for c in rows[hi + 1]]
    out = []
    for r in rows[hi + 2:]:
        if not r or not isinstance(r[0], str) or not re.match(r"\d{4}M\d{2}", r[0]):
            continue
        mo = f"{r[0][:4]}-{r[0][5:7]}"
        if mo < "2010-01":
            continue
        for i, h in enumerate(head):
            if h in KEEP and isinstance(r[i], (int, float)):
                out.append(dict(month=mo, commodity=h, unit=units[i], price=float(r[i])))
    write("wb_pinksheet", "all", out, ["month", "commodity", "unit", "price"])
    print("pinksheet rows", len(out), "last", max(x["month"] for x in out))


JOBS = dict(cga=cga, fda=fda, trials=trials, edgar=edgar, weather=weather, pinksheet=pinksheet)
if __name__ == "__main__":
    for j in sys.argv[1:] or list(JOBS):
        try:
            JOBS[j]()
        except Exception as e:
            import traceback; traceback.print_exc()
            print("JOB FAILED", j, repr(e)[:300], flush=True)
        print("DONE", j, flush=True)
