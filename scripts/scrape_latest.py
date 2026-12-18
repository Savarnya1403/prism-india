#!/usr/bin/env python3
"""Scrape the LATEST published figures from each source that allows plain HTTP access.

For every snapshot we record: the document we parsed (doc_url), the publisher page
where that document is linked (source_url), the period the figures refer to, when we
fetched it, and how (method). Raw documents are saved under data/sources/ for audit.

No bot-protection is bypassed: sources that refuse plain HTTP (NPCI, rbidocs, MCA,
Vahan, Google Trends) are not scraped; where an official figure for them is reported
by the press, it is kept as a clearly labelled 'press report' with the article linked.
Run with the project venv:  .venv/bin/python scripts/scrape_latest.py
"""
import csv, io, json, os, re, subprocess, sys, datetime as dt, traceback, urllib.parse
import pdfplumber

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "data", "sources")
os.makedirs(SRC, exist_ok=True)
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
NOW = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch(url, name, binary=True, timeout=120):
    path = os.path.join(SRC, name)
    subprocess.run(["curl", "-sSL", "--fail", "-m", str(timeout), "-A", UA, "-o", path, url], check=True)
    return path if binary else open(path, errors="ignore").read()


def links(html, base):
    out = []
    for href, text in re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.S):
        out.append((urllib.parse.urljoin(base, href.replace("&amp;", "&")), re.sub(r"<[^>]+>|\s+", " ", text).strip()))
    return out


def pdf_text(path, pages=None):
    with pdfplumber.open(path) as p:
        idx = pages if pages is not None else range(len(p.pages))
        return "\n".join((p.pages[i].extract_text() or "") for i in idx if i < len(p.pages))


def num(s):
    return float(s.replace(",", ""))


def snap(asset, title, period, headline, source_url, doc_url, method, table=None, note=None, kind="scraped"):
    return dict(asset=asset, title=title, period=period, headline=headline, table=table, note=note,
                source_url=source_url, doc_url=doc_url, method=method, kind=kind, retrieved_at=NOW)


def H(label, value, unit, fmt=None, delta=None):
    return dict(label=label, value=value, unit=unit, fmt=fmt, delta=delta)


# ---------------------------------------------------------------- WPI + ICI (Office of the Economic Adviser)
def oea():
    base = "https://eaindustry.nic.in/"
    html = fetch(base, "oea_home.html", binary=False)
    L = links(html, base)
    out = []
    wpi_url = next(u for u, t in L if t.startswith("Latest WPI"))
    t = pdf_text(fetch(wpi_url, "wpi_latest.pdf"), [0])
    month = re.search(r"for the month of ([A-Z][a-z]+ \d{4})", t.replace("\n", " "), re.I) or re.search(r"Key highlights of WPI.*?for ([A-Z][a-z]+ \d{4})", t, re.S)
    m = re.search(r"inflation (?:moderated|increased|rose|eased|declined|stood)?\s*(?:from ([\d.]+) per cent in ([A-Z][a-z]+ \d{4}) to )?([\d.\-]+) per cent", t.replace("\n", " "))
    idx = re.search(r"index for All Commodities for ([A-Z][a-z]+ \d{4}) stands at ([\d.]+)", t.replace("\n", " "))
    grp = re.search(r"Primary Articles, Fuel and Power, and\s+Manufactured Products are ([\d.\-]+) per cent, ([\d.\-]+) per cent, and ([\d.\-]+) per cent", t.replace("\n", " "))
    food = re.search(r"Food Index.*?YoY inflation of ([\d.\-]+) per cent", t.replace("\n", " "))
    period = idx.group(1)
    out.append(snap("Wholesale Price Index", "WPI inflation (base 2022-23)", period, [
        H("WPI inflation, y/y", float(m.group(3)), "%", delta=(f"{m.group(1)}% in {m.group(2)}" if m.group(1) else None)),
        H("WPI index, all commodities", float(idx.group(2)), "index"),
        H("Fuel & power inflation", float(grp.group(2)), "%"),
        H("Food index inflation", float(food.group(1)), "%"),
    ], base, wpi_url, "PDF press release parsed (page 1)",
        table=dict(cols=["Major group", "YoY inflation, %"], rows=[["Primary articles", float(grp.group(1))], ["Fuel and power", float(grp.group(2))], ["Manufactured products", float(grp.group(3))], ["WPI food index", float(food.group(1))]])))

    ici_url = next(u for u, t in L if t.startswith("Latest Core Industries"))
    t = pdf_text(fetch(ici_url, "ici_latest.pdf"), [0]).replace("\n", " ")
    g = re.search(r"grew by ([\d.\-]+) per cent in ([A-Z][a-z]+ \d{4})", t)
    prev = re.search(r"growth rate of ([\d.\-]+) per cent recorded in ([A-Z][a-z]+ \d{4})", t)
    cum = re.search(r"Cumulative growth rate of ICI during ([A-Za-z\-]+ \d{4}) was ([\d.\-]+) per cent", t)
    names = re.search(r"\(ii\)\s*(.*?) observed \(Y-o-Y\)\s*growth rate of (.*?), respectively", t)
    rows = []
    if names:
        inds = [x.strip() for x in re.split(r",\s*(?:and\s+)?|\s+and\s+", names.group(1)) if x.strip()]
        vals = re.findall(r"([\d.\-]+) per cent", names.group(2))
        rows = [[i, float(v)] for i, v in zip(inds, vals)]
    out.append(snap("Index of Eight Core Industries", "Core industries growth (base 2022-23)", g.group(2), [
        H("Core index growth, y/y", float(g.group(1)), "%", delta=f"{prev.group(1)}% in {prev.group(2)}"),
        H(f"Cumulative, {cum.group(1)}", float(cum.group(2)), "%"),
    ], base, ici_url, "PDF press release parsed (page 1)",
        table=dict(cols=["Industry (growing)", "YoY growth, %"], rows=rows) if rows else None))
    return out


