#!/usr/bin/env python3
"""India's build-out ("expansion") themes: who is involved, what the official roll-out data says, and how stocks react.
Output: site/db/expansion.json, warehouse/expansion_orders, warehouse/cea_capacity_monthly.

Sources (every number traces to one of these):
  - NSE corporate filings (warehouse/nse_announcements, 2019 onward): order-win filings ("Bagging/Receiving of orders/contracts",
    "Awarding of order(s)/contract(s)"). Each filing is classified into themes by keyword (the filer's own name is removed
    first, so "Solar Industries" or "Om Power Transmission" do not match on their names). Order value is read from the filing
    text only when it is stated in rupees (Rs / INR / the rupee sign, with crore, lakh, million or billion).
  - CEA monthly installed-capacity reports (cea.nic.in, 2014-03 onward): capacity by source; solar and wind are split out
    only in the newer report format.
  - PIB releases (Ministry of Communications): 5G base stations, state-wise 5G BTS, 2022 and 2024 spectrum auctions,
    Bharat 6G Vision and 6G R&D grants, optical fibre route-km. Each fact is stored with its release URL and date.
  - TRAI monthly subscription report (already parsed in site/db/sectors.json) for operator subscriber shares.

Tests (all with Newey-West t-stats, Benjamini-Hochberg at q = 10% across this module's tests):
  1. Event study of order wins per theme: abnormal return vs Nifty 50, tradable drift from the close of day +1.
  2. Order size: orders worth >= 5% of market cap vs < 1%.
  3. Point-in-time theme baskets: each stock is held for 120 trading days after each theme order win (no look-ahead);
     daily excess return over the Nifty 50.
  4. Theme order flow (monthly filing count, change vs its 12-month average) vs next-month basket excess return.
  5. Co-movers: liquid stocks whose daily abnormal returns correlate most with each theme basket but have no theme order win.
"""
import datetime as dt, html, importlib.util, json, math, os, re, sys
import numpy as np, pyarrow as pa, pyarrow.parquet as pq
HERE = os.path.dirname(__file__)
spec = importlib.util.spec_from_file_location("tests", os.path.join(HERE, "tests.py"))
t = importlib.util.module_from_spec(spec); spec.loader.exec_module(t)
con, T, ex, nw_mean, add = t.con, t.T, t.ex, t.nw_mean, t.add
ROOT, WH = t.ROOT, t.WH
HOLD = 120

