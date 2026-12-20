"""Shared helpers for the PRISM India warehouse (polite, cached HTTP; Parquet writers)."""
import os, subprocess, time, datetime as dt
import pyarrow as pa, pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WH = os.path.join(ROOT, "warehouse")
RAW = os.path.join(ROOT, "data", "sources")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
os.makedirs(WH, exist_ok=True)


def fetch(url, path, pause=0.3, timeout=120, min_bytes=50):
    """Download url to path once (cached). Returns path, or None on 404/failure. Never retries aggressively."""
    if os.path.exists(path) and os.path.getsize(path) >= min_bytes:
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    for attempt in range(3):
        r = subprocess.run(["curl", "-sS", "-L", "-m", str(timeout), "-A", UA, "-o", tmp, "-w", "%{http_code}", url], capture_output=True, text=True)
        time.sleep(pause)
        code = r.stdout.strip()
        if r.returncode == 0 and code == "200" and os.path.exists(tmp) and os.path.getsize(tmp) >= min_bytes:   # returncode != 0: timed out / cut off mid-transfer
            os.replace(tmp, path)
            return path
        if code in ("404", "403"):
            break
        time.sleep(3 * (attempt + 1))
    if os.path.exists(tmp):
        os.remove(tmp)
    return None


def weekdays(start, end):
    d = start
    while d <= end:
        if d.weekday() < 5:
            yield d
        d += dt.timedelta(1)


def write_parquet(table_name, part, columns: dict):
    """Write one partition: warehouse/<table>/<part>.parquet"""
    path = os.path.join(WH, table_name, f"{part}.parquet")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pq.write_table(pa.table(columns), path, compression="zstd")
    return path


def f(x):
    try:
        x = str(x).strip().replace(",", "")
        return float(x) if x not in ("", "-", "NA") else None
    except ValueError:
        return None
