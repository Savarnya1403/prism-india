#!/usr/bin/env python3
"""NSE history backfill from the public archives (nsearchives.nseindia.com, plain files, no API).

  fo_old    F&O bhavcopy, old format (content/historical/DERIVATIVES/YYYY/MON/foDDMONYYYYbhav.csv.zip), 2019-01 to the
            UDiFF switch (2024-07-05); appended to warehouse/nse_fo (same columns; underlying/trades/lot not in old files).
  poi       Participant-wise open interest (FII, DII, Pro, Client) by product, 2019 onward -> warehouse/nse_poi
  pvol      Participant-wise volume, 2019 to 2025-06 (later months already in warehouse/nse_pvol)  -> warehouse/nse_pvol
  fiistats  FII derivative statistics (buy/sell value, open interest by product), 2019 onward -> warehouse/nse_fii_stats
  pr        Daily 'PR' bundle (archives/equities/bhavcopy/pr/PRddmmyy.zip), 2019 onward: circuit-band hits (bh), 52-week
            highs/lows (hl), market capitalisation and issue size per security (mcap), and every corporate announcement
            (an) with symbol and category. -> nse_band_hits, nse_52w, nse_mcap, nse_announcements
  mto       Security-wise delivery position (MTO_DDMMYYYY.DAT), 2016 onward -> warehouse/nse_delivery
Raw files are parsed into the warehouse and deleted (they are re-downloadable); only Parquet is kept.
Usage: nse_hist.py job [job ...]
"""
import csv, datetime as dt, io, os, sys, time, zipfile
from collections import defaultdict
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "wh"))
from common import fetch, weekdays, write_parquet, f, WH
B = "https://nsearchives.nseindia.com"
TMP = os.path.join(os.path.dirname(__file__), "..", "..", "data", "raw_tmp")
os.makedirs(TMP, exist_ok=True)
TODAY = dt.date.today()
FO_COLS = ["date", "instrument", "symbol", "expiry", "strike", "option_type", "open", "high", "low", "close", "settle", "underlying", "oi", "oi_change", "contracts", "value", "trades", "lot"]
MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


def done(table, ym):
    return os.path.exists(os.path.join(WH, table, f"{ym}.parquet")) and ym < TODAY.strftime("%Y-%m")


def flush(table, store, cols, keep=None):
    for ym in [k for k in store if k != keep]:
        rows = store.pop(ym)
        if rows:
            write_parquet(table, ym, {c: [r[i] for r in rows] for i, c in enumerate(cols)})
            print(table, ym, len(rows), flush=True)


def get(url, name, min_bytes=200):
    p = fetch(url, os.path.join(TMP, name), pause=0.25, min_bytes=min_bytes)
    return p


def fo_old():
    store = defaultdict(list)
    y0 = dt.date.fromisoformat(os.environ.get("FO_OLD_START", "2019-01-01"))
    y1 = dt.date.fromisoformat(os.environ.get("FO_OLD_END", "2024-07-05"))
    for d in weekdays(y0, y1):
        ym = d.strftime("%Y-%m")
        if done("nse_fo", ym):
            continue
        p = get(f"{B}/content/historical/DERIVATIVES/{d.year}/{MON[d.month - 1]}/fo{d:%d}{MON[d.month - 1]}{d.year}bhav.csv.zip", f"fo_{d:%Y%m%d}.zip", 5000)
        if not p:
            continue
        try:
            z = zipfile.ZipFile(p)
            for r in csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8", errors="ignore")):
                r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
                ot = r.get("OPTION_TYP")
                store[ym].append((d, r.get("INSTRUMENT"), r.get("SYMBOL"), r.get("EXPIRY_DT"), f(r.get("STRIKE_PR")), None if ot in ("XX", "", None) else ot, f(r.get("OPEN")), f(r.get("HIGH")),
                                  f(r.get("LOW")), f(r.get("CLOSE")), f(r.get("SETTLE_PR")), None, f(r.get("OPEN_INT")), f(r.get("CHG_IN_OI")), f(r.get("CONTRACTS")),
                                  (f(r.get("VAL_INLAKH")) or 0) * 1e5, None, None))
        except zipfile.BadZipFile:
            pass
        os.remove(p)
        flush("nse_fo", store, FO_COLS, keep=ym)
    flush("nse_fo", store, FO_COLS)


