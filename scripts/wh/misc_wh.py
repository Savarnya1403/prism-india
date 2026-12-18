#!/usr/bin/env python3
"""Other warehouse tables.

  bse_equity     BSE CM bhavcopy (UDiFF) daily from BSE_START (default 2025-07-01): every BSE-listed security
  wb_india       World Bank WDI bulk download for India: every indicator x year
  wb_meta        indicator metadata (source organisation, definition)
  cpi_items      MoSPI CPI item-level index & inflation, All India, 2013-2025 (base 2012)
  wpi_items      MoSPI WPI item-level index, base 2011-12, all years served by the API
Usage: python misc_wh.py [bse|wb|cpi|wpi ...]
"""
import csv, datetime as dt, io, json, os, subprocess, sys, time, urllib.parse, zipfile
from collections import defaultdict
from common import fetch, weekdays, write_parquet, f, RAW, WH

TODAY = dt.date.today()


def bse():
    start = dt.date.fromisoformat(os.environ.get("BSE_START", "2025-07-01"))
    store = defaultdict(list)
    cols = ["date", "code", "symbol", "group", "isin", "name", "open", "high", "low", "close", "prev_close", "volume", "value", "trades"]
    for d in weekdays(start, TODAY):
        ym = d.strftime("%Y-%m")
        if os.path.exists(os.path.join(WH, "bse_equity", f"{ym}.parquet")) and ym < TODAY.strftime("%Y-%m"):
            continue
        p = fetch(f"https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_{d:%Y%m%d}_F_0000.CSV", os.path.join(RAW, "bse", f"bse_{d:%Y%m%d}.csv"), pause=0.5, min_bytes=10000)
        if not p:
            continue
        if not open(p, encoding="utf-8", errors="ignore").read(6).startswith("TradDt"):  # holidays return an HTML page with HTTP 200
            os.remove(p); continue
        for r in csv.DictReader(open(p, encoding="utf-8", errors="ignore")):
            store[ym].append((d, r["FinInstrmId"], r["TckrSymb"], r["SctySrs"], r["ISIN"], r["FinInstrmNm"], f(r["OpnPric"]), f(r["HghPric"]), f(r["LwPric"]), f(r["ClsPric"]),
                              f(r["PrvsClsgPric"]), f(r["TtlTradgVol"]), f(r["TtlTrfVal"]), f(r["TtlNbOfTxsExctd"])))
        for k in [k for k in store if k < ym]:
            write_parquet("bse_equity", k, {c: [x[i] for x in store[k]] for i, c in enumerate(cols)}); print("bse", k, len(store.pop(k)), flush=True)
    for k in list(store):
        write_parquet("bse_equity", k, {c: [x[i] for x in store[k]] for i, c in enumerate(cols)}); print("bse", k, len(store.pop(k)), flush=True)


def wb():
    p = fetch("https://api.worldbank.org/v2/country/IND?downloadformat=csv", os.path.join(RAW, "wb_bulk_IND.zip"), timeout=300, min_bytes=100000)
    z = zipfile.ZipFile(p)
    data = next(n for n in z.namelist() if n.startswith("API_IND"))
    meta = next(n for n in z.namelist() if n.startswith("Metadata_Indicator"))
    lines = io.TextIOWrapper(z.open(data), encoding="utf-8-sig").read().splitlines()[4:]
    rows = list(csv.reader(lines))
    hdr = rows[0]
    years = [(i, int(h)) for i, h in enumerate(hdr) if h.strip().isdigit()]
    code, name, yr, val = [], [], [], []
    for r in rows[1:]:
        for i, y in years:
            if i < len(r) and r[i].strip():
                code.append(r[3]); name.append(r[2]); yr.append(y); val.append(float(r[i]))
    write_parquet("wb_india", "all", {"indicator_code": code, "indicator": name, "year": yr, "value": val})
    m = list(csv.DictReader(io.TextIOWrapper(z.open(meta), encoding="utf-8-sig")))
    write_parquet("wb_meta", "all", {"indicator_code": [x["INDICATOR_CODE"] for x in m], "indicator": [x["INDICATOR_NAME"] for x in m],
                                      "source_note": [x.get("SOURCE_NOTE", "")[:600] for x in m], "source_org": [x.get("SOURCE_ORGANIZATION", "")[:300] for x in m]})
    print("wb rows", len(val), "indicators", len(set(code)), flush=True)