# key, label, regex (on lower-cased text without the filer's name), what the theme is, how listed companies are exposed
THEMES = [
    ("5g", "5G networks", r"\b5g\b|o-ran|small cells?\b|fixed wireless access",
     "5G radio, core and transport equipment, and the operators' roll-out.",
     "Operators spend capex on spectrum and sites; equipment, fibre and tower firms book the orders; tower firms gain tenancies."),
    ("6g", "6G research", r"\b6g\b", "6G R&D, test beds and standards work.",
     "Pre-commercial: grants and R&D contracts; India targets 6G deployment by 2030 (Bharat 6G Vision)."),
    ("fibre", "Optical fibre and BharatNet", r"optical fib|\bofc\b|bharatnet|ftth|fib(?:re|er) to the|fib(?:re|er) optic",
     "Optical fibre cable, BharatNet village fibre, fibre-to-the-home.",
     "Cable makers and network integrators win government (BharatNet) and operator orders."),
    ("datacentre", "Data centres", r"data cent(?:er|re)s?|hyperscale",
     "Data-centre construction, power, cooling and connectivity.",
     "EPC, electrical (cables, switchgear, transformers), cooling and fibre suppliers book orders; power demand rises."),
    ("semis", "Semiconductors", r"semiconductor|\bosat\b|\bwafer|chip (?:design|manufactur|assembl)|\bfab\b",
     "Chip fabs, assembly and test (OSAT), design.", "Builders and equipment/material suppliers of the fabs announced under the India Semiconductor Mission."),
    ("solar", "Solar power", r"\bsolar\b|photovoltaic|\bpv modules?",
     "Solar parks, modules, cells, EPC and rooftop.", "Developers add capacity; module/cell makers and EPC firms book orders; cable and inverter suppliers follow."),
    ("wind", "Wind power", r"\bwind (?:power|energy|turbines?|projects?|farms?|capacity)|\bwtgs?\b",
     "Wind turbines and wind farms.", "Turbine makers and EPC firms book orders as developers add capacity."),
    ("storage", "Energy storage", r"battery energy storage|\bbess\b|pumped storage|energy storage",
     "Grid batteries and pumped storage.", "New tender category: battery integrators, EPC and hydro builders."),
    ("hydrogen", "Green hydrogen", r"green hydrogen|electroly[sz]ers?|green ammonia",
     "Electrolysers, green hydrogen and ammonia.", "Early-stage: electrolyser makers and EPC firms; refiners and fertiliser firms as buyers."),
    ("transmission", "Power transmission", r"transmission lines?|transmission (?:projects?|system|network|package)|substations?|\bhvdc\b|\b\d{2,3}\s?kv\b|power transformers?",
     "High-voltage lines, substations, transformers.", "Grid build-out to evacuate renewable power: EPC (towers, lines), transformer, conductor and cable makers."),
    ("smartmeter", "Smart meters", r"smart meters?|advanced metering|\bamisp\b",
     "Smart prepaid meters under the distribution reform scheme.", "Metering service providers and meter makers win multi-year contracts from discoms."),
    ("nuclear", "Nuclear power", r"nuclear|\bnpcil\b", "Nuclear plant equipment and construction.", "Heavy engineering and EPC firms supply reactors and balance of plant."),
    ("metro", "Metro and regional rail", r"\bmetro\b(?! cash)|\bmrts\b|namo bharat|\brrts\b|regional rapid",
     "Urban metro lines and regional rapid transit.", "Civil EPC (viaducts, tunnels, stations), rolling stock, signalling and electrification firms."),
    ("rail", "Railways", r"railways?\b|vande bharat|\bkavach\b|wagons?\b|rolling stock|locomotives?|dedicated freight|\bdfccil\b",
     "Track, electrification, wagons, trains, signalling.", "Railway PSUs and private suppliers of wagons, coaches, signalling (Kavach) and civil work."),
    ("highways", "Highways and roads", r"highways?\b|expressways?\b|\bnhai\b|\bmorth\b|hybrid annuity|\bham\b|road projects?",
     "National highways, expressways, state roads.", "Road EPC and HAM/BOT developers win NHAI and state contracts."),
    ("airports", "Airports", r"airports?\b", "New and expanded airports.", "Airport operators and EPC firms; airlines and duty-free as users."),
    ("ports", "Ports and shipbuilding", r"\bports?\b|shipyard|shipbuilding|\bvessels?\b|dredg|harbou?r|\bjetty",
     "Port capacity, shipbuilding and dredging.", "Shipyards, port operators, dredging and marine EPC firms."),
    ("defence", "Defence", r"defen[cs]e|indian (?:army|navy|air force)|\bdrdo\b|missiles?\b|radars?\b|ammunition",
     "Defence procurement and indigenisation.", "Defence PSUs and private suppliers (electronics, ammunition, ships, aircraft parts)."),
    ("water", "Water and sewerage", r"jal jeevan|water supply|sewerage|sewage|desalination|irrigation|drinking water",
     "Water supply, sewerage and irrigation schemes.", "Water EPC firms and pipe makers win state and municipal contracts."),
    ("citygas", "City gas", r"city gas|\bcgd\b|\bpng connections?|\bcng stations?",
     "City gas distribution networks.", "City gas utilities add connections; pipe and compressor suppliers book orders."),
    ("ev", "Electric mobility", r"electric vehicles?|\bevs?\b|e-bus(?:es)?|electric bus(?:es)?|charging stations?|e-mobility",
     "Electric buses, vehicles and charging.", "Bus and vehicle makers win state transport orders; charging and battery suppliers follow."),
    ("buildings", "Buildings and urban", r"hospital|residential|commercial building|smart city|housing|township",
     "Hospitals, housing, commercial and civic buildings.", "Building EPC contractors and material suppliers."),
]
ORDER_CATS = ("Bagging/Receiving of orders/contracts", "Awarding of order(s)/contract(s)")
NEWS_CATS = ("Updates", "Press Release", "General Updates", "Press Release (Revised)")
# order language for filings outside the order categories (press releases and updates that announce an order)
ORDER_RX = (r"(letter of (award|intent|acceptance)|\bloa\b|\bloi\b|work orders?|purchase orders?|\b(bags?|bagged|bagging|secures?|secured|wins?|won|"
            r"receives?|received|receipt of|awarded)\b.{0,60}\b(orders?|contracts?|projects?|l1|lowest bidder)|\bl-?1\b bidder|lowest bidder|emerged as l-?1)")
UNIT = {"crore": 1, "crores": 1, "cr": 1, "cr.": 1, "crs": 1, "crs.": 1, "lakh": 0.01, "lakhs": 0.01, "lac": 0.01, "lacs": 0.01,
        "million": 0.1, "mn": 0.1, "billion": 100, "bn": 100}
BARE = re.compile(r"(?<![\w.])([\d,]+(?:\.\d+)?)\s*(crores?|crs?\.?|lakhs?|lacs?)\b", re.I)   # crore/lakh imply rupees
VAL = re.compile(r"(?:rs\.?|inr|₹|rupees)\s*([\d,]+(?:\.\d+)?)\s*(crores?|crs?\.?|lakhs?|lacs?|million|mn|billion|bn)\b", re.I)

