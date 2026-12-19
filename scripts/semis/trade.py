#!/usr/bin/env python3
"""India's semiconductor supply-chain trade from UN Comtrade (public preview API, keyless).

semis_trade: hs6, year, flow (M/X), partner_code, partner, value_usd, net_kg, qty, qty_unit
Imports by every partner country, 2019-2025; exports by partner for the same codes.
Descriptions come from Comtrade's own HS reference file, not hand-typed.
"""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "wh"))
from common import write_parquet, RAW

HS = {  # stage -> HS6 codes
    "Chips": ["854231", "854232", "854233", "854239", "854290"],
    "Discretes & optoelectronics": ["854110", "854121", "854129", "854130", "854141", "854142", "854143", "854149", "854151", "854159", "854160", "854190"],
    "Fab equipment": ["848610", "848620", "848630", "848640", "848690", "903082", "903141"],
    "Wafers & silicon": ["381800", "280461", "280469", "284920", "250610"],
    "Gases & chemicals": ["281111", "280429", "280410", "280421", "280430", "370790", "280480", "280490"],
    "Critical metals": ["811292", "811299", "280530", "284610", "284690", "850511", "810194", "810320", "810520", "811010", "740311", "711021"],
}
UA = "PRISM-India-research/1.0"
OUT = os.path.join(RAW, "..", "sources", "semis", "comtrade")
os.makedirs(OUT, exist_ok=True)


def get(url, cache):
    p = os.path.join(OUT, cache)
    if os.path.exists(p) and os.path.getsize(p) > 50:
        return json.load(open(p))
    for i in range(5):
        r = subprocess.run(["curl", "-sS", "-m", "120", "-A", UA, url], capture_output=True, text=True)
        time.sleep(3)
        try:
            d = json.loads(r.stdout)
            if "data" in d or "results" in d:
                json.dump(d, open(p, "w")); return d
        except Exception:
            pass
        time.sleep(15 * (i + 1))
    return None


def main():
    ref = get("https://comtradeapi.un.org/files/v1/app/reference/HS.json", "HS.json")
    desc = {x["id"]: x["text"] for x in ref["results"]}
    pref = get("https://comtradeapi.un.org/files/v1/app/reference/partnerAreas.json", "partners.json")
    pname = {int(x["id"]): x["text"] for x in pref["results"]}
    codes = [c for v in HS.values() for c in v]
    stage = {c: s for s, v in HS.items() for c in v}
    rows = []
    for y in range(2019, 2026):
        for flow in ("M", "X"):
            for i in range(0, len(codes), 4):
                chunk = codes[i:i + 4]
                d = get(f"https://comtradeapi.un.org/public/v1/preview/C/A/HS?reporterCode=699&period={y}&flowCode={flow}&cmdCode={','.join(chunk)}",
                        f"{y}_{flow}_{'_'.join(chunk)}.json")
                n = len((d or {}).get("data") or [])
                if n >= 500:
                    print("WARN truncated", y, flow, chunk, flush=True)
                for x in (d or {}).get("data") or []:
                    if x.get("customsCode") not in (None, "C00") or x.get("motCode") not in (None, 0) or x.get("partner2Code") not in (None, 0):
                        continue
                    rows.append(dict(hs6=x["cmdCode"], stage=stage.get(x["cmdCode"], ""), description=desc.get(x["cmdCode"], ""), year=y, flow=flow,
                                     partner_code=x["partnerCode"], partner=pname.get(x["partnerCode"], str(x["partnerCode"])),
                                     value_usd=x.get("primaryValue"), net_kg=x.get("netWgt"), qty=x.get("qty"), qty_unit=x.get("qtyUnitAbbr")))
                print(y, flow, chunk, n, flush=True)
    write_parquet("semis_trade", "all", {k: [r[k] for r in rows] for k in rows[0]})
    print("semis_trade rows", len(rows))


if __name__ == "__main__":
    main()
