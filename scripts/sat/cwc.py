#!/usr/bin/env python3
"""Central Water Commission weekly reservoir storage bulletins (rsms.cwc.gov.in), every Thursday, 166 reservoirs.
File names carry a serial (bulletin-DD-MM-YYYY-<n>.pdf) that rises with time; each Thursday is probed over a small
serial window around the last hit. Rows are accepted only if pct_live == live_now / live_cap * 100 (within 0.6 pt).
Output: warehouse/cwc_reservoirs/all.parquet  (date, reservoir, state_or_region, frl_m, level_m, live_cap_bcm, live_bcm,
        pct_live, pct_live_last_year, pct_live_normal, bulletin)
"""
import datetime as dt, os, re, subprocess, sys, time
import pdfplumber, pyarrow as pa, pyarrow.parquet as pq
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
RAW = os.path.join(ROOT, "data", "sources", "sat", "cwc")
OUT = os.path.join(ROOT, "warehouse", "cwc_reservoirs")
BASE = "https://rsms.cwc.gov.in/admin/storage/bulletins/"
ROW = re.compile(r"^\s*(\d{1,3})\s*([A-Z][A-Z0-9 .()&'/-]+?)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+(\d{2}\.\d{2}\.\d{4})\s*(\d+\.\d{2})\s*(\d+\.\d{2})\s*(\d+\.\d{2})")


def exists(url):
    r = subprocess.run(["curl", "-sS", "-I", "-m", "20", "-A", "Mozilla/5.0", url], capture_output=True, text=True)
    time.sleep(0.15)
    return " 200" in r.stdout.split("\n")[0]


def find(anchor=(dt.date(2025, 12, 26), 71), back_misses=6):
    """Walk week by week from a known bulletin, forward to today and backward until `back_misses` empty weeks."""
    os.makedirs(RAW, exist_ok=True)
    have = {f[9:19]: int(f.rsplit("-", 1)[1].split(".")[0]) for f in os.listdir(RAW) if f.startswith("bulletin-")}
    def week(center, lo, hi):
        for k in (0, -1, 1, -2, 2):
            d = center + dt.timedelta(k); tag = d.strftime("%d-%m-%Y")
            if tag in have:
                return have[tag]
            for n in range(lo, hi + 1):
                if n > 0 and exists(f"{BASE}bulletin-{tag}-{n}.pdf"):
                    p = os.path.join(RAW, f"bulletin-{tag}-{n}.pdf")
                    subprocess.run(["curl", "-sS", "-m", "120", "-A", "Mozilla/5.0", "-o", p, f"{BASE}bulletin-{tag}-{n}.pdf"])
                    have[tag] = n; print("found", tag, n, flush=True)
                    return n
        return None
    d0, s0 = anchor
    last, d = s0, d0
    while d <= dt.date.today():
        n = week(d, last, last + 6)
        if n: last = n
        d += dt.timedelta(7)
    last, d, miss = s0, d0 - dt.timedelta(7), 0
    while miss < back_misses and last > 1:
        n = week(d, max(1, last - 6), last)
        if n: last, miss = n, 0
        else: miss += 1
        d -= dt.timedelta(7)


def parse():
    rows = []
    for f in sorted(os.listdir(RAW)):
        if not f.startswith("bulletin-") or not f.endswith(".pdf"):
            continue
        seen = set()
        try:
            with pdfplumber.open(os.path.join(RAW, f)) as pdf:
                for pg in pdf.pages[8:20]:
                    for ln in (pg.extract_text() or "").splitlines():
                        m = ROW.match(ln)
                        if not m:
                            continue
                        name = m.group(2).strip()
                        try:
                            cap, now, pct = float(m.group(5)), float(m.group(6)), float(m.group(8))
                        except ValueError:
                            continue
                        if cap <= 0 or abs(now / cap * 100 - pct) > 0.6 or name in seen:
                            continue
                        seen.add(name)
                        d = dt.datetime.strptime(m.group(7), "%d.%m.%Y").date()
                        rows.append(dict(date=d, reservoir=name, frl_m=float(m.group(3)), level_m=float(m.group(4)), live_cap_bcm=cap, live_bcm=now,
                                         pct_live=pct, pct_live_last_year=float(m.group(9)), pct_live_normal=float(m.group(10)), bulletin=f))
        except Exception as e:
            print("parse error", f, e)
    os.makedirs(OUT, exist_ok=True)
    pq.write_table(pa.table({k: [r[k] for r in rows] for k in rows[0]}), os.path.join(OUT, "all.parquet"), compression="zstd")
    print("cwc rows", len(rows), "bulletins", len({r["bulletin"] for r in rows}), "reservoirs", len({r["reservoir"] for r in rows}))


if __name__ == "__main__":
    if "parse" not in sys.argv:
        find()
    parse()