PIB = "https://www.pib.gov.in/PressReleasePage.aspx?PRID="
FACTS = dict(
    bts=[dict(date="2025-02-28", lakh=4.69, src=PIB + "2113855", released="2025-03-21"),
         dict(date="2025-06-30", lakh=4.86, src=PIB + "2172447", released="2025-09-28"),
         dict(date="2025-10-31", lakh=5.08, src=PIB + "2206477", released="2025-12-19"),
         dict(date="2025-12-31", lakh=5.18, src=PIB + "2223772", released="2026-02-05"),
         dict(date="2026-02-28", lakh=5.23, src=PIB + "2239109", released="2026-03-12")],
    bts_note="FY2024-25 added 2.95 lakh 5G BTS (PIB 2112741, 19 Mar 2025). Total BTS of all generations: ~31.31 lakh on ~8.40 lakh towers (PIB 2206477). 5G available in 99.9% of districts, 85% population coverage (PIB 2206477).",
    auction2022=dict(src=PIB + "1847279", date="2022-08-02", total_cr=150173, put_mhz=72098, sold_mhz=51236.2,
                     rows=[["Reliance Jio Infocomm", "RELIANCE", 24740, 88078, "700 MHz 10 MHz pan-India, 800, 1800, 3300 MHz, 26 GHz"],
                           ["Bharti Airtel", "BHARTIARTL", 19867.8, 43084, "900, 1800, 2100, 3300 MHz, 26 GHz"],
                           ["Vodafone Idea", "IDEA", 6228.4, 18799, "1800, 2100, 2500, 3300 MHz, 26 GHz"],
                           ["Adani Data Networks", None, 400, 212, "26 GHz only"]],
                     note="Bidder amounts from the release's table (they sum to Rs 1,50,173 crore); the release text prints Airtel as 43,048, which does not reconcile. Annual instalment Rs 13,365 crore at 7.2%."),
    auction2024=dict(src=PIB + "2028885", date="2024-06-26", total_cr=11340.78, sold_mhz=141.4,
                     rows=[["Bharti Airtel", "BHARTIARTL", 97, 6856.76, "900, 1800, 2100 MHz"],
                           ["Vodafone Idea", "IDEA", 30, 3510.40, "900, 1800, 2500 MHz"],
                           ["Reliance Jio Infocomm", "RELIANCE", 14.4, 973.62, "1800 MHz"]],
                     note="No bids in 800, 2300, 3300 MHz or 26 GHz; 141.4 MHz of 533.6 MHz sold."),
    sixg=[dict(fact="Bharat 6G Vision released 23 March 2023: India to be a frontline contributor in design, development and deployment of 6G by 2030.", src=PIB + "2083233"),
          dict(fact="104 6G projects worth Rs 275.88 crore approved under the Telecom Technology Development Fund by 31 July 2025.", src=PIB + "2159196"),
          dict(fact="ITU-R M.2160 frames IMT-2030 (6G); 6G technology is expected to be available by 2030.", src=PIB + "2159196"),
          dict(fact="Bharat 6G Alliance: industry, academia, research institutions and standards bodies; New Delhi Declaration at the Bharat 6G Symposium 2025.", src=PIB + "2227133"),
          dict(fact="Indigenous 4G stack (5G-upgradable) by C-DOT, Tejas Networks and TCS, deployed by BSNL; launched 27 September 2025.", src=PIB + "2206477")],
    fibre=dict(fact="Optical fibre length rose from 19.35 lakh route-km (2019) to 42.36 lakh route-km; 2,14,843 gram panchayats connected.", src=PIB + "2206477"),
)


def bts_states():
    """State-wise 5G BTS on 31.12.2025 from PIB release 2223772 (Rajya Sabha reply, Annexure-I); rows must sum to the
    release's own Grand Total."""
    import subprocess
    f = os.path.join(ROOT, "data", "sources", "pib", "2223772.html")
    if not os.path.exists(f):
        os.makedirs(os.path.dirname(f), exist_ok=True)
        subprocess.run(["curl", "-sSL", "-m", "60", "-A", "Mozilla/5.0", "-o", f, PIB + "2223772&reg=3&lang=1"])
    tx = open(f, errors="ignore").read()
    rows, total = [], None
    for tr in re.findall(r"<tr.*?</tr>", tx, flags=re.S):
        c = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip() for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, flags=re.S)]
        c = [x for x in c if x != ""]
        if len(c) >= 3 and c[0].isdigit() and c[2].isdigit():
            rows.append([c[1], int(c[2])])
        elif c and c[0] == "Grand Total" and len(c) >= 2 and c[1].isdigit():
            total = int(c[1])
    seen, out = set(), []
    for r in rows:
        if r[0] not in seen:
            seen.add(r[0]); out.append(r)
    if not total or sum(r[1] for r in out) != total:
        print("bts state table failed checksum", total, sum(r[1] for r in out)); return None
    return dict(date="2025-12-31", src=PIB + "2223772", total=total, rows=sorted(out, key=lambda r: -r[1]))


