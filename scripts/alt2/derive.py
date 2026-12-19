#!/usr/bin/env python3
"""Build site/db/fundamentals.json from cga_accounts, fda_*, ct_*, sec_facts, wb_pinksheet, nasa_power."""
import datetime as dt, json, os, statistics as st
import duckdb
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
con = duckdb.connect()
T = lambda t: f"read_parquet('{WH}/{t}/*.parquet')"
ex = lambda t: os.path.isdir(os.path.join(WH, t)) and any(f.endswith(".parquet") for f in os.listdir(os.path.join(WH, t)))
# typical input-cost or revenue exposure of Indian listed sectors (industry structure, not a forecast)
EXPOSURE = {"Crude oil, Brent": "Oil marketing companies, paints, aviation, chemicals", "Coal, Australian": "Cement, power (imported coal), steel",
            "Liquefied natural gas, Japan": "City gas distributors, fertiliser, power", "Natural gas, Europe": "LNG importers (benchmark)", "Urea": "Fertiliser makers and the urea subsidy bill",
            "DAP": "Fertiliser makers and the nutrient-based subsidy bill", "Palm oil": "FMCG (soaps, foods), edible-oil refiners", "Soybean oil": "Edible-oil refiners, FMCG",
            "Sugar, world": "Sugar mills (export parity)", "Cotton, A Index": "Textiles and apparel", "Rubber, TSR20": "Tyre makers", "Aluminum": "Aluminium producers, auto and packaging users",
            "Copper": "Copper producers, cables and wires", "Iron ore, cfr spot": "Iron-ore miners, steel", "Gold": "Jewellers, gold-loan NBFCs", "Silver": "Silver refiners, solar paste",
            "Rice, Thai 5%": "Rice exporters (competing benchmark)", "Wheat, US HRW": "Flour and biscuit makers", "Tea, avg 3 auctions": "Tea plantations and packers", "Coffee, Arabica": "Coffee plantations"}


def fy_of(m):
    y, mo = int(m[:4]), int(m[5:])
    return f"FY{(y + 1) % 100:02d}" if mo >= 4 else f"FY{y % 100:02d}"