def mospi_pages(path, **params):
    rows, page = [], 1
    while True:
        url = f"https://api.mospi.gov.in/api/{path}?" + urllib.parse.urlencode(dict(params, page=page, limit=100, Format="JSON"))
        d = None
        for i in range(4):
            r = subprocess.run(["curl", "-sS", "-m", "120", "-A", "Mozilla/5.0 (PRISM India build)", url], capture_output=True, text=True)
            try:
                d = json.loads(r.stdout); break
            except Exception:
                time.sleep(3 * (i + 1))
        time.sleep(float(os.environ.get("MOSPI_PAUSE", "0.25")))
        if not d:
            break
        rows += d.get("data") or []
        if page >= int((d.get("meta_data") or {}).get("totalPages") or 1):
            break
        page += 1
    return rows


MON = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def cpi():
    out = []
    for y in range(2013, 2026):
        rows = mospi_pages("cpi/getItemIndex", base_year="2012", year=y)
        for r in rows:
            if r.get("index") not in (None, ""):
                out.append((f"{y}-{MON.index(r['month']) + 1:02d}", r["item"], f(r["index"]), f(r.get("inflation"))))
        print("cpi items", y, len(rows), flush=True)
    write_parquet("cpi_items", "all", {"month": [x[0] for x in out], "item": [x[1] for x in out], "index": [x[2] for x in out], "inflation": [x[3] for x in out]})


def wpi():
    """The WPI endpoint ignores year filters and returns the full table, so fetch it once."""
    rows = mospi_pages("wpi/getWpiRecords")
    out, seen = [], set()
    for r in rows:
        if r.get("index_value") in (None, ""):
            continue
        k = (r["year"], r["month"], r.get("majorgroup"), r.get("group"), r.get("subgroup"), r.get("sub_subgroup"), r.get("item"))
        if k in seen:
            continue
        seen.add(k)
        out.append((f"{int(r['year'])}-{MON.index(r['month']) + 1:02d}", r.get("majorgroup") or "", r.get("group") or "", r.get("subgroup") or "", r.get("sub_subgroup") or "", r.get("item") or "", f(r["index_value"])))
    write_parquet("wpi_items", "all", {c: [x[i] for x in out] for i, c in enumerate(["month", "majorgroup", "group", "subgroup", "sub_subgroup", "item", "index"])})
    print("wpi rows", len(out), flush=True)


def _table(name, rows, cols):
    if rows:
        write_parquet(name, "all", {c: [r.get(c) for r in rows] for c in cols})
    print(name, len(rows), flush=True)


def plfs():
    out = []
    for ind in range(1, 9):
        for fq in (1, 2, 3):
            rows = mospi_pages("plfs/getData", indicator_code=ind, frequency_code=fq)
            for r in rows:
                r["value"] = f(r.get("value"))
            out += rows
            print("plfs", ind, fq, len(rows), flush=True)
    cols = sorted({k for r in out for k in r})
    _table("mospi_plfs", out, cols)


def asi():
    out = []
    for y in ("2020-21", "2021-22", "2022-23", "2023-24", "2024-25"):
        rows = mospi_pages("asi/getASIData", classification_year=2008, sector_code="Combined", nic_type="2-digit", year=y)
        for r in rows:
            r["value"] = f(r.get("value"))
        out += rows
        print("asi", y, len(rows), flush=True)
    cols = sorted({k for r in out for k in r})
    _table("mospi_asi", out, cols)


def nas():
    out = []
    for fq in ("Annually", "Quarterly"):
        for ind in range(1, 23):
            rows = mospi_pages("nas/getNASData", series="Current", frequency_code=fq, indicator_code=ind)
            for r in rows:
                r["current_price"], r["constant_price"] = f(r.get("current_price")), f(r.get("constant_price"))
            out += rows
            print("nas", fq, ind, len(rows), flush=True)
    cols = sorted({k for r in out for k in r})
    _table("mospi_nas", out, cols)


def _main():
    for j in sys.argv[1:] or ["wb", "cpi", "bse", "wpi"]:
        {"bse": bse, "wb": wb, "cpi": cpi, "wpi": wpi, "plfs": plfs, "asi": asi, "nas": nas}[j]()
        print("DONE", j, flush=True)


if __name__ == "__main__":
    _main()
