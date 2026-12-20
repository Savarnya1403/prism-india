#!/usr/bin/env python3
"""Petroleum Planning & Analysis Cell (PPAC, Ministry of Petroleum and Natural Gas) monthly data, from the same public
endpoints the ppac.gov.in pages call to fill their tables (no login, no captcha). Financial years offered on each page.

  crude_processing     crude throughput by refinery and company, '000 tonnes        (page production/crude-processing)
  import_export        imports and exports of crude, LNG and products, '000 t and US$ m (page import-export)
  consumption          consumption of petroleum products, '000 t                    (page consumption/products-wise)
  crude_production     indigenous crude production by company / field, MMT           (page production/indigenous-crude-oil)
  gas_consumption      natural gas consumption by sector, MMSCM                       (page natural-gas/consumption)
  crude_price          Indian crude basket FOB, US$/bbl                               (page prices/international-prices-of-crude-oil)
  refinery_capacity    installed capacity by refinery, '000 t a year (HTML table, page infrastructure/installed-refinery-capacity)
Rows keep PPAC's own labels and grouping (section headers become 'grp'). -> warehouse/ppac_monthly, ppac_refinery_capacity
"""
import datetime as dt, html, io, json, os, re, subprocess, sys
import pyarrow as pa, pyarrow.parquet as pq
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
TMP = os.path.join(ROOT, "data", "raw_tmp")
CK = os.path.join(TMP, "ppac.cookies")
B = "https://ppac.gov.in"
MONTHS = ["april", "may", "june", "july", "august", "september", "october", "november", "december", "january", "february", "march"]
PAGES = [  # dataset, page path, endpoint, page id, reportBy values {code: unit}
    ("crude_processing", "production/crude-processing", "getCrudeProcessingData", 41, {"1": "000 t"}),
    ("import_export", "import-export", "getImportExports", 14, {"1": "000 t", "3": "US$ million"}),
    ("consumption", "consumption/products-wise", "getConsumptionPetroleumProductsData", 43, {"1": "000 t"}),
    ("crude_production", "production/indigenous-crude-oil", "getProduction", 3, {"1": "million t"}),
    ("gas_consumption", "natural-gas/consumption", "getGasConsumption", 138, {"4": "MMSCM"}),
    ("crude_price", "prices/international-prices-of-crude-oil", "getInternationalPricesCrudeOil", 30, {"4": "US$/bbl"}),
]


def sh(args):
    return subprocess.run(["curl", "-sSL", "--http1.1", "-m", "120", "-A", "Mozilla/5.0", "-b", CK, "-c", CK] + args, capture_output=True, text=True).stdout


def token(path):
    h = sh([f"{B}/{path}"])
    m = re.search(r'name="csrf_test_name" value="([^"]+)"', h)
    fys = sorted(set(re.findall(r'<option value="((?:19|20)\d{2}-(?:19|20)\d{2})"', h)))
    return (m.group(1) if m else None), fys, h


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", str(s)))).strip()


def fy_month(fy, mname):
    y0 = int(fy[:4]); i = MONTHS.index(mname)
    return dt.date(y0 + (i >= 9), (i + 3) % 12 + 1, 1)


def main():
    os.makedirs(TMP, exist_ok=True)
    rows = []
    for ds, path, ep, pid, rbs in PAGES:
        tok, fys, _ = token(path)
        fys = sorted(set(fys) | ({"2023-2024", "2024-2025", "2025-2026"} if ds == "crude_price" else set()))
        for rb, unit in rbs.items():
            for fy in fys:
                out = sh(["-X", "POST", "-H", "X-Requested-With: XMLHttpRequest", "--data-urlencode", f"financialYear={fy}", "--data-urlencode", f"reportBy={rb}",
                          "--data-urlencode", f"pageId={pid}", "--data-urlencode", f"csrf_test_name={tok}", f"{B}/AjaxController/{ep}"])
                try:
                    d = json.loads(out)
                except Exception:
                    print("bad json", ds, fy, out[:80]); continue
                tok = d.get("token", tok)
                res = d.get("result") or []
                items = list(res.values()) if isinstance(res, dict) else res
                grp, n = "", 0
                for it in items:
                    title = clean(it.get("title", ""))
                    vals = {m: it.get(m) for m in MONTHS}
                    has = [m for m, v in vals.items() if v not in ("", None)]
                    if not has:
                        if title and not title.lower().startswith(("note", "-", "source", "*")):
                            grp = title
                        continue
                    bold = "<b" in str(it.get("title", ""))
                    for m in has:
                        try:
                            v = float(str(vals[m]).replace(",", ""))
                        except ValueError:
                            continue
                        rows.append(dict(dataset=ds, unit=unit, fy=fy, month=fy_month(fy, m), grp=grp, item=title, is_total=bold or "total" in title.lower(), value=v))
                        n += 1
                print(ds, unit, fy, n, flush=True)
    os.makedirs(os.path.join(WH, "ppac_monthly"), exist_ok=True)
    cols = ["dataset", "unit", "fy", "month", "grp", "item", "is_total", "value"]
    pq.write_table(pa.table({c: [r[c] for r in rows] for c in cols}), os.path.join(WH, "ppac_monthly", "all.parquet"), compression="zstd")
    print("ppac_monthly", len(rows))
    # installed refinery capacity (HTML table)
    import pandas as pd
    _, _, h = token("infrastructure/installed-refinery-capacity")
    t = pd.read_html(io.StringIO(h))[0]
    col = t.columns[-1]
    cap = []
    for _, r in t.iterrows():
        try:
            v = float(str(r[col]).replace(",", ""))
        except ValueError:
            continue
        cap.append(dict(company=clean(r[t.columns[0]]), refinery=clean(r[t.columns[1]]), state=clean(r[t.columns[2]]), capacity_tmt=v, as_of=str(col)))
    os.makedirs(os.path.join(WH, "ppac_refinery_capacity"), exist_ok=True)
    pq.write_table(pa.table({c: [r[c] for r in cap] for c in cap[0]}), os.path.join(WH, "ppac_refinery_capacity", "all.parquet"), compression="zstd")
    print("refinery capacity rows", len(cap), "total", sum(r["capacity_tmt"] for r in cap if "total" not in r["company"].lower() and "total" not in r["refinery"].lower()))
    for r in cap:
        print("  ", r["company"][:40], "|", r["refinery"], "|", r["capacity_tmt"])


if __name__ == "__main__":
    main()