def parse_value(txt):
    for m in VAL.finditer(txt):
        try:
            v = float(m.group(1).replace(",", "")) * UNIT[m.group(2).lower().rstrip(".") if m.group(2).lower() != "cr." else "cr"]
        except (KeyError, ValueError):
            continue
        if 0.05 <= v <= 5e5:
            return round(v, 2)
    if re.search(r"usd|us\$|\beur|\$", txt, re.I):     # a bare crore figure next to a foreign-currency amount is ambiguous
        return None
    for m in BARE.finditer(txt):
        try:
            v = float(m.group(1).replace(",", "")) * UNIT[m.group(2).lower().rstrip(".") if m.group(2).lower() != "cr." else "cr"]
        except (KeyError, ValueError):
            continue
        if 0.05 <= v <= 5e5:
            return round(v, 2)
    return None


def orders():
    A = T("nse_announcements")
    rows = con.execute(f"""select a.date, a.symbol, a.company, a.category, a.text from {A} a
                           where (a.category in {ORDER_CATS} or (a.category in {NEWS_CATS} and regexp_matches(lower(a.text), '{ORDER_RX}')))
                             and a.symbol in (select distinct symbol from {T('nse_equity')} where isin like 'INE%')""").fetchall()
    pats = [(k, re.compile(rx)) for k, _, rx, _, _ in THEMES]
    out = []
    for d, s, co, cat, tx in rows:
        raw = html.unescape(tx or "")
        low = raw.lower()
        # remove the filer's own name (and its first word if distinctive) before matching
        for nm in {(co or "").lower(), re.sub(r"\s+(limited|ltd\.?)$", "", (co or "").lower())}:
            if nm:
                low = low.replace(nm, " ")
        th = [k for k, p in pats if p.search(low)]
        out.append(dict(date=d, symbol=s, company=co, category=cat, text=raw[:400], themes=th, value_cr=parse_value(raw)))
    print("order filings", len(out), "classified", sum(1 for o in out if o["themes"]), "with INR value", sum(1 for o in out if o["value_cr"]), flush=True)
    return out


def cea_fetch():
    """Index CEA's installed-capacity archive (one PDF per month) and download months not yet on disk."""
    import subprocess, time
    d = os.path.join(ROOT, "data", "sources", "cea_ic"); os.makedirs(d, exist_ok=True)
    url = "https://cea.nic.in/reports/dashboardView?headingId=107&subHeadingId=1003&subSubHeadingId=10014&title=Installed%20Capacity&lang=en&source=archive"
    r = subprocess.run(["curl", "-sSL", "-m", "90", "-A", "Mozilla/5.0", url], capture_output=True, text=True)
    if r.returncode != 0 or "download-pdf" not in r.stdout:
        print("cea archive page unavailable; using files on disk"); return
    toks = re.findall(r"\|(\d{4}-\d{2})\||download-pdf/en/([0-9a-f-]{36})", re.sub(r"<(?!a )[^>]*>", "|", r.stdout))
    idx, cur = {}, None
    for m, pid in toks:
        if m:
            cur = m
        elif cur and pid and cur not in idx:
            idx[cur] = dict(pdf=pid)
    old = json.load(open(os.path.join(d, "index.json"))) if os.path.exists(os.path.join(d, "index.json")) else {}
    old.update(idx); json.dump(old, open(os.path.join(d, "index.json"), "w"))
    for m, v in sorted(idx.items()):
        f = os.path.join(d, m + ".pdf")
        if os.path.exists(f) and os.path.getsize(f) > 50000:
            continue
        for i in range(3):
            rr = subprocess.run(["curl", "-sSL", "-m", "90", "-A", "Mozilla/5.0", "-o", f, "https://cea.nic.in/api/dashboardReports/download-pdf/en/" + v["pdf"]])
            if rr.returncode == 0 and os.path.exists(f) and os.path.getsize(f) > 50000:
                break
            time.sleep(3 * (i + 1))
        print("cea fetched", m, os.path.getsize(f) if os.path.exists(f) else 0, flush=True)


