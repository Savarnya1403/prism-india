#!/usr/bin/env python3
"""NFHS-6 (2023-24) key indicators for India and every State/UT fact sheet, parsed from the IIPS PDF.

nfhs6_states: geography, indicator_no, indicator, urban, rural, total, nfhs5_total, flag
Values in parentheses (based on 25-49 unweighted cases) are kept and flagged 'small_sample';
'*' (fewer than 25 cases, suppressed) and 'na' become null with the flag recorded.
"""
import os, re
import pdfplumber
from common import RAW, write_parquet

OFFICIAL = ["India", "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh", "Chhattisgarh",
            "Dadra & Nagar Haveli and Daman & Diu", "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala",
            "Ladakh", "Lakshadweep", "Madhya Pradesh", "Maharashtra", "Meghalaya", "Mizoram", "NCT of Delhi", "Nagaland", "Odisha", "Punjab", "Puducherry",
            "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal"]
TOK = r"(\(?-?[\d.]+\)?|\*|na|NA|-)"
ROW = re.compile(rf"^\s*(\d{{1,3}})\.\s*(.*?)\s+{TOK}\s+{TOK}\s+{TOK}\s+{TOK}\s*$")
NUMS = re.compile(rf"^(.*?)\s*{TOK}\s+{TOK}\s+{TOK}\s+{TOK}\s*$")


def val(t):
    if t in ("*", "na", "NA", "-"):
        return None, ("suppressed" if t == "*" else "na")
    small = t.startswith("(")
    return float(t.strip("()")), ("small_sample" if small else "")


def main():
    path = os.path.join(RAW, "nfhs6.pdf")
    out = []
    with pdfplumber.open(path) as p:
        geo = None
        for pg in p.pages:
            text = pg.extract_text() or ""
            m = re.match(r"\s*(.+?) - K\s*e\s*y\s+I\s*n\s*d\s*i\s*c\s*a\s*t\s*o\s*r\s*s", text[:150])
            if not m:
                continue
            geo = m.group(1).strip()
            # the PDF inserts stray spaces inside some state names ("J harkhand", "Tam il Nadu"); rejoin against the official list
            canon = {re.sub(r"\s+", "", x).lower(): x for x in OFFICIAL}
            geo = canon.get(re.sub(r"\s+", "", geo).lower(), geo)
            pending = None
            for line in text.splitlines()[1:]:
                r = ROW.match(line)
                if r:
                    no, label = int(r.group(1)), r.group(2)
                    vals = [r.group(k) for k in range(3, 7)]
                    pending = None
                else:
                    s = re.match(r"^\s*(\d{1,3})\.\s*(.+)$", line)
                    if s and not NUMS.match(line):
                        pending = (int(s.group(1)), s.group(2)); continue
                    n = NUMS.match(line)
                    if pending and n:
                        no, label = pending[0], (pending[1] + " " + n.group(1)).strip()
                        vals = [n.group(k) for k in range(2, 6)]
                        pending = None
                    else:
                        continue
                label = re.sub(r"\d+(,\s*\d+)*\s*\(%\)", "(%)", label).strip()
                parsed = [val(v) for v in vals]
                flags = ",".join(sorted({fl for _, fl in parsed if fl}))
                out.append(dict(geography=geo, indicator_no=no, indicator=label, urban=parsed[0][0], rural=parsed[1][0], total=parsed[2][0], nfhs5_total=parsed[3][0], flag=flags))
    # de-duplicate (geo, indicator_no)
    seen, rows = set(), []
    for r in out:
        k = (r["geography"], r["indicator_no"])
        if k not in seen and 1 <= r["indicator_no"] <= 110:
            seen.add(k); rows.append(r)
    write_parquet("nfhs6_states", "all", {k: [r[k] for r in rows] for k in ("geography", "indicator_no", "indicator", "urban", "rural", "total", "nfhs5_total", "flag")})
    import collections
    c = collections.Counter(r["geography"] for r in rows)
    print("nfhs6 rows", len(rows), "geographies", len(c), "min per geo", min(c.values()), "max", max(c.values()))


if __name__ == "__main__":
    main()