# ---------------------------------------------------------------- TRAI
def trai():
    base = "https://www.trai.gov.in/release-publication/reports/telecom-subscriptions-reports"
    html = fetch(base, "trai_list.html", binary=False)
    pdfs = [u for u, _ in links(html, base) if u.lower().endswith(".pdf")]
    url = pdfs[0]
    t = pdf_text(fetch(url, "trai_latest.pdf"), [0, 1])
    period = re.search(r"at the end of ([A-Z][a-z]+ \d{4})", t).group(1)
    bb = re.search(r"Broadband Subscribers with M2M\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)", t)
    tel = re.search(r"Total Telephone Subscribers \(Million\)\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)", t)
    dens = re.search(r"Overall Tele-density@ with M2M\s*([\d.]+)%\s+([\d.]+)%\s+([\d.]+)%", t)
    vlr = re.search(r"active wireless \(mobile\) subscribers.*?was\s*([\d.]+)\s*million", t, re.S)
    rural = re.search(r"Rural Telephone Subscribers \(Million\)\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)", t)
    top = re.findall(r"\d\.\s+([A-Z][A-Za-z .&]+?(?:Ltd\.?|Limited))\s+([\d.]+)", t.split("Top five Broadband")[1].split("Market Share")[0])
    return [snap("Telecom Subscription Data", "Telecom & broadband subscribers", period, [
        H("Broadband subscribers", float(bb.group(3)), "million"),
        H("Total telephone subscribers", float(tel.group(3)), "million"),
        H("Active mobile subscribers (peak VLR)", float(vlr.group(1)), "million"),
        H("Overall tele-density", float(dens.group(3)), "%"),
    ], base, url, "PDF press release parsed (pages 1-2)",
        table=dict(cols=["Top broadband providers", "Subscribers, million"], rows=[[n.strip(), float(v)] for n, v in top]),
        note=f"Rural telephone subscribers: {rural.group(3)} million.")]


