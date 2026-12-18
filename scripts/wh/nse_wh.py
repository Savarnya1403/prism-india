#!/usr/bin/env python3
"""NSE warehouse from NSE's public archives (nsearchives.nseindia.com). No authentication, no bot bypass.

Tables (Parquet, one file per month):
  nse_equity   every security/series in the CM bhavcopy, daily, from NSE_EQ_START (default 2016-01-01)
               old format (cmDDMONYYYYbhav.csv.zip) before 8 Jul 2024, UDiFF after
  nse_fo       every futures & options contract, daily, from NSE_FO_START (default 2025-07-01), UDiFF
  nse_indices  every NSE index close, P/E, P/B, dividend yield, daily, from NSE_EQ_START
  nse_mwpl     combined open interest vs market-wide position limit per F&O stock, daily (F&O period)
  nse_pvol     participant-wise trading volume (FII/DII/Pro/Client), daily (F&O period)
  nse_ban      securities in the F&O ban period, daily (F&O period)
Usage: python nse_wh.py [equity|fo|extras ...]
"""
import csv, io, os, sys, zipfile, datetime as dt
from collections import defaultdict
from common import fetch, weekdays, write_parquet, f, RAW, WH

B = "https://nsearchives.nseindia.com"
EQ_START = dt.date.fromisoformat(os.environ.get("NSE_EQ_START", "2016-01-01"))
FO_START = dt.date.fromisoformat(os.environ.get("NSE_FO_START", "2025-07-01"))
UDIFF = dt.date(2024, 7, 8)
TODAY = dt.date.today()
R = os.path.join(RAW, "nse")


def month_done(table, ym):
    return os.path.exists(os.path.join(WH, table, f"{ym}.parquet")) and ym < TODAY.strftime("%Y-%m")