def participant(kind, table, start, end):
    cols = ["date", "participant", "fut_idx_long", "fut_idx_short", "fut_stk_long", "fut_stk_short", "opt_idx_call_long", "opt_idx_put_long", "opt_idx_call_short", "opt_idx_put_short",
            "opt_stk_call_long", "opt_stk_put_long", "opt_stk_call_short", "opt_stk_put_short", "total_long", "total_short"]
    store = defaultdict(list)
    for d in weekdays(start, end):
        ym = d.strftime("%Y-%m")
        if done(table, ym):
            continue
        p = get(f"{B}/content/nsccl/fao_participant_{kind}_{d:%d%m%Y}.csv", f"{kind}_{d:%Y%m%d}.csv", 100)
        if not p:
            continue
        lines = open(p, encoding="utf-8", errors="ignore").read().splitlines()[1:]
        for r in csv.DictReader(lines):
            k = {kk.strip(): (vv or "").strip() for kk, vv in r.items() if kk}
            ct = k.get("Client Type", "")
            if ct in ("Client", "DII", "FII", "Pro"):
                g = lambda n: f(k.get(n))
                store[ym].append((d, ct, g("Future Index Long"), g("Future Index Short"), g("Future Stock Long"), g("Future Stock Short"), g("Option Index Call Long"), g("Option Index Put Long"),
                                  g("Option Index Call Short"), g("Option Index Put Short"), g("Option Stock Call Long"), g("Option Stock Put Long"), g("Option Stock Call Short"),
                                  g("Option Stock Put Short"), g("Total Long Contracts"), g("Total Short Contracts")))
        os.remove(p)
        flush(table, store, cols, keep=ym)
    flush(table, store, cols)


def poi():
    participant("oi", "nse_poi", dt.date(2019, 1, 1), TODAY)


def pvol():
    participant("vol", "nse_pvol_hist", dt.date(2019, 1, 1), dt.date(2025, 6, 30))


def fiistats():
    import xlrd
    cols = ["date", "product", "buy_contracts", "buy_value_cr", "sell_contracts", "sell_value_cr", "oi_contracts", "oi_value_cr"]
    store = defaultdict(list)
    for d in weekdays(dt.date(2019, 1, 1), TODAY):
        ym = d.strftime("%Y-%m")
        if done("nse_fii_stats", ym):
            continue
        p = get(f"{B}/content/fo/fii_stats_{d:%d}-{d:%b}-{d.year}.xls", f"fii_{d:%Y%m%d}.xls", 2000)
        if not p:
            continue
        try:
            sh = xlrd.open_workbook(p).sheet_by_index(0)
            for i in range(sh.nrows):
                row = sh.row_values(i)
                name = str(row[0]).strip().upper()
                if name in ("INDEX FUTURES", "INDEX OPTIONS", "STOCK FUTURES", "STOCK OPTIONS", "NIFTY FUTURES", "NIFTY OPTIONS", "BANKNIFTY FUTURES", "BANKNIFTY OPTIONS",
                            "FINNIFTY FUTURES", "FINNIFTY OPTIONS", "MIDCPNIFTY FUTURES", "MIDCPNIFTY OPTIONS", "INTEREST RATE FUTURES"):
                    v = [f(str(x)) if x not in ("", None) else None for x in row[1:7]]
                    if len(v) == 6 and v[0] is not None:
                        store[ym].append((d, name.title(), *v))
        except Exception as e:
            print("fii parse", d, e)
        os.remove(p)
        flush("nse_fii_stats", store, cols, keep=ym)
    flush("nse_fii_stats", store, cols)