# ---------------------------------------------------------------- PPAC
def ppac():
    base = "https://ppac.gov.in/"
    html = fetch(base, "ppac_home.html", binary=False)
    L = links(html, base)
    out = []
    flash = next(u for u, _ in L if "FLASH_REPORT" in u.upper())
    t = pdf_text(fetch(flash, "ppac_flash.pdf"), [0])
    hdr = re.search(r"FLASH REPORT ON OIL & GAS - ([A-Za-z]{3}-\d{2})", t).group(1)
    rows = []
    for prod in ["Petrol", "Diesel", "ATF", "LPG"]:
        m = re.search(prod + r"\*{0,2}\s+([\d,.]+)\s+([\d,.]+)\s+([\d,.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+([\d,.]+)\s+([\d,.]+)\s+(-?[\d.]+)", t)
        if m:
            rows.append([prod, num(m.group(1)), float(m.group(4)), num(m.group(6)), float(m.group(8))])
    mon = dt.datetime.strptime(hdr, "%b-%y").strftime("%B %Y")
    out.append(snap("PPAC Petroleum Statistics", "Petroleum product consumption", mon, [
        H(f"{r[0]} consumption", r[1], "'000 tonnes", delta=f"{r[2]:+.2f}% y/y") for r in rows[:3]],
        base, flash, "PDF flash report parsed",
        table=dict(cols=["Product", "Month, TMT", "y/y %", "FYTD, TMT", "FYTD y/y %"], rows=rows),
        note="TMT = thousand metric tonnes. Provisional. LPG excludes propane and butane streams."))
    price = next(u for u, _ in L if "DailyPriceMSHSD_Metro" in u)
    t = pdf_text(fetch(price, "ppac_price.pdf"), [0])
    line = next(l for l in t.splitlines() if re.match(r"\d{1,2}-[A-Z][a-z]{2}-\d{2}\s", l))
    # PDF splits digits with spaces ("1 02.12"); rebuild numbers of the form ddd.dd / dd.dd
    date = line.split(" ")[0]
    # the row repeats its date before the diesel block; drop dates first so digits don't merge across them
    body = re.sub(r"\d{1,2}-[A-Z][a-z]{2}-\d{2}", " | ", line)
    toks = " | ".join(re.sub(r"(?<=\d) (?=\d)", "", part) for part in body.split("|"))
    nums = [float(x) for x in re.findall(r"\d+\.\d{2}", toks)]
    cities = ["Delhi", "Mumbai", "Chennai", "Kolkata"]
    if len(nums) >= 8:
        out.append(snap("PPAC Petroleum Statistics", "Retail fuel prices, metros", dt.datetime.strptime(date, "%d-%b-%y").strftime("%d %b %Y"), [
            H("Petrol, Delhi", nums[0], "₹/litre"), H("Diesel, Delhi", nums[4], "₹/litre"),
            H("Petrol, Mumbai", nums[1], "₹/litre"), H("Diesel, Mumbai", nums[5], "₹/litre")],
            base, price, "PDF price table parsed (latest row)",
            table=dict(cols=["City", "Petrol, ₹/L", "Diesel, ₹/L"], rows=[[c, nums[i], nums[i + 4]] for i, c in enumerate(cities)])))
    return out


# ---------------------------------------------------------------- CEA (public dashboard JSON)
def cea():
    import json as J
    perf = J.loads(fetch("https://cea.nic.in/api/power-sector-performance", "cea_perf.json", binary=False))
    perf = [p for p in perf if p.get("allIndiaPlf", 0) > 30 and p.get("energySupplied", 0) > 100]  # drop malformed rows
    perf.sort(key=lambda p: (p["year"], p["month"]))
    p = perf[-1]
    cap = J.loads(fetch("https://cea.nic.in/api/dashboard/installed-capacity", "cea_cap.json", binary=False))
    total = sum(cap["data"])
    top = sorted(zip(cap["categories"], cap["data"]), key=lambda x: -x[1])[:10]
    period = f"{p['monthName']} {p['year']}"
    return [snap("Central Electricity Authority Reports", "Power sector performance", period, [
        H("Peak demand met", p["peakDemandMet"], "GW"),
        H("Energy supplied", p["energySupplied"], "BU"),
        H("All-India thermal PLF", p["allIndiaPlf"], "%"),
        H("Renewable capacity added", p["renewableCapacityAddition"], "MW"),
        H("Installed capacity (sum of states)", round(total / 1000, 1), "GW"),
    ], "https://cea.nic.in/", "https://cea.nic.in/api/power-sector-performance", "CEA dashboard JSON",
        table=dict(cols=["State", "Installed capacity, GW"], rows=[[s, round(v / 1000, 1)] for s, v in top]),
        note=f"Installed capacity is the sum of state-wise figures on CEA's dashboard for {cap.get('month')}; central/unallocated capacity may sit outside state totals. Units as labelled on the CEA dashboard.")]


