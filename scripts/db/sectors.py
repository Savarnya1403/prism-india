#!/usr/bin/env python3
"""Sector databases parsed from publisher documents (no bot protection bypassed).

- FADA monthly vehicle-retail releases: category table and OEM market-share annexures (2W, 3W, PV, CV, tractors...)
- TRAI monthly subscription releases (last 13): operator-wise wireless (mobile) subscribers and net additions,
  plus the latest LSA x operator table (Annexure-II)
- RBI homepage: current policy rates, reserve ratios, FBIL reference rates, G-sec yields, T-bill yields
- PPAC: daily retail petrol and diesel prices in the four metros (full history table in the PDF)
Output: data/db/sectors.json
"""
import datetime as dt, html, json, os, re, subprocess, time, urllib.parse
import pdfplumber

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW = os.path.join(ROOT, "data", "sources"); os.makedirs(os.path.join(RAW, "fada"), exist_ok=True); os.makedirs(os.path.join(RAW, "trai"), exist_ok=True)
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
NOW = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def fetch(url, path, text=False):
    if not (os.path.exists(path) and os.path.getsize(path) > 1000):
        subprocess.run(["curl", "-sS", "-L", "--fail", "-m", "180", "-A", UA, "-o", path, url], check=True)
        time.sleep(0.5)
    return open(path, errors="ignore").read() if text else path


def num(s):
    s = str(s or "").replace(" ", "").replace(",", "").replace("%", "").replace("(", "-").replace(")", "")
    try:
        return float(s)
    except ValueError:
        return None


# ------------------------------------------------------------------ FADA
def fada():
    base = "https://fada.in/press-release-list.php"
    page = fetch(base, os.path.join(RAW, "fada", "list.html"), text=True)
    pdfs = re.findall(r'href=["\']([^"\']+\.pdf)["\']', page)
    months, oem = [], []
    for href in pdfs:
        name = urllib.parse.unquote(href.rsplit("/", 1)[-1])
        if not re.search(r"Vehicle Retail Data|Press_Release_[A-Z][a-z]{2}_\d{2}", name) or "Festive" in name:
            continue
        url = urllib.parse.urljoin(base, href.replace(" ", "%20"))
        path = fetch(url, os.path.join(RAW, "fada", re.sub(r"[^A-Za-z0-9_.-]", "_", name)))
        with pdfplumber.open(path) as p:
            text = "\n".join((pg.extract_text() or "") for pg in p.pages)
        m = re.search(r"All India Vehicle Retail Data for ([A-Z][a-z]{2})[’'](\d{2})\s*\n\s*CATEGORY ([A-Z][a-z]{2})'(\d{2})", text)
        if not m:
            continue
        mon = dt.datetime.strptime(f"{m.group(1)} 20{m.group(2)}", "%b %Y").strftime("%Y-%m")
        if any(x["month"] == mon for x in months):
            continue
        block = text[m.end():].split("Source: FADA")[0]
        cats = []
        for line in block.splitlines():
            mm = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9 ()\-/]*?)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+(-?[\d.]+)%\s+(-?[\d.]+)%\s*$", line)
            if mm:
                cats.append(dict(category=mm.group(1).strip(), units=num(mm.group(2)), prev_month=num(mm.group(3)), year_ago=num(mm.group(4)), mom=num(mm.group(5)), yoy=num(mm.group(6))))
        ev = re.search(r"EVs? (?:have )?crossed[^.]*?at ([\d.]+)% in January to [A-Z][a-z]+", text)
        months.append(dict(month=mon, source=url, categories=cats, ev_share_ytd=float(ev.group(1)) if ev else None))
        # OEM annexures: "<Segment> OEM <Mon>'yy Share (%) <Mon>'yy Share (%)" then rows "NAME units share% units share%"
        seg = None
        for line in text.splitlines():
            sm = re.match(r"^\s*(Two-Wheeler|Three-Wheeler|Commercial Vehicle|Passenger Vehicle|PV|Tractor|Wheeled - Construction Equipment|Construction Equipment)\s+OEM\b", line)
            if sm:
                seg = {"PV": "Passenger Vehicle", "Wheeled - Construction Equipment": "Construction Equipment"}.get(sm.group(1), sm.group(1)); continue
            if seg:
                rm = re.match(r"^\s*([A-Z0-9][A-Z0-9 .&()'\-/,]+?)\s+([\d,]+)\s+([\d.]+)%\s+([\d,]+)\s+([\d.]+)%\s*$", line)
                if rm and not rm.group(1).startswith("TOTAL"):
                    oem.append(dict(month=mon, segment=seg, oem=rm.group(1).strip(), units=num(rm.group(2)), share=num(rm.group(3)), units_ya=num(rm.group(4)), share_ya=num(rm.group(5))))
                elif line.strip().startswith("Total"):
                    seg = None
        print("fada", mon, len(cats), "categories", flush=True)
    months.sort(key=lambda x: x["month"])
    return dict(source="FADA monthly vehicle retail press releases (fada.in)", months=months, oem_share=oem)