def cea_capacity():
    import pdfplumber
    d = os.path.join(ROOT, "data", "sources", "cea_ic")
    idx = json.load(open(os.path.join(d, "index.json")))
    out = []
    for m in sorted(idx):
        p = os.path.join(d, m + ".pdf")
        if not os.path.exists(p):
            continue
        try:
            with pdfplumber.open(p) as pdf:
                t0 = pdf.pages[0].extract_text() or ""
        except Exception as e:
            print("cea pdf fail", m, e); continue
        rec = dict(month=m, src="https://cea.nic.in/api/dashboardReports/download-pdf/en/" + idx[m]["pdf"])
        if "Total Installed Capacity" in t0:          # summary format (2024+)
            def g(label):   # labels can carry stray rotated-axis letters before them ("sil Gas"), so match anywhere in a line
                mm = re.search(label + r"\s+([\d,]+(?:\.\d+)?)\s+[\d.]+%", t0)
                return float(mm.group(1).replace(",", "")) if mm else None
            rec.update(coal=g(r"\bCoal"), lignite=g(r"\bLignite"), gas=g(r"\bGas"), diesel=g(r"\bDiesel"), hydro=g(r"(?<!Small )Hydro \(including PSPs\)"),
                       wind=g(r"\bWind"), solar=g(r"\bSolar"), bio=g(r"\bBM Power"), waste=g(r"Waste to Energy"), small_hydro=g(r"Small Hydro"),
                       nuclear=g(r"\bNuclear"), total=g(r"Total Installed Capacity"))
            if rec["waste"] is None and rec["total"] is not None:
                rec["waste"] = 0.0 if "Waste to Energy" not in t0 else None
            parts = [rec[k] for k in ("coal", "lignite", "gas", "diesel", "hydro", "wind", "solar", "bio", "waste", "small_hydro", "nuclear")]
            if any(v is None for v in parts) or rec["total"] is None:
                print("cea parse incomplete", m, rec); continue
            rec["res"] = sum(rec[k] for k in ("wind", "solar", "bio", "waste", "small_hydro"))
            rec["thermal"] = sum(rec[k] for k in ("coal", "lignite", "gas", "diesel"))
            chk = sum(parts)
        else:
            line = next((l for l in t0.splitlines() if re.match(r"^Total\s+[\d.]", l.strip())), None)
            if not line:
                print("cea no total line", m); continue
            v = [float(x) for x in re.findall(r"[\d]+\.\d+|\d+", line.replace(",", ""))]
            if len(v) == 8:      # coal(incl lignite) gas diesel thermal nuclear hydro res total
                rec.update(coal=v[0], lignite=None, gas=v[1], diesel=v[2], thermal=v[3], nuclear=v[4], hydro=v[5], res=v[6], total=v[7])
                chk = v[3] + v[4] + v[5] + v[6]
            elif len(v) == 9:    # coal lignite gas diesel thermal nuclear hydro res total
                rec.update(coal=v[0], lignite=v[1], gas=v[2], diesel=v[3], thermal=v[4], nuclear=v[5], hydro=v[6], res=v[7], total=v[8])
                chk = v[4] + v[5] + v[6] + v[7]
            elif len(v) == 10:   # coal lignite gas diesel thermal nuclear hydro res renewable total
                rec.update(coal=v[0], lignite=v[1], gas=v[2], diesel=v[3], thermal=v[4], nuclear=v[5], hydro=v[6], res=v[7], total=v[9])
                chk = v[4] + v[5] + v[6] + v[7]
            else:
                print("cea unexpected columns", m, len(v), line[:120]); continue
        if abs(chk - rec["total"]) / rec["total"] > 0.005:
            print("cea checksum fail", m, chk, rec["total"]); continue
        out.append(rec)
    # older-format hydro excludes small hydro (in RES); summary-format hydro includes pumped storage: both are CEA's own split
    print("cea months", len(out), out[0]["month"] if out else None, out[-1]["month"] if out else None, flush=True)
    return out