# ---------------------------------------------------------------- NFHS-6
NFHS_ROWS = [
    (18, "Total fertility rate", "children per woman"),
    (35, "Institutional births", "%"),
    (44, "Children 12-23 months fully vaccinated", "%"),
    (69, "Children under 5 stunted", "%"),
    (70, "Children under 5 wasted", "%"),
    (72, "Children under 5 underweight", "%"),
    (76, "Women overweight or obese", "%"),
    (14, "Women who have ever used the internet", "%"),
    (15, "Men who have ever used the internet", "%"),
    (7, "Households with health insurance cover", "%"),
]


def nfhs():
    url = "https://www.nfhsiips.in/nfhsuser/assets/National%20Family%20Health%20Survey%20(NFHS-6)%202023-2024%20Fact%20Sheets.pdf"
    path = os.path.join(SRC, "nfhs6.pdf")
    if not os.path.exists(path) or os.path.getsize(path) < 1_000_000:
        fetch(url, "nfhs6.pdf", timeout=600)
    t = pdf_text(path, range(25, 29))
    rows = []
    for n, label, unit in NFHS_ROWS:
        m = re.search(rf"(?m)^\s*{n}\.\s?.*?\s([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*$", t)
        if not m:  # label wrapped onto next line: numbers appear on the following line
            m = re.search(rf"(?ms)^\s*{n}\.\s?[^\n]*\n?[^\n]*?([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*$", t)
        if m:
            rows.append([label, float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)), unit])
    d = {r[0]: r for r in rows}
    return [snap("National Family Health Survey (NFHS)", "NFHS-6 India key indicators", "2023-24 (released May 2026)", [
        H("Children under 5 stunted", d["Children under 5 stunted"][3], "%", delta=f"{d['Children under 5 stunted'][4]}% in NFHS-5"),
        H("Institutional births", d["Institutional births"][3], "%", delta=f"{d['Institutional births'][4]}% in NFHS-5"),
        H("Total fertility rate", d["Total fertility rate"][3], "children per woman", delta=f"{d['Total fertility rate'][4]} in NFHS-5"),
        H("Women who have used the internet", d["Women who have ever used the internet"][3], "%", delta=f"{d['Women who have ever used the internet'][4]}% in NFHS-5"),
    ], "https://www.nfhsiips.in/nfhsuser/index.php", url, "PDF fact sheet parsed (India key indicators, pp. 26-28)",
        table=dict(cols=["Indicator", "Urban", "Rural", "NFHS-6 total", "NFHS-5 total", "Unit"], rows=rows))]


# ---------------------------------------------------------------- GitHub Innovation Graph
def github():
    base = "https://raw.githubusercontent.com/github/innovationgraph/main/data/"
    rows = list(csv.DictReader(io.StringIO(fetch(base + "developers.csv", "gh_developers.csv", binary=False))))
    def series(c):
        return sorted([(int(r["year"]), int(r["quarter"]), int(r["developers"])) for r in rows if r["iso2_code"] == c])
    ind, us = series("IN"), series("US")
    last = ind[-1]
    yago = next((x for x in ind if x[0] == last[0] - 1 and x[1] == last[1]), None)
    us_last = next((x for x in us if x[:2] == last[:2]), None)
    langs = list(csv.DictReader(io.StringIO(fetch(base + "languages.csv", "gh_languages.csv", binary=False))))
    li = sorted([r for r in langs if r["iso2_code"] == "IN" and int(r["year"]) == last[0] and int(r["quarter"]) == last[1]],
                key=lambda r: -int(r["num_pushers"]))[:8]
    return [snap("GitHub Innovation Graph – India", "Developers on GitHub, India", f"Q{last[1]} {last[0]}", [
        H("Developers in India", round(last[2] / 1e6, 2), "million", delta=(f"{(last[2] / yago[2] - 1) * 100:+.1f}% y/y" if yago else None)),
        H("Developers in the US, same quarter", round(us_last[2] / 1e6, 2) if us_last else None, "million"),
    ], "https://innovationgraph.github.com/economies/in", base + "developers.csv", "CSV parsed (cumulative developer accounts by economy)",
        table=dict(cols=["Language", "Developers pushing code"], rows=[[r["language"], int(r["num_pushers"])] for r in li]),
        note="Series history (India): " + "; ".join(f"Q{q} {y}: {v / 1e6:.1f}M" for y, q, v in ind[-8:]))], {"github_india": [{"t": f"{y} Q{q}", "v": v} for y, q, v in ind], "github_us": [{"t": f"{y} Q{q}", "v": v} for y, q, v in us]}


