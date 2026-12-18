#!/usr/bin/env python3
"""Check every catalog URL (and API base) and record HTTP status + final URL."""
import json, os, sys, subprocess, datetime as dt
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from catalog import C
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

import re, tempfile
def title_of(path):
    try:
        s = open(path, errors="ignore").read()
        m = re.search(r"<title[^>]*>(.*?)</title>", s, re.S | re.I)
        return re.sub(r"\s+", " ", m.group(1)).strip()[:120] if m else ""
    except Exception:
        return ""

def check(url):
    tmp = tempfile.mktemp()
    jar = tempfile.mktemp()
    for method in ([],):
        r = subprocess.run(["curl", "-sS", "-L", "-o", tmp, "-c", jar, "-b", jar, "-m", "40", "-A", UA, *method,
                            "-w", "%{http_code} %{url_effective}", url], capture_output=True, text=True)
        out = (r.stdout or "000 ").split(" ", 1)
        code = int(out[0] or 0)
        if 200 <= code < 400:
            break
    return dict(url=url, status=code, final=out[1] if len(out) > 1 else "", err=r.stderr.strip()[:120], title=title_of(tmp))

urls = sorted({x["url"] for x in C})
with ThreadPoolExecutor(12) as ex:
    res = {r["url"]: r for r in ex.map(check, urls)}
now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
for x in C:
    r = res[x["url"]]
    x["link_status"] = r["status"]; x["link_checked_at"] = now; x["page_title"] = r["title"]
json.dump(dict(generated_at=now, assets=C), open(os.path.join(ROOT, "data", "catalog.json"), "w"), indent=1, ensure_ascii=False)
bad = [r for r in res.values() if not (200 <= r["status"] < 400)]
for r in sorted(res.values(), key=lambda r: r["status"]):
    print(r["status"], "|", r["title"][:70], "|", r["url"], r["err"][:60])
print(f"{len(urls)} urls, {len(bad)} not 2xx/3xx")