def mto():
    cols = ["date", "symbol", "series", "traded_qty", "deliverable_qty", "delivery_pct"]
    store = defaultdict(list)
    for d in weekdays(dt.date(2016, 1, 1), TODAY):
        ym = d.strftime("%Y-%m")
        if done("nse_delivery", ym):
            continue
        p = get(f"{B}/archives/equities/mto/MTO_{d:%d%m%Y}.DAT", f"mto_{d:%Y%m%d}.dat", 2000)
        if not p:
            continue
        for ln in open(p, encoding="utf-8", errors="ignore"):
            c = [x.strip() for x in ln.split(",")]
            if len(c) >= 7 and c[0] == "20" and c[3] in ("EQ", "BE", "BZ", "SM", "ST"):
                store[ym].append((d, c[2], c[3], f(c[4]), f(c[5]), f(c[6])))
        os.remove(p)
        flush("nse_delivery", store, cols, keep=ym)
    flush("nse_delivery", store, cols)


def pr():
    import re
    store = {k: defaultdict(list) for k in ("nse_band_hits", "nse_52w", "nse_mcap", "nse_announcements")}
    cols = {"nse_band_hits": ["date", "symbol", "series", "band"], "nse_52w": ["date", "security", "new", "previous", "status"],
            "nse_mcap": ["date", "symbol", "series", "issue_size", "close", "mcap_cr"], "nse_announcements": ["date", "symbol", "company", "category", "text"]}
    AN = re.compile(r"^(.*?)\s+([A-Z0-9&\-]+)\s+:\s+(.*?)\s+\2\s+:\s+(.*)$")
    for d in weekdays(dt.date(2019, 1, 1), TODAY):
        ym = d.strftime("%Y-%m")
        if all(done(t, ym) for t in store):
            continue
        p = get(f"{B}/archives/equities/bhavcopy/pr/PR{d:%d%m%y}.zip", f"pr_{d:%Y%m%d}.zip", 5000)
        if not p:
            continue
        try:
            z = zipfile.ZipFile(p); names = {n.lower()[:2]: n for n in z.namelist()}
            rd = lambda k: io.TextIOWrapper(z.open(names[k]), encoding="utf-8", errors="ignore") if k in names else None
            if rd("bh"):
                for r in csv.DictReader(rd("bh")):
                    r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
                    store["nse_band_hits"][ym].append((d, r.get("SYMBOL"), r.get("SERIES"), r.get("HIGH/LOW")))
            if rd("hl"):
                for r in csv.DictReader(rd("hl")):
                    r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
                    store["nse_52w"][ym].append((d, r.get("SECURITY"), f(r.get("NEW")), f(r.get("PREVIOUS")), r.get("NEW_STATUS")))
            if rd("mc"):
                for r in csv.DictReader(rd("mc")):
                    r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
                    mc = f(r.get("Market Cap(Rs.)"))
                    store["nse_mcap"][ym].append((d, r.get("Symbol"), r.get("Series"), f(r.get("Issue Size")), f(r.get("Close Price/Paid up value(Rs.)")), round(mc / 1e7, 2) if mc else None))
            if rd("an"):
                for ln in list(rd("an"))[1:]:
                    m = AN.match(ln.strip())
                    if m:
                        store["nse_announcements"][ym].append((d, m.group(2), m.group(1).strip(), m.group(3).strip(), m.group(4).strip()[:500]))
        except Exception as e:
            print("pr parse", d, repr(e)[:80])
        os.remove(p)
        for t in store:
            flush(t, store[t], cols[t], keep=ym)
    for t in store:
        flush(t, store[t], cols[t])


if __name__ == "__main__":
    J = dict(pr=pr, fo_old=fo_old, poi=poi, pvol=pvol, fiistats=fiistats, mto=mto)
    for j in sys.argv[1:]:
        J[j]()
        print("DONE", j, flush=True)