# ---------------------------------------------------------------- AMFI
def amfi():
    t = fetch("https://www.amfiindia.com/spages/NAVAll.txt", "amfi_nav.txt", binary=False)
    lines = [l for l in t.splitlines() if l.count(";") >= 5 and re.match(r"\d+;", l)]
    dates = {}
    for l in lines:
        d = l.split(";")[-1].strip()
        dates[d] = dates.get(d, 0) + 1
    latest = max(dates, key=lambda d: dates[d])  # modal NAV date; a few plans carry stray dates
    amcs = [l.strip() for l in t.splitlines() if l.strip().endswith("Mutual Fund") and ";" not in l]
    return [snap("AMFI Mutual Fund NAVs & AUM", "Mutual fund NAV file", latest, [
        H("Scheme plans with a NAV", len(lines), "plans"),
        H("Plans priced on that date", dates[latest], "plans"),
        H("Fund houses (AMCs) in file", len(set(amcs)), "AMCs"),
    ], "https://www.amfiindia.com/net-asset-value", "https://www.amfiindia.com/spages/NAVAll.txt", "Text file parsed")]


# ---------------------------------------------------------------- RBI notifications
def rbi_notifs():
    base = "https://www.rbi.org.in/Scripts/NotificationUser.aspx"
    html = fetch(base, "rbi_notif.html", binary=False)
    rows, cur = [], None
    for m in re.finditer(r'tableheader[^>]*>\s*<b>\s*([A-Z][a-z]{2} \d{1,2}, \d{4})|<a[^>]+class=["\']link2["\'][^>]+href=["\']?([^"\'\s>]+)["\']?[^>]*>(.*?)</a>', html, re.S):
        if m.group(1):
            cur = m.group(1)
        elif cur:
            rows.append([cur, re.sub(r"<[^>]+>|\s+", " ", m.group(3)).strip(), urllib.parse.urljoin(base, m.group(2))])
    rows = rows[:10]
    return [snap("RBI Notifications & Circulars", "Latest RBI notifications", rows[0][0] if rows else "", [
        H("Notifications listed (latest page)", len(rows), "items")],
        base, base, "HTML list parsed", table=dict(cols=["Date", "Notification"], rows=[[r[0], r[1]] for r in rows]))] if rows else []


# ---------------------------------------------------------------- Press-reported official figures (publisher blocks scripts)
def press():
    return [snap("UPI Product Statistics", "UPI volume and value", "November 2026", [
        H("UPI transactions", 24.72, "billion", delta="+21% y/y; -2.9% m/m"),
        H("UPI value", 31.13, "₹ lakh crore", delta="+18% y/y"),
        H("Average transactions per day", 824, "million"),
    ], "https://www.npci.org.in/what-we-do/upi/product-statistics",
        "https://inc42.com/buzz/upi-transactions-fall-2-9-mom-to-24-72-bn-in-november/",
        "NPCI figures as reported by the press (NPCI blocks automated access)", kind="press",
        note="Cross-checked across Inc42, Free Press Journal, Punekar News and Business Today (1 Dec 2026), all citing NPCI.",
        table=dict(cols=["Report", "Outlet"], rows=[
            ["UPI transactions fall 2.9% MoM to 24.72 bn in November", "Inc42"],
            ["UPI transactions surge 21% to 24.72 billion in November", "Free Press Journal"],
            ["UPI hits record 824 million daily transactions", "Free Press Journal"],
            ["UPI in November: about 9,500 payments every second", "Business Today"]]))]


# ---------------------------------------------------------------- run
def main():
    snaps, series, errors = [], {}, []
    for fn in (oea, trai, ppac, cea, nfhs, github, amfi, rbi_notifs, press):
        try:
            r = fn()
            if isinstance(r, tuple):
                r, s = r
                series.update(s)
            snaps += r
            print("ok ", fn.__name__, [x["title"] for x in r])
        except Exception as e:
            errors.append(dict(scraper=fn.__name__, error=f"{type(e).__name__}: {e}"))
            print("ERR", fn.__name__, e, file=sys.stderr)
            traceback.print_exc()
    json.dump(dict(generated_at=NOW, snapshots=snaps, series=series, errors=errors),
              open(os.path.join(ROOT, "data", "latest.json"), "w"), indent=1, ensure_ascii=False)
    print("errors:", errors)


if __name__ == "__main__":
    main()