def baskets(O, members):
    """Point-in-time basket per theme: stock in the basket for HOLD trading days after each theme order win (entry at the
    close of day +1). Daily equal-weight excess log return over Nifty 50 (the panel's ar)."""
    con.execute("create or replace temp table ow (theme varchar, symbol varchar, date date)")
    con.executemany("insert into ow values (?, ?, ?)", [(th, o["symbol"], o["date"]) for o in O for th in o["themes"]])
    con.execute(f"""create or replace temp table owk as
        select ow.theme, ow.symbol, min(pe.k) k0 from ow join pe on pe.symbol = ow.symbol and pe.date >= ow.date
        group by ow.theme, ow.symbol, ow.date""")
    con.execute(f"""create or replace temp table hold as
        select distinct o.theme, p.date, p.symbol, p.ar from owk o join p on p.symbol = o.symbol and p.k between o.k0 + 2 and o.k0 + 1 + {HOLD}
        where p.liq20 >= 1e7""")
    res = {}
    daily = con.execute("""select theme, date, avg(ar), count(*) from hold group by 1, 2 having count(*) >= 3 order by 1, 2""").fetchall()
    by = {}
    for th, d, a, n in daily:
        by.setdefault(th, []).append((d, a, n))
    for th, v in by.items():
        x = np.array([a for _, a, _ in v])
        m, tt = nw_mean(x, 10)
        ann = m * 252
        cum = np.cumsum(x)
        # monthly series for correlation
        mon = {}
        for d, a, _ in v:
            mon.setdefault(str(d)[:7], 0.0); mon[str(d)[:7]] += a
        res[th] = dict(days=len(v), first=str(v[0][0]), last=str(v[-1][0]), avg_names=round(float(np.mean([n for _, _, n in v])), 1),
                       ann_excess=round(ann * 100, 2), t=None if tt is None else round(tt, 2),
                       vol=round(float(x.std() * math.sqrt(252)) * 100, 1), sharpe_x=round(float(m / x.std() * math.sqrt(252)), 2) if x.std() > 0 else None,
                       hit_months=round(float(np.mean([vv > 0 for vv in mon.values()])) * 100, 1),
                       curve=[[str(v[i][0]), round(float(cum[i]) * 100, 2)] for i in range(0, len(v), 5)], monthly=mon)
        add("expansion", f"{th}: order-win basket (hold {HOLD} days) excess return", "annualised % vs Nifty 50", ann * 100, tt, len(v), theme=th)
    return res


def comovers(B, members, top=8):
    """Stocks (liquid, no theme order win) whose daily abnormal returns over the last 500 trading days correlate most with
    the theme basket. Statistical association only: shared factor exposure, not a business link."""
    out = {}
    kmax = con.execute("select max(date) from p").fetchone()[0]
    con.execute(f"""create or replace temp table rec as select symbol, date, ar from p
                    where date > (select min(date) from (select distinct date from p order by date desc limit 500))
                      and symbol in (select symbol from pe where date = '{kmax}' and liq20 >= 2e8)""")
    syms = [r[0] for r in con.execute("select distinct symbol from rec").fetchall()]
    dates = [r[0] for r in con.execute("select distinct date from rec order by 1").fetchall()]
    di = {d: i for i, d in enumerate(dates)}; si = {s: j for j, s in enumerate(syms)}
    M = np.full((len(dates), len(syms)), np.nan)
    for s, d, a in con.execute("select symbol, date, ar from rec").fetchall():
        M[di[d], si[s]] = a
    for th in B:
        bd = dict((d, a) for d, a in con.execute("select date, avg(ar) from hold where theme = ? group by 1 having count(*) >= 3", [th]).fetchall())
        b = np.array([bd.get(d, np.nan) for d in dates])
        if np.isfinite(b).sum() < 200:
            continue
        cs = []
        for s, j in si.items():
            if s in members.get(th, set()):
                continue
            x = M[:, j]; ok = np.isfinite(x) & np.isfinite(b)
            if ok.sum() < 200:
                continue
            cs.append((float(np.corrcoef(x[ok], b[ok])[0, 1]), s, int(ok.sum())))
        cs.sort(reverse=True)
        out[th] = [[s, round(c, 3), n] for c, s, n in cs[:top]]
    return out


def flow_test(O, B):
    """Monthly theme order count vs its trailing 12-month average -> next month's basket excess return (Spearman, months)."""
    out = {}
    for th in B:
        cnt = {}
        for o in O:
            if th in o["themes"]:
                cnt[str(o["date"])[:7]] = cnt.get(str(o["date"])[:7], 0) + 1
        mons = sorted(B[th]["monthly"])
        if len(mons) < 36:
            continue
        allm = sorted(set(mons) | set(cnt))
        xs, ys = [], []
        for i, m in enumerate(allm):
            if i < 12:
                continue
            base = np.mean([cnt.get(allm[j], 0) for j in range(i - 12, i)])
            nxt = (dt.date(int(m[:4]), int(m[5:]), 1) + dt.timedelta(days=32)).strftime("%Y-%m")
            if nxt in B[th]["monthly"] and base > 0:
                xs.append(cnt.get(m, 0) / base - 1); ys.append(B[th]["monthly"][nxt])
        if len(xs) < 30:
            continue
        r = t.spearman(xs, ys)
        if r is None:
            continue
        tt = t.tcorr(r, len(xs))
        out[th] = dict(rho=round(r, 3), t=round(tt, 2), months=len(xs))
        add("expansion", f"{th}: order-flow surprise -> next-month basket return", "Spearman rho", r, tt, len(xs), theme=th)
    return out


