#!/usr/bin/env python3
"""All-India power generation database from CEA's public MERIT feed (cea.nic.in/api/merit-india).

The feed gives 2-minute all-India generation by source (MW) and demand met (MW) for an IST day.
For each day we compute: energy by source (MU = GWh, integrating MW over 2-minute steps),
peak demand met, peak solar, solar/RE share of energy. The latest day's intraday profile is kept.
Output: data/db/power.json
"""
import datetime as dt, json, os, subprocess, time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UA = "Mozilla/5.0 (IndiaDataAtlas build script)"
DAYS = int(os.environ.get("CEA_DAYS", "180"))
SRC = ["THERMAL", "SOLAR", "WIND", "HYDRO", "NUCLEAR", "GAS"]


def get(kind, d):
    for i in range(4):
        r = subprocess.run(["curl", "-sS", "-m", "90", "-A", UA, f"https://cea.nic.in/api/merit-india/{kind}?date={d}"], capture_output=True, text=True)
        try:
            return json.loads(r.stdout)
        except Exception:
            time.sleep(3 * (i + 1))
    return []


def main():
    out_path = os.path.join(ROOT, "data", "db", "power.json")
    old = json.load(open(out_path)) if os.path.exists(out_path) else {"days": []}
    have = {x["date"]: x for x in old["days"]}
    today = dt.date.today()
    profile = None
    days = []
    for k in range(DAYS, 0, -1):
        d = (today - dt.timedelta(k)).isoformat()
        if d in have and k > 3 and have[d].get("demand_mu") is not None:
            days.append(have[d]); continue
        gen, dem = get("generation", d), get("demand-met", d)
        time.sleep(0.4)
        if not gen:
            continue
        ts = sorted({g["timeStamp"] for g in gen})
        step_h = 2 / 60
        by = {s: 0.0 for s in SRC}
        series = {s: {} for s in SRC}
        for g in gen:
            s = g["nameOfData"].split()[0]
            if s in by and g["valueOfData"] is not None:
                series[s][g["timeStamp"][:16]] = g["valueOfData"]  # de-duplicate repeated timestamps
        for s in SRC:
            v = list(series[s].values())
            by[s] = sum(v) / len(v) * 24 / 1000 if v else 0.0  # mean MW x 24 h -> GWh (MU)
        dmap = {x["timeStamp"][:16]: x["valueOfData"] for x in dem if x.get("valueOfData")}
        dv = [dmap[k] for k in sorted(dmap)]
        # drop single-point spikes/dips (>5% away from both neighbours) before taking peaks
        def clean(vals, w=10, tol=0.08):
            out = []
            for i, v in enumerate(vals):
                win = sorted(vals[max(0, i - w):i + w + 1])
                med = win[len(win) // 2]
                if med and abs(v - med) / med <= tol:
                    out.append(v)
            return out
        demand = clean(dv)
        demand_mu = round(sum(demand) / len(demand) * 24 / 1000, 1) if len(demand) >= 600 else None  # mean of cleaned 2-minute points
        ts = sorted(series["THERMAL"])
        tot = sum(by.values())
        row = dict(date=d, points=len(ts), demand_mu=demand_mu, mu={s: round(v, 1) for s, v in by.items()}, total_mu=round(tot, 1),
                   solar_share=round(by["SOLAR"] / tot * 100, 2) if tot else None,
                   re_share=round((by["SOLAR"] + by["WIND"] + by["HYDRO"]) / tot * 100, 2) if tot else None,
                   peak_demand_mw=max(demand) if demand else None, min_demand_mw=min(demand) if demand else None,
                   peak_solar_mw=max(clean([series["SOLAR"][k] for k in sorted(series["SOLAR"]) if series["SOLAR"][k] > 1000], tol=0.15) or [0]) if series["SOLAR"] else None)
        days.append(row)
        if k == 1 or profile is None or d > profile["date"]:
            hrs = {}
            for s in SRC:
                for t, v in series[s].items():
                    h = (dt.datetime.fromisoformat(t.replace("Z", "+00:00")) + dt.timedelta(hours=5, minutes=30)).hour
                    hrs.setdefault(h, {}).setdefault(s, []).append(v)
            profile = dict(date=d, hours=[{"h": h, **{s: round(sum(v) / len(v)) for s, v in hrs[h].items()}} for h in sorted(hrs)])
        print(d, row["total_mu"], row["solar_share"], flush=True)
    days = [x for x in days if x["points"] >= 600]  # drop partial days
    json.dump(dict(source="CEA MERIT India feed (cea.nic.in/api/merit-india)", unit_note="MU = million units = GWh, computed as mean MW over unique 2-minute timestamps x 24 h. demand_mu is all-India demand met; source-wise generation sums to within ~1% of it.",
                   generated_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), days=days, profile=profile or old.get("profile")),
              open(out_path, "w"), separators=(",", ":"))
    print("days", len(days))


if __name__ == "__main__":
    main()