# ------------------------------------------------------------------ TRAI
def trai(n=18):
    base = "https://www.trai.gov.in/release-publication/reports/telecom-subscriptions-reports"
    page = fetch(base, os.path.join(RAW, "trai", "list.html"), text=True)
    pdfs = []
    for h in re.findall(r'href=["\']([^"\']+\.pdf)["\']', page):
        u = urllib.parse.urljoin(base, h)
        if u not in pdfs:
            pdfs.append(u)
    panel, lsa_latest, headline = [], None, []
    for u in pdfs[:n]:
        path = fetch(u, os.path.join(RAW, "trai", u.rsplit("/", 1)[-1]))
        try:
            with pdfplumber.open(path) as p:
                first = p.pages[0].extract_text() or ""
                mm = re.search(r"at the end of ([A-Z][a-z]+ \d{4})", first)
                if not mm:
                    continue
                month = dt.datetime.strptime(mm.group(1), "%B %Y").strftime("%Y-%m")
                ft = first.replace(",", "")
                g = lambda pat: (lambda m_: [float(x) for x in m_.groups()] if m_ else None)(re.search(pat, ft))
                bb = g(r"Broadband Subscribers (?:with|including) M2M\s*\n?\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)")
                tel = g(r"Total Telephone Subscribers \(Million\)\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)")
                td = g(r"Overall Tele-density@? (?:with M2M)?\s*\n?(?:cellular mobile connections\s*\n?)?\s*([\d.]+)%\s+([\d.]+)%\s+([\d.]+)%")
                if not any(h["month"] == month for h in headline):
                    headline.append(dict(month=month, source=u, broadband_m=bb[2] if bb else None, wireless_m=tel[0] if tel else None,
                                         wireline_m=tel[1] if tel else None, telephone_m=tel[2] if tel else None, teledensity=td[2] if td else None))
                for pg in p.pages:
                    t = pg.extract_text() or ""
                    if "Wireless (Mobile) Subscriber Base" in t and re.search(r"Annexure[- ]?II\b", t):
                        tbs = [tb for tb in pg.extract_tables() if any(r and r[0] and r[0].strip() == "Total" for r in tb)]
                        if not tbs:
                            continue
                        tb = tbs[0]
                        hdr = [h for h in re.split(r"\s{1,}", t.splitlines()[2]) if h]
                        hdr_line = next((l for l in t.splitlines() if "Bharti Airtel" in l and "Jio" in l), "")
                        ops = re.findall(r"Bharti Airtel|Reliance Com\.|Vodafone Idea|BSNL|MTNL|Reliance Jio|Total", hdr_line)
                        if not ops or ops[-1] != "Total":
                            break
                        rows = {r[0].strip(): r for r in tb if r and r[0]}
                        tot = rows.get("Total"); net = rows.get("Net Addition")
                        if not tot:
                            break
                        cur = {op: num(tot[2 + 2 * k]) for k, op in enumerate(ops)}
                        parts = sum(v or 0 for k, v in cur.items() if k != "Total")
                        if not cur.get("Total") or abs(parts - cur["Total"]) / cur["Total"] > 0.005:
                            print("trai checksum fail", month, parts, cur.get("Total"), flush=True)
                            break
                        nadd = {op: num(net[2 + 2 * k]) if net else None for k, op in enumerate(ops)}
                        panel.append(dict(month=month, source=u, subscribers=cur, net_additions=nadd))
                        if lsa_latest is None:
                            lsa_latest = dict(month=month, source=u, operators=ops,
                                              rows=[[r[0].replace("\n", " ").strip()] + [num(r[2 + 2 * k]) for k in range(len(ops))] for r in tb
                                                    if r and r[0] and r[0].strip() not in ("Total", "Net Addition", "Rural Subscribers", "Urban Subscribers") and num(r[2]) is not None or (r and r[0] and r[0].strip() == "Total")])
                        break
            print("trai", month, "ok" if panel and panel[-1]["month"] == month else "NO TABLE", flush=True)
        except Exception as e:
            print("trai fail", u, e, flush=True)
    panel.sort(key=lambda x: x["month"]); headline.sort(key=lambda x: x["month"])
    return dict(source="TRAI monthly telecom subscription press releases (page 1 highlights; Annexure-II where machine-readable)", panel=panel, headline=headline, lsa_latest=lsa_latest)


