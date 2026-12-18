#!/usr/bin/env python3
"""NSE market database from NSE's public archive files (nsearchives.nseindia.com).

Per trading day:
  - CM bhavcopy (UDiFF)            -> OHLC, volume, value, trades for every EQ-series stock
  - all-indices close file          -> every NSE index close, P/E, P/B, dividend yield
  - participant-wise open interest  -> FII / DII / Pro / Client futures & options positioning
  - sec_bhavdata_full (last 60 days)-> delivery quantity and delivery %
Holidays return 404 and are skipped. Requests are paced. Raw files are cached in data/sources/nse/.
Output: data/db/nse.json (columnar).
"""
import csv, datetime as dt, io, json, os, subprocess, sys, time, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW = os.path.join(ROOT, "data", "sources", "nse")
OUT = os.path.join(ROOT, "data", "db")
os.makedirs(RAW, exist_ok=True); os.makedirs(OUT, exist_ok=True)
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
BASE = "https://nsearchives.nseindia.com"
DAYS = int(os.environ.get("NSE_DAYS", "400"))      # calendar days back
DELIV_DAYS = int(os.environ.get("NSE_DELIV", "60"))  # trading days with delivery data


def get(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    r = subprocess.run(["curl", "-sS", "-L", "-m", "60", "-A", UA, "-o", path, "-w", "%{http_code}", url], capture_output=True, text=True)
    time.sleep(0.35)
    if r.stdout.strip() != "200":
        if os.path.exists(path):
            os.remove(path)
        return None
    return path


def f(x):
    try:
        return float(str(x).strip().replace(",", ""))
    except Exception:
        return None


def main():
    today = dt.date.today()
    days = [today - dt.timedelta(d) for d in range(DAYS, -1, -1)]
    days = [d for d in days if d.weekday() < 5]
    dates, eq, idx, poi, deliv, names = [], {}, {}, [], {}, {}
    for d in days:
        ymd, dmy = d.strftime("%Y%m%d"), d.strftime("%d%m%Y")
        p = get(f"{BASE}/content/cm/BhavCopy_NSE_CM_0_0_0_{ymd}_F_0000.csv.zip", os.path.join(RAW, f"cm_{ymd}.zip"))
        if not p:
            continue
        try:
            z = zipfile.ZipFile(p)
            rows = list(csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8")))
        except zipfile.BadZipFile:
            os.remove(p); continue
        i = len(dates)
        dates.append(d.isoformat())
        for r in rows:
            if r["SctySrs"] != "EQ":
                continue
            s = r["TckrSymb"]
            names[s] = r["FinInstrmNm"]
            e = eq.setdefault(s, {"o": {}, "h": {}, "l": {}, "c": {}, "v": {}, "val": {}, "t": {}})
            e["o"][i], e["h"][i], e["l"][i], e["c"][i] = f(r["OpnPric"]), f(r["HghPric"]), f(r["LwPric"]), f(r["ClsPric"])
            e["v"][i], e["val"][i], e["t"][i] = f(r["TtlTradgVol"]), f(r["TtlTrfVal"]), f(r["TtlNbOfTxsExctd"])
        p = get(f"{BASE}/content/indices/ind_close_all_{dmy}.csv", os.path.join(RAW, f"idx_{ymd}.csv"))
        if p:
            for r in csv.DictReader(open(p, encoding="utf-8", errors="ignore")):
                n = r.get("Index Name", "").strip()
                if not n:
                    continue
                x = idx.setdefault(n, {"c": {}, "pe": {}, "pb": {}, "dy": {}, "chg": {}})
                x["c"][i], x["pe"][i], x["pb"][i], x["dy"][i], x["chg"][i] = f(r["Closing Index Value"]), f(r["P/E"]), f(r["P/B"]), f(r["Div Yield"]), f(r["Change(%)"])
        p = get(f"{BASE}/content/nsccl/fao_participant_oi_{dmy}.csv", os.path.join(RAW, f"poi_{ymd}.csv"))
        if p:
            lines = open(p, encoding="utf-8", errors="ignore").read().splitlines()[1:]
            for r in csv.DictReader(lines):
                k = {kk.strip(): vv for kk, vv in r.items() if kk}
                if k.get("Client Type", "").strip() in ("Client", "DII", "FII", "Pro"):
                    poi.append({"i": i, "who": k["Client Type"].strip(), **{kk: f(vv) for kk, vv in k.items() if kk != "Client Type"}})
        print(d, "ok", len(rows), flush=True)
    # delivery for the last N trading days
    for i in range(max(0, len(dates) - DELIV_DAYS), len(dates)):
        d = dt.date.fromisoformat(dates[i])
        p = get(f"{BASE}/products/content/sec_bhavdata_full_{d.strftime('%d%m%Y')}.csv", os.path.join(RAW, f"deliv_{d.strftime('%Y%m%d')}.csv"))
        if not p:
            continue
        for r in csv.DictReader(open(p, encoding="utf-8", errors="ignore")):
            r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
            if r.get("SERIES") != "EQ":
                continue
            deliv.setdefault(r["SYMBOL"], {})[i] = f(r.get("DELIV_PER"))
    n = len(dates)
    col = lambda m: [m.get(i) for i in range(n)]
    out = dict(source="NSE public archives (nsearchives.nseindia.com)", generated_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               dates=dates,
               equity={s: {"name": names.get(s, ""), **{k: col(e[k]) for k in ("o", "h", "l", "c", "v", "val", "t")}, "dp": col(deliv.get(s, {}))} for s, e in eq.items()},
               indices={k: {kk: col(v) for kk, v in x.items()} for k, x in idx.items()},
               participant_oi=poi)
    json.dump(out, open(os.path.join(OUT, "nse.json"), "w"), separators=(",", ":"))
    print("days", n, "stocks", len(eq), "indices", len(idx), "poi rows", len(poi), "deliv symbols", len(deliv))


if __name__ == "__main__":
    main()