def read_zip_csv(path):
    z = zipfile.ZipFile(path)
    return list(csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8", errors="ignore")))


def equity():
    by_month = defaultdict(list)
    for d in weekdays(EQ_START, TODAY):
        ym = d.strftime("%Y-%m")
        if month_done("nse_equity", ym):
            continue
        if d >= UDIFF:
            p = fetch(f"{B}/content/cm/BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip", os.path.join(R, f"cm_{d:%Y%m%d}.zip"))
            if not p:
                continue
            try:
                rows = read_zip_csv(p)
            except zipfile.BadZipFile:
                os.remove(p); continue
            for r in rows:
                by_month[ym].append((d, r["TckrSymb"], r["SctySrs"], r["ISIN"], f(r["OpnPric"]), f(r["HghPric"]), f(r["LwPric"]), f(r["ClsPric"]), f(r["PrvsClsgPric"]), f(r["TtlTradgVol"]), f(r["TtlTrfVal"]), f(r["TtlNbOfTxsExctd"])))
        else:
            mon = d.strftime("%b").upper()
            p = fetch(f"{B}/content/historical/EQUITIES/{d:%Y}/{mon}/cm{d:%d}{mon}{d:%Y}bhav.csv.zip", os.path.join(R, "old", f"cm_{d:%Y%m%d}.zip"))
            if not p:
                continue
            try:
                rows = read_zip_csv(p)
            except zipfile.BadZipFile:
                os.remove(p); continue
            for r in rows:
                by_month[ym].append((d, r["SYMBOL"].strip(), r["SERIES"].strip(), r.get("ISIN", "").strip(), f(r["OPEN"]), f(r["HIGH"]), f(r["LOW"]), f(r["CLOSE"]), f(r["PREVCLOSE"]), f(r["TOTTRDQTY"]), f(r["TOTTRDVAL"]), f(r.get("TOTALTRADES"))))
        flush("nse_equity", by_month, ym_now=ym, cols=["date", "symbol", "series", "isin", "open", "high", "low", "close", "prev_close", "volume", "value", "trades"])
        idx(d)
    flush("nse_equity", by_month, force=True, cols=["date", "symbol", "series", "isin", "open", "high", "low", "close", "prev_close", "volume", "value", "trades"])
    flush("nse_indices", IDX, force=True, cols=["date", "index", "open", "high", "low", "close", "chg_pct", "volume", "turnover_cr", "pe", "pb", "dy"])


IDX = defaultdict(list)


def idx(d):
    ym = d.strftime("%Y-%m")
    if month_done("nse_indices", ym):
        return
    p = fetch(f"{B}/content/indices/ind_close_all_{d:%d%m%Y}.csv", os.path.join(R, f"idx_{d:%Y%m%d}.csv"))
    if not p:
        return
    for r in csv.DictReader(open(p, encoding="utf-8", errors="ignore")):
        n = (r.get("Index Name") or "").strip()
        if n:
            IDX[ym].append((d, n, f(r.get("Open Index Value")), f(r.get("High Index Value")), f(r.get("Low Index Value")), f(r.get("Closing Index Value")),
                            f(r.get("Change(%)")), f(r.get("Volume")), f(r.get("Turnover (Rs. Cr.)")), f(r.get("P/E")), f(r.get("P/B")), f(r.get("Div Yield"))))
    flush("nse_indices", IDX, ym_now=ym, cols=["date", "index", "open", "high", "low", "close", "chg_pct", "volume", "turnover_cr", "pe", "pb", "dy"])


def flush(table, store, ym_now=None, force=False, cols=None):
    for ym in list(store):
        if force or (ym_now and ym < ym_now):
            rows = store.pop(ym)
            if rows:
                write_parquet(table, ym, {c: [r[i] for r in rows] for i, c in enumerate(cols)})
                print(table, ym, len(rows), flush=True)


FO_COLS = ["date", "instrument", "symbol", "expiry", "strike", "option_type", "open", "high", "low", "close", "settle", "underlying", "oi", "oi_change", "contracts", "value", "trades", "lot"]


def fo():
    store = defaultdict(list)
    for d in weekdays(FO_START, TODAY):
        ym = d.strftime("%Y-%m")
        if month_done("nse_fo", ym):
            continue
        p = fetch(f"{B}/content/fo/BhavCopy_NSE_FO_0_0_0_{d:%Y%m%d}_F_0000.csv.zip", os.path.join(R, "fo", f"fo_{d:%Y%m%d}.zip"))
        if not p:
            continue
        try:
            rows = read_zip_csv(p)
        except zipfile.BadZipFile:
            os.remove(p); continue
        for r in rows:
            store[ym].append((d, r["FinInstrmTp"], r["TckrSymb"], r["XpryDt"], f(r["StrkPric"]), r["OptnTp"] or None, f(r["OpnPric"]), f(r["HghPric"]), f(r["LwPric"]), f(r["ClsPric"]),
                              f(r["SttlmPric"]), f(r["UndrlygPric"]), f(r["OpnIntrst"]), f(r["ChngInOpnIntrst"]), f(r["TtlTradgVol"]), f(r["TtlTrfVal"]), f(r["TtlNbOfTxsExctd"]), f(r["NewBrdLotQty"])))
        flush("nse_fo", store, ym_now=ym, cols=FO_COLS)
    flush("nse_fo", store, force=True, cols=FO_COLS)


def extras():
    mw, pv, ban = defaultdict(list), defaultdict(list), defaultdict(list)
    for d in weekdays(FO_START, TODAY):
        ym = d.strftime("%Y-%m"); dmy = d.strftime("%d%m%Y")
        p = fetch(f"{B}/archives/nsccl/mwpl/combineoi_{dmy}.zip", os.path.join(R, "mwpl", f"mwpl_{d:%Y%m%d}.zip"))
        if p:
            try:
                for r in read_zip_csv(p):
                    r = {k.strip(): v for k, v in r.items() if k}
                    mw[ym].append((d, r.get("NSE Symbol", "").strip(), r.get("Scrip Name", "").strip(), f(r.get("MWPL")), f(r.get("Open Interest")), f(r.get("Future Equivalent Open Interest")), (r.get("Limit for Next Day") or "").strip()))
            except Exception:
                pass
        p = fetch(f"{B}/content/nsccl/fao_participant_vol_{dmy}.csv", os.path.join(R, "pvol", f"pvol_{d:%Y%m%d}.csv"))
        if p:
            lines = open(p, encoding="utf-8", errors="ignore").read().splitlines()[1:]
            for r in csv.DictReader(lines):
                k = {kk.strip(): vv for kk, vv in r.items() if kk}
                if (k.get("Client Type") or "").strip() in ("Client", "DII", "FII", "Pro"):
                    pv[ym].append((d, k["Client Type"].strip(), f(k.get("Future Index Long")), f(k.get("Future Index Short")), f(k.get("Future Stock Long")), f(k.get("Future Stock Short")),
                                   f(k.get("Option Index Call Long")), f(k.get("Option Index Put Long")), f(k.get("Option Index Call Short")), f(k.get("Option Index Put Short"))))
        p = fetch(f"{B}/archives/fo/sec_ban/fo_secban_{dmy}.csv", os.path.join(R, "ban", f"ban_{d:%Y%m%d}.csv"), min_bytes=10)
        if p:
            for line in open(p, encoding="utf-8", errors="ignore").read().splitlines()[1:]:
                parts = line.split(",")
                if len(parts) >= 2 and parts[1].strip():
                    ban[ym].append((d, parts[1].strip()))
        flush("nse_mwpl", mw, ym_now=ym, cols=["date", "symbol", "name", "mwpl", "oi", "fut_eq_oi", "limit_next_day"])
        flush("nse_pvol", pv, ym_now=ym, cols=["date", "participant", "fut_idx_long", "fut_idx_short", "fut_stk_long", "fut_stk_short", "opt_idx_call_long", "opt_idx_put_long", "opt_idx_call_short", "opt_idx_put_short"])
        flush("nse_ban", ban, ym_now=ym, cols=["date", "symbol"])
    flush("nse_mwpl", mw, force=True, cols=["date", "symbol", "name", "mwpl", "oi", "fut_eq_oi", "limit_next_day"])
    flush("nse_pvol", pv, force=True, cols=["date", "participant", "fut_idx_long", "fut_idx_short", "fut_stk_long", "fut_stk_short", "opt_idx_call_long", "opt_idx_put_long", "opt_idx_call_short", "opt_idx_put_short"])
    flush("nse_ban", ban, force=True, cols=["date", "symbol"])


if __name__ == "__main__":
    jobs = sys.argv[1:] or ["fo", "extras", "equity"]
    for j in jobs:
        {"equity": equity, "fo": fo, "extras": extras}[j]()
        print("DONE", j, flush=True)
