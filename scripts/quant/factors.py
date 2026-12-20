#!/usr/bin/env python3
"""Equity factor models on NSE bhavcopy data (warehouse/nse_equity), 2016 onward.

Universe each month-end: EQ-series company shares (INE ISINs; ETFs and fund units excluded) in the top 500 by average daily traded value over the prior three months,
price >= Rs 10. Prices are backward-adjusted for the splits/bonuses in warehouse/nse_ca_inferred. Because the universe is
rebuilt from each month's actual bhavcopy, delisted stocks are included while they traded (no survivorship bias); a stock
that stops trading drops out with its last available month.
Factors (equal-weight quintiles, rebalanced monthly, next-month return):
  momentum   return from t-12 to t-1 (skips the latest month)        long top quintile, short bottom
  low_vol    std of daily returns over the last 3 months             long lowest-vol quintile, short highest
  reversal   return over the latest month                            long biggest losers, short biggest winners
Gross of costs and taxes; no shorting constraints modelled. Outputs warehouse/quant_factor_returns, quant_signals_latest,
site/db/quant.json.
"""
import datetime as dt, json, math, os, statistics as st
import duckdb, pyarrow as pa, pyarrow.parquet as pq
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
con = duckdb.connect()
con.execute("set threads=8")


def build_panel():
    con.execute(f"""create or replace temp table px as select date, symbol, close, value from read_parquet('{WH}/nse_equity/*.parquet', union_by_name=true)
                    where series='EQ' and close > 0 and isin like 'INE%'""")   # company equity only; ETFs / fund units (INF ISINs) excluded
    con.execute(f"create or replace temp table ca as select symbol, date, ratio from read_parquet('{WH}/nse_ca_inferred/*.parquet')")
    # backward adjustment factor: product of ratios of events after each date
    con.execute("""create or replace temp table adj as
        select date, symbol, close, value,
               close * exp(coalesce(sum(ln(fr)) over (partition by symbol order by date desc rows between unbounded preceding and 1 preceding), 0)) ac
        from (select p.*, coalesce(c.ratio, 1) fr from px p left join ca c using (symbol, date))""")
    con.execute("""create or replace temp table d as select *, ac / lag(ac) over (partition by symbol order by date) - 1 r,
                   strftime(date, '%Y-%m') m from adj""")
    con.execute("""create or replace temp table mo as
        select symbol, m, arg_max(ac, date) ac, arg_max(close, date) close, avg(value) avg_value, stddev_samp(r) sd, count(*) n
        from d group by 1, 2""")
    con.execute("""create or replace temp table f as select *,
        lag(ac, 1) over w ac1, lag(ac, 12) over w ac12, lead(ac, 1) over w ac_next, lead(m, 1) over w m_next,
        avg(avg_value) over (partition by symbol order by m rows between 2 preceding and current row) liq3,
        sqrt(avg(sd*sd) over (partition by symbol order by m rows between 2 preceding and current row)) vol3,
        count(*) over (partition by symbol order by m rows between 12 preceding and current row) hist
        from mo window w as (partition by symbol order by m)""")


def quintile_returns(sig, asc_long):
    """asc_long: True when LOW signal values are the long leg."""
    rows = con.execute(f"""with u as (select *, row_number() over (partition by m order by liq3 desc) liq_rank from f
                                where close >= 10 and ac_next is not null and {sig} is not null and n >= 10),
                           q as (select m, m_next, symbol, ac_next / ac - 1 fwd, ntile(5) over (partition by m order by {sig}) qn from u where liq_rank <= 500)
                           select m_next, qn, avg(fwd), count(*) from q group by 1, 2 order by 1, 2""").fetchall()
    by = {}
    for m, qn, r, n in rows:
        by.setdefault(m, {})[qn] = (r, n)
    out = []
    for m in sorted(by):
        if len(by[m]) < 5:
            continue
        lo, hi = by[m][1][0], by[m][5][0]
        ls = (lo - hi) if asc_long else (hi - lo)
        out.append(dict(month=m, ls=ls, **{f"q{k}": by[m][k][0] for k in range(1, 6)}, n=sum(v[1] for v in by[m].values())))
    return out


