#!/usr/bin/env python3
"""Mutual fund database from AMFI's public NAV history (portal.amfiindia.com).

For every open-ended scheme plan: SEBI category, AMC, plan/option, and NAV at the
latest date and ~1M, 3M, 6M, 1Y, 3Y earlier (closest earlier available date in a
7-day window). Returns are point-to-point; 3Y is annualised (CAGR).
Output: data/db/amfi.json
"""
import datetime as dt, json, os, re, subprocess, time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW = os.path.join(ROOT, "data", "sources", "amfi"); os.makedirs(RAW, exist_ok=True)
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
URL = "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt={a}&todt={b}"


def window(end, days=7):
    a = (end - dt.timedelta(days)).strftime("%d-%b-%Y"); b = end.strftime("%d-%b-%Y")
    path = os.path.join(RAW, f"nav_{end.isoformat()}.txt")
    if not (os.path.exists(path) and os.path.getsize(path) > 10000):
        subprocess.run(["curl", "-sS", "-L", "-m", "300", "-A", UA, "-o", path, URL.format(a=a, b=b)], check=True)
        time.sleep(1)
    cat, amc, out = None, None, {}
    for line in open(path, encoding="utf-8", errors="ignore"):
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^(Open|Close|Interval) Ended Schemes\s*\(\s*(.*?)\s*\)\s*$", line)
        if m:
            cat = (m.group(1), m.group(2)); continue
        if ";" not in line:
            amc = line; continue
        p = line.split(";")
        if len(p) < 8 or not p[0].isdigit():
            continue
        try:
            nav = float(p[6]); d = dt.datetime.strptime(p[7], "%d-%b-%Y").date()
        except ValueError:
            continue
        code = p[0]
        prev = out.get(code)
        if prev is None or d > prev["d"]:
            out[code] = dict(d=d, nav=nav, name=p[1], plan=p[2], option=p[3], amc=amc, type=cat[0] if cat else "", cat=cat[1] if cat else "")
    return out


def main():
    today = dt.date.today()
    latest = window(today, 6)
    ref = {"1M": 30, "3M": 91, "6M": 182, "1Y": 365, "3Y": 1095}
    snaps = {k: window(today - dt.timedelta(v)) for k, v in ref.items()}
    rows = []
    for code, x in latest.items():
        if x["type"] != "Open":
            continue
        r = dict(code=code, name=x["name"], plan=x["plan"], option=x["option"], amc=x["amc"], cat=x["cat"], nav=x["nav"], date=x["d"].isoformat())
        for k, s in snaps.items():
            y = s.get(code)
            if y and y["nav"] > 0:
                g = x["nav"] / y["nav"] - 1
                yrs = (x["d"] - y["d"]).days / 365.25
                r[k] = round(((1 + g) ** (1 / yrs) - 1) * 100 if k == "3Y" and yrs > 0 else g * 100, 2)
        rows.append(r)
    json.dump(dict(source="AMFI NAV history (portal.amfiindia.com)", generated_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                   latest_date=max(r["date"] for r in rows), plans=rows),
              open(os.path.join(ROOT, "data", "db", "amfi.json"), "w"), separators=(",", ":"))
    print("plans", len(rows), "with 1Y", sum(1 for r in rows if "1Y" in r), "categories", len({r["cat"] for r in rows}))


if __name__ == "__main__":
    main()