def main():
    out = dict(as_of=dt.date.today().isoformat())
    if ex("cga_accounts"):
        rows = con.execute(f"select month, fy, line, be_crore, actual_ytd_crore, source from {T('cga_accounts')} order by month").fetchall()
        last = rows[-1][0]
        # full-year actuals = March value of each FY; current FY = latest month YTD
        fy_end = {}
        for m, fy, line, be, act, src in rows:
            if m.endswith("-03") or m == last:
                fy_end[(fy, line)] = (m, be, act)
        lines = ["Food Subsidy", "Urea Subsidy", "Nutrient Based Fertilizers Subsidy", "Petroleum Subsidy", "Total Major Subsidies", "Capital Expenditure", "Fiscal Deficit",
                 "Tax Revenue (Net)", "Interest Payments", "Total Expenditure"]
        fys = sorted({fy for fy, _ in fy_end})
        cur = [r for r in rows if r[0] == last]
        prev_same = f"{int(last[:4]) - 1}{last[4:]}"
        prv = {r[2]: r for r in rows if r[0] == prev_same}
        out["cga"] = dict(last=last, fys=fys, fy_table=[[fy, line, *fy_end[(fy, line)][1:], fy_end[(fy, line)][0]] for fy in fys for line in lines if (fy, line) in fy_end],
                          current=[[r[2], r[3], r[4], round(r[4] / r[3] * 100, 1) if r[3] else None, prv.get(r[2], [None] * 5)[4], round(prv[r[2]][4] / prv[r[2]][3] * 100, 1) if r[2] in prv and prv[r[2]][3] else None] for r in cur],
                          progress=[[m, line, round(act / be * 100, 1) if be else None] for m, fy, line, be, act, src in rows if line in ("Fiscal Deficit", "Capital Expenditure", "Total Major Subsidies")],
                          source=cur[0][5] if cur else "https://cga.nic.in/")
    if ex("fda_approvals"):
        F = T("fda_approvals")
        yr = con.execute(f"""select symbol, year(date) y, count(*) filter (where app_type='ANDA' and sub_type='ORIG' and status='AP') anda_final,
                             count(*) filter (where app_type='ANDA' and sub_type='ORIG' and status='TA') anda_tentative, count(*) filter (where app_type='NDA' and sub_type='ORIG' and status='AP') nda,
                             count(*) filter (where sub_type='SUPPL' and status='AP') supplements from {F} where year(date) >= 2015 group by 1,2 order by 1,2""").fetchall()
        l12 = con.execute(f"""select symbol, count(*) filter (where app_type='ANDA' and sub_type='ORIG' and status='AP'), count(*) filter (where app_type='ANDA' and sub_type='ORIG' and status='TA'),
                              count(*) filter (where app_type='NDA' and sub_type='ORIG' and status='AP') from {F} where date > current_date - 365 group by 1 order by 2 desc""").fetchall()
        p12 = dict(con.execute(f"""select symbol, count(*) filter (where app_type='ANDA' and sub_type='ORIG' and status='AP') from {F}
                                  where date > current_date - 730 and date <= current_date - 365 group by 1""").fetchall())
        recent = con.execute(f"""select date, symbol, application, product, status from {F} where sub_type='ORIG' order by date desc limit 40""").fetchall()
        out["fda"] = dict(by_year=[list(x) for x in yr], last12=[[s, a, t, n, p12.get(s)] for s, a, t, n in l12], recent=[[str(a), b, c, d, e] for a, b, c, d, e in recent],
                          source="https://open.fda.gov/apis/drug/drugsfda/")
    if ex("fda_recalls"):
        R = T("fda_recalls")
        out["recalls"] = dict(by_symbol=[list(x) for x in con.execute(f"""select symbol, count(*) filter (where date > current_date - 730), count(*) filter (where date > current_date - 730 and classification='Class I'),
                                count(*) filter (where date > current_date - 730 and classification='Class II'), max(date)::varchar from {R} group by 1 order by 2 desc""").fetchall()],
                              recent=[[str(a), b, c, d] for a, b, c, d in con.execute(f"select date, symbol, classification, reason from {R} order by date desc limit 25").fetchall()],
                              source="https://open.fda.gov/apis/drug/enforcement/")
    if ex("ct_trials"):
        C = T("ct_trials")
        out["trials"] = dict(by_symbol=[list(x) for x in con.execute(f"""select symbol, count(*), count(*) filter (where substr(start,1,4)::int >= year(current_date) - 2),
                                count(*) filter (where phase like '%PHASE3%'), count(*) filter (where status in ('RECRUITING','ACTIVE_NOT_RECRUITING','NOT_YET_RECRUITING','ENROLLING_BY_INVITATION'))
                                from {C} where start <> '' group by 1 order by 3 desc""").fetchall()],
                             india=[list(x) for x in con.execute(f"select year, phase, trials from {T('ct_india_year')} order by year").fetchall()] if ex("ct_india_year") else [],
                             source="https://clinicaltrials.gov/data-api/api")
    if ex("sec_facts"):
        S = T("sec_facts")
        rows = con.execute(f"""select ticker, company, metric, unit, period_end, value from {S} order by ticker, period_end""").fetchall()
        tab = {}
        for t, c, m, u, pe, v in rows:
            tab.setdefault((t, c, u), {}).setdefault(pe[:4], {})[m] = v
        series = []
        for (t, c, u), years in tab.items():
            for y, mm in sorted(years.items()):
                if "revenue" in mm or "operating_cash_flow" in mm:
                    fcf = (mm.get("operating_cash_flow") - mm.get("capex")) if mm.get("operating_cash_flow") is not None and mm.get("capex") is not None else None
                    series.append([t, c, u, y, mm.get("revenue"), mm.get("operating_cash_flow"), mm.get("capex"), fcf, mm.get("net_income"), mm.get("rd_expense"), mm.get("employee_cost"),
                                   mm.get("dividends_paid"), mm.get("buybacks"), mm.get("employees")])
        out["sec"] = dict(cols=["ticker", "company", "unit", "fy_end", "revenue", "operating_cash_flow", "capex", "free_cash_flow", "net_income", "rd_expense", "employee_cost", "dividends_paid", "buybacks", "employees"],
                          rows=series, source="https://www.sec.gov/edgar/sec-api-documentation")
    if ex("wb_pinksheet"):
        P = T("wb_pinksheet")
        last = con.execute(f"select max(month) from {P}").fetchall()[0][0]
        ly = f"{int(last[:4]) - 1}{last[4:]}"
        rows = con.execute(f"""select a.commodity, a.unit, a.price, b.price, (select avg(price) from {P} c where c.commodity = a.commodity and c.month > '{int(last[:4]) - 5}{last[4:]}')
                               from {P} a left join {P} b on b.commodity = a.commodity and b.month = '{ly}' where a.month = '{last}'""").fetchall()
        out["commodities"] = dict(last=last, rows=[[c, u, round(p, 2), round(q, 2) if q else None, round((p / q - 1) * 100, 1) if q else None, round((p / f5 - 1) * 100, 1) if f5 else None, EXPOSURE.get(c, "")]
                                                   for c, u, p, q, f5 in rows],
                                  series={c: [[m, round(p, 2)] for m, p in con.execute(f"select month, price from {P} where commodity = ? and month >= '2019-01' order by month", [c]).fetchall()]
                                          for c in ("Crude oil, Brent", "Urea", "Palm oil", "Coal, Australian")},
                                  source="https://www.worldbank.org/en/research/commodity-markets")
    if ex("nasa_power"):
        W = T("nasa_power")
        yr = con.execute(f"select city, year(date) y, count(*) filter (where tmax_c >= 40), round(max(tmax_c),1), round(sum(precip_mm)) from {W} group by 1,2 order by 1,2").fetchall()
        last30 = con.execute(f"""select city, count(*) filter (where tmax_c >= 40), round(avg(tmax_c),1), round(sum(precip_mm)) from {W} where date > (select max(date) from {W}) - 30 group by 1 order by 3 desc""").fetchall()
        out["weather"] = dict(by_year=[list(x) for x in yr], last30=[list(x) for x in last30], last=str(con.execute(f"select max(date) from {W}").fetchall()[0][0]),
                              source="https://power.larc.nasa.gov/")
    json.dump(out, open(os.path.join(ROOT, "site", "db", "fundamentals.json"), "w"), separators=(",", ":"), default=str)
    print("fundamentals.json", os.path.getsize(os.path.join(ROOT, "site", "db", "fundamentals.json")) // 1024, "KB", list(out))


if __name__ == "__main__":
    main()