def stats(xs):
    if len(xs) < 12:
        return {}
    mu, sd = st.mean(xs), st.stdev(xs)
    eq, peak, mdd = 1.0, 1.0, 0.0
    for x in xs:
        eq *= 1 + x; peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
    yrs = len(xs) / 12
    return dict(months=len(xs), cagr=round((eq ** (1 / yrs) - 1) * 100, 2), vol=round(sd * math.sqrt(12) * 100, 2), sharpe=round(mu / sd * math.sqrt(12), 2) if sd else None,
                max_dd=round(mdd * 100, 1), hit=round(sum(1 for x in xs if x > 0) / len(xs) * 100, 1), t=round(mu / (sd / math.sqrt(len(xs))), 2) if sd else None)


def main():
    build_panel()
    spec = {"momentum": ("ac1 / ac12 - 1", False), "low_vol": ("vol3", True), "reversal": ("ac / ac1 - 1", True)}
    res, flat = {}, []
    for k, (sig, asc) in spec.items():
        con.execute(f"create or replace temp view s_{k} as select * from f")
        q = quintile_returns(f"({sig})", asc)
        res[k] = dict(series=[[r["month"], round(r["ls"] * 100, 3), *(round(r[f"q{i}"] * 100, 3) for i in range(1, 6)), r["n"]] for r in q],
                      stats=stats([r["ls"] for r in q]), quintile_mean=[round(st.mean(r[f"q{i}"] for r in q) * 100, 3) for i in range(1, 6)])
        for r in q:
            flat.append(dict(factor=k, month=r["month"], long_short_pct=round(r["ls"] * 100, 4), **{f"q{i}_pct": round(r[f"q{i}"] * 100, 4) for i in range(1, 6)}, stocks=r["n"]))
        print(k, res[k]["stats"], flush=True)
    # equal-weight universe benchmark
    bm = con.execute("""with u as (select *, row_number() over (partition by m order by liq3 desc) lr from f where close >= 10 and ac_next is not null and n >= 10)
                        select m_next, avg(ac_next/ac - 1) from u where lr <= 500 group by 1 order by 1""").fetchall()
    res["universe_ew"] = dict(series=[[m, round(r * 100, 3)] for m, r in bm], stats=stats([r for _, r in bm]))
    # latest signals (formation at the latest complete month)
    lastm = con.execute("select max(m) from f where ac is not null").fetchall()[0][0]
    sig_rows = con.execute(f"""with u as (select *, row_number() over (partition by m order by liq3 desc) lr from f where m = '{lastm}' and close >= 10 and n >= 10)
                               select symbol, round(ac1/ac12 - 1, 4) mom, round(vol3, 5) vol, round(ac/ac1 - 1, 4) rev, round(liq3/1e7, 2) avg_value_cr from u where lr <= 500""").fetchall()
    sig = [dict(symbol=s, momentum=mo, vol_3m=v, ret_1m=r, avg_value_cr=lq, month=lastm) for s, mo, v, r, lq in sig_rows]
    os.makedirs(os.path.join(WH, "quant_factor_returns"), exist_ok=True)
    pq.write_table(pa.table({c: [r[c] for r in flat] for c in flat[0]}), os.path.join(WH, "quant_factor_returns", "all.parquet"), compression="zstd")
    os.makedirs(os.path.join(WH, "quant_signals_latest"), exist_ok=True)
    pq.write_table(pa.table({c: [r[c] for r in sig] for c in sig[0]}), os.path.join(WH, "quant_signals_latest", "all.parquet"), compression="zstd")
    top = lambda key, rev=False: [x["symbol"] for x in sorted([x for x in sig if x[key] is not None], key=lambda x: x[key], reverse=rev)[:15]]
    out = dict(as_of=dt.date.today().isoformat(), method=__doc__, factors=res, formation_month=lastm,
               latest=dict(momentum_top=top("momentum", True), momentum_bottom=top("momentum"), low_vol=top("vol_3m"), high_vol=top("vol_3m", True), reversal_long=top("ret_1m"), universe=len(sig)))
    json.dump(out, open(os.path.join(ROOT, "site", "db", "quant.json"), "w"), separators=(",", ":"))
    print("quant.json", os.path.getsize(os.path.join(ROOT, "site", "db", "quant.json")) // 1024, "KB; formation", lastm, "universe", len(sig))


if __name__ == "__main__":
    main()