def main():
    # order winners are mostly small companies: this module's event studies use Rs 1 crore average daily value (not Rs 5 crore)
    t.ELIG = "pe.liq20 >= 1e7 and pe.close >= 20"
    t.panel()
    O = orders()
    # market cap at the filing date (latest on or before)
    con.execute("create or replace temp table od (i int, symbol varchar, date date, v double)")
    con.executemany("insert into od values (?, ?, ?, ?)", [(i, o["symbol"], o["date"], o["value_cr"]) for i, o in enumerate(O)])
    mc = dict(con.execute(f"""select od.i, m.mcap_cr from od asof left join (select symbol, date, mcap_cr from {T('nse_mcap')} where mcap_cr > 0) m
                              on m.symbol = od.symbol and m.date <= od.date""").fetchall())
    for i, o in enumerate(O):
        o["mcap_cr"] = mc.get(i)
        o["pct_mcap"] = round(o["value_cr"] / o["mcap_cr"] * 100, 3) if o["value_cr"] and o["mcap_cr"] else None
    # warehouse table
    os.makedirs(os.path.join(WH, "expansion_orders"), exist_ok=True)
    pq.write_table(pa.table(dict(date=[o["date"] for o in O], symbol=[o["symbol"] for o in O], company=[o["company"] for o in O],
                                 category=[o["category"] for o in O], themes=[",".join(o["themes"]) for o in O], value_cr=[o["value_cr"] for o in O],
                                 mcap_cr=[o["mcap_cr"] for o in O], pct_mcap=[o["pct_mcap"] for o in O], text=[o["text"] for o in O])),
                   os.path.join(WH, "expansion_orders", "all.parquet"), compression="zstd")
    ind = dict(con.execute(f"select symbol, any_value(industry) from {T('nse_industry')} group by 1").fetchall()) if ex("nse_industry") else {}
    last_px = dict(con.execute("select symbol, max(date) from pe group by 1").fetchall())

    # ---------- per-theme company maps
    themes, members = [], {}
    for k, label, rx, what, how in THEMES:
        v = [o for o in O if k in o["themes"]]
        if not v:
            continue
        co = {}
        for o in v:
            c = co.setdefault(o["symbol"], dict(symbol=o["symbol"], company=o["company"], n=0, value_cr=0.0, n_val=0, first=str(o["date"]), last=str(o["date"])))
            c["n"] += 1; c["last"] = max(c["last"], str(o["date"])); c["first"] = min(c["first"], str(o["date"]))
            if o["value_cr"]:
                c["value_cr"] += o["value_cr"]; c["n_val"] += 1
        members[k] = set(co)
        tops = sorted(co.values(), key=lambda c: (-c["n"], -c["value_cr"]))
        for c in tops:
            c["value_cr"] = round(c["value_cr"], 1); c["industry"] = ind.get(c["symbol"])
        yr = {}
        for o in v:
            y = o["date"].year
            r_ = yr.setdefault(y, [0, 0.0, set()]); r_[0] += 1; r_[1] += o["value_cr"] or 0; r_[2].add(o["symbol"])
        latest = sorted(v, key=lambda o: o["date"], reverse=True)[:12]
        themes.append(dict(key=k, label=label, what=what, how=how, filings=len(v), companies=len(co),
                           value_cr=round(sum(o["value_cr"] or 0 for o in v), 0), with_value=sum(1 for o in v if o["value_cr"]),
                           by_year=[[y, n, round(val, 0), len(s)] for y, (n, val, s) in sorted(yr.items())],
                           top=tops[:15],
                           latest=[dict(date=str(o["date"]), symbol=o["symbol"], value_cr=o["value_cr"], pct_mcap=o["pct_mcap"], text=o["text"][:220]) for o in latest]))
    themes.sort(key=lambda x: -x["filings"])
    print("themes", [(x["key"], x["filings"], x["companies"]) for x in themes], flush=True)

    # ---------- event studies
    con.execute("create or replace temp table oth (theme varchar, symbol varchar, date date, pct double)")
    con.executemany("insert into oth values (?, ?, ?, ?)", [(th, o["symbol"], o["date"], o["pct_mcap"]) for o in O for th in (o["themes"] or ["(none)"])])
    ES = []
    r = t.event_study("All order wins", "announcement", "select symbol, date from oth"); r and ES.append(dict(theme="all", label="All order-win filings", **r))
    for lab, cond in (("Order >= 5% of market cap", "pct >= 5"), ("Order 1-5% of market cap", "pct >= 1 and pct < 5"), ("Order < 1% of market cap", "pct < 1"),
                      ("Order value not stated", "pct is null")):
        r = t.event_study(lab, "announcement", f"select symbol, date from oth where {cond}")
        r and ES.append(dict(theme="size", label=lab, **r))
    for x in themes:
        r = t.event_study(f"Order win: {x['label']}", "announcement", f"select symbol, date from oth where theme = '{x['key']}'")
        r and ES.append(dict(theme=x["key"], label=x["label"], **{k: v for k, v in r.items() if k != "path"}, path=r["path"]))

    B = baskets(O, members)
    FT = flow_test(O, B)
    CM = comovers(B, members)
    # theme basket correlation matrix (monthly excess returns, common months)
    keys = [k for k in [x["key"] for x in themes] if k in B and B[k]["days"] > 250]
    corr = None
    if len(keys) >= 3:      # pairwise over overlapping months (baskets start at different dates); None when < 24 months overlap
        M_ = [[None] * len(keys) for _ in keys]; N_ = [[0] * len(keys) for _ in keys]
        for i, a_ in enumerate(keys):
            for j, b_ in enumerate(keys):
                ms = sorted(set(B[a_]["monthly"]) & set(B[b_]["monthly"]))
                N_[i][j] = len(ms)
                if len(ms) >= 24:
                    M_[i][j] = round(float(np.corrcoef([B[a_]["monthly"][m] for m in ms], [B[b_]["monthly"][m] for m in ms])[0, 1]), 2)
        corr = dict(keys=keys, m=M_, n=N_)
    m_, cut = t.bh()
    print("expansion tests", m_, "survive BH", cut, flush=True)

    # ---------- telecom: stock moves around the auction and launch dates (descriptive, single dates)
    tel = ["RELIANCE", "BHARTIARTL", "IDEA", "INDUSTOWER", "TEJASNET", "HFCL", "STLTECH", "ITI", "TATACOMM", "RAILTEL"]
    dates = [("2022-07-26", "5G auction opens"), ("2022-08-01", "5G auction closes (Rs 1,50,173 cr)"), ("2022-10-01", "5G launch"),
             ("2024-06-25", "2024 auction opens"), ("2024-06-27", "Jio tariff hike announced (filing date not in this source; market date)")]
    dates = dates[:4]
    ev = []
    for s in tel:
        row = dict(symbol=s, moves=[])
        for d, lab in dates:
            q = con.execute(f"""select sum(ar) from p where symbol = ? and date between (select max(date) from p where date < '{d}' and symbol = ?) and
                                (select min(date) from (select date from p where date >= '{d}' and symbol = ? order by date limit 6))""", [s, s, s]).fetchone()[0]
            row["moves"].append(None if q is None else round(q * 100, 2))
        ev.append(row)

    # ---------- CEA capacity
    if not os.environ.get("SKIP_FETCH"):
        cea_fetch()
    C = cea_capacity()
    if C:
        os.makedirs(os.path.join(WH, "cea_capacity_monthly"), exist_ok=True)
        cols = ["month", "coal", "lignite", "gas", "diesel", "thermal", "nuclear", "hydro", "res", "wind", "solar", "bio", "small_hydro", "total", "src"]
        pq.write_table(pa.table({c: [r.get(c) for r in C] for c in cols}), os.path.join(WH, "cea_capacity_monthly", "all.parquet"), compression="zstd")
    tel_share = None
    try:
        sp = json.load(open(os.path.join(ROOT, "site", "db", "sectors.json")))["telecom"]["panel"][-1]
        tel_share = dict(month=sp["month"], source=sp["source"], subs={k: v for k, v in sp["subscribers"].items() if v})
    except Exception as e:
        print("trai share missing", e)

    FACTS["bts_states"] = bts_states()
    tests = [r for r in t.RESULTS]
    out = dict(generated=str(dt.date.today()), hold=HOLD, sources=dict(
                   filings="NSE corporate announcements archive (order-win categories), 2019 onward",
                   cea="https://cea.nic.in/reports/dashboardView?headingId=107&subHeadingId=1003&subSubHeadingId=10014&title=Installed%20Capacity&lang=en",
                   pib="Press Information Bureau, Ministry of Communications releases (linked per fact)"),
               n_orders=len(O), n_classified=sum(1 for o in O if o["themes"]), n_value=sum(1 for o in O if o["value_cr"]),
               themes=themes, events=ES, baskets={k: {kk: vv for kk, vv in v.items() if kk != "monthly"} for k, v in B.items()},
               flow=FT, comovers=CM, corr=corr, telecom=dict(facts=FACTS, moves=dict(dates=dates, rows=ev), share=tel_share),
               capacity=C, tests=tests, bh=dict(m=m_, survive=cut))
    json.dump(out, open(os.path.join(ROOT, "site", "db", "expansion.json"), "w"), default=str, separators=(",", ":"))
    print("expansion.json", os.path.getsize(os.path.join(ROOT, "site", "db", "expansion.json")) // 1024, "KB")


if __name__ == "__main__":
    main()