# ------------------------------------------------------------------ RBI current rates
def rbi():
    s = fetch("https://www.rbi.org.in/", os.path.join(RAW, "rbi_home.html"), text=True)
    os.remove(os.path.join(RAW, "rbi_home.html"))  # always refresh
    t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", "", s, flags=re.S))))
    seg = t[t.find("Current Rates"):t.find("Current Rates") + 2500]
    items = []
    for label, val in re.findall(r"([A-Z][A-Za-z /&>.()1-9-]{2,40}?)\s*:\s*([\d.]+%?(?:\s*-\s*[\d.]+%)?)", seg):
        items.append(dict(label=label.strip(" #*"), value=val.strip()))
    asof = re.search(r"\(As at ([^)]+)\)", seg)
    return dict(source="Reserve Bank of India homepage, Current Rates panel", url="https://www.rbi.org.in/", as_of=asof.group(1) if asof else None, rates=items)


# ------------------------------------------------------------------ PPAC daily metro prices
def ppac_prices():
    home = fetch("https://ppac.gov.in/", os.path.join(RAW, "ppac_home2.html"), text=True)
    os.remove(os.path.join(RAW, "ppac_home2.html"))
    u = next(urllib.parse.urljoin("https://ppac.gov.in/", h.replace("&amp;", "&")) for h in re.findall(r'href=["\']([^"\']+DailyPriceMSHSD_Metro[^"\']+)["\']', home))
    path = fetch(u, os.path.join(RAW, "ppac_price_hist.pdf"))
    rows = []
    with pdfplumber.open(path) as p:
        for pg in p.pages:
            for line in (pg.extract_text() or "").splitlines():
                if not re.match(r"\d{1,2}-[A-Z][a-z]{2}-\d{2}\s", line):
                    continue
                date = line.split(" ")[0]
                body = re.sub(r"\d{1,2}-[A-Z][a-z]{2}-\d{2}", " | ", line)
                parts = [re.sub(r"(?<=\d) (?=\d)", "", x) for x in body.split("|")]
                nums = [float(x) for x in re.findall(r"\d+\.\d{2}", " | ".join(parts))]
                if len(nums) >= 8:
                    rows.append([dt.datetime.strptime(date, "%d-%b-%y").date().isoformat()] + nums[:8])
    rows.sort()
    return dict(source="PPAC Retail Selling Price of Petrol & Diesel in metro cities", url=u,
                cols=["date", "petrol_delhi", "petrol_mumbai", "petrol_chennai", "petrol_kolkata", "diesel_delhi", "diesel_mumbai", "diesel_chennai", "diesel_kolkata"], rows=rows)


def main():
    import sys
    only = set(sys.argv[1:])
    path = os.path.join(ROOT, "data", "db", "sectors.json")
    out = json.load(open(path)) if only and os.path.exists(path) else {}
    out["generated_at"] = NOW
    errs = []
    for k, fn in (("autos", fada), ("telecom", trai), ("rbi_rates", rbi), ("fuel_prices", ppac_prices)):
        if only and k not in only:
            continue
        try:
            out[k] = fn()
        except Exception as e:
            errs.append(f"{k}: {type(e).__name__}: {e}"); print("ERR", k, e, flush=True)
    out["errors"] = errs
    json.dump(out, open(os.path.join(ROOT, "data", "db", "sectors.json"), "w"), separators=(",", ":"), ensure_ascii=False)
    print("autos months", len(out.get("autos", {}).get("months", [])), "oem rows", len(out.get("autos", {}).get("oem_share", [])),
          "telecom months", len(out.get("telecom", {}).get("panel", [])), "rbi", len(out.get("rbi_rates", {}).get("rates", [])),
          "fuel days", len(out.get("fuel_prices", {}).get("rows", [])), "errors", errs)


if __name__ == "__main__":
    main()
