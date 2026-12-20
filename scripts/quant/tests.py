#!/usr/bin/env python3
"""Quant test battery over everything in the warehouse. Every number is computed here from warehouse tables; nothing is
typed in. Output: site/db/quant_tests.json and warehouse/quant_tests/all.parquet (one row per test).

Families
  1. Event studies (stocks): NSE announcement categories and keyword events, circuit-band hits, delivery spikes, volume
     shocks, 52-week-high breakouts, Wikipedia attention spikes. Market-adjusted return (stock minus Nifty 50), split into
     the event day (reaction) and days +1..+5 / +1..+20 measured from the event-day close (what a trader could still
     capture). Standard errors clustered by date: events are averaged per date first, then a t-stat across dates.
  2. Cross-sectional factors: monthly Spearman rank IC of each signal against next-month return in the 500 most liquid
     stocks; Newey-West t-stat (3 lags), quintile spread, Sharpe, max drawdown, sub-period ICs.
  3. Market timing: Nifty 50 forward 5- and 20-day log returns on one standardized predictor at a time; Newey-West t
     (lags = horizon), predictor-quintile means, and out-of-sample R^2 (Campbell-Thompson) from expanding-window fits
     that only use data available before each forecast.
  4. Macro (monthly), with a two-month publication lag so no figure is used before it was public.
  5. Calendar effects and volatility regimes; alt-data panels (Landsat plant heat, Tranco web rank).
Multiple testing: Benjamini-Hochberg across every p-value in the battery at q = 10%; only survivors are called findings.
All returns are gross of costs and taxes. Prices are adjusted for splits and bonuses (warehouse/nse_ca_inferred).
"""
import datetime as dt, json, math, os
import duckdb, numpy as np, pyarrow as pa, pyarrow.parquet as pq
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
WH = os.path.join(ROOT, "warehouse")
con = duckdb.connect()
con.execute("set threads=8")
START = "2012-01-01"   # NSE index archive (needed for market-adjusted returns) begins in 2012
SKIPPED = []
RESULTS = []          # flat list of every test for the BH correction and the parquet table


def T(t):
    return f"read_parquet('{WH}/{t}/*.parquet', union_by_name=true)"


def ex(t):
    d = os.path.join(WH, t)
    return os.path.isdir(d) and any(f.endswith(".parquet") for f in os.listdir(d))


# ------------------------------------------------------------------ statistics helpers
def pval(t):
    return math.erfc(abs(t) / math.sqrt(2)) if t is not None and math.isfinite(t) else None


def nw_mean(x, lags=0):
    """Mean of x with a Newey-West (Bartlett) standard error. Returns (mean, t)."""
    x = np.asarray([v for v in x if v is not None and math.isfinite(v)], dtype=float)
    n = len(x)
    if n < 8:
        return (float(x.mean()) if n else None), None
    m = x.mean(); e = x - m
    s = (e @ e) / n
    for L in range(1, min(lags, n - 1) + 1):
        s += 2 * (1 - L / (lags + 1)) * (e[L:] @ e[:-L]) / n
    se = math.sqrt(max(s, 1e-30) / n)
    return float(m), float(m / se)


def nw_slope(y, x, lags):
    """OLS y = a + b x with Newey-West SE on b. Returns (b, t, r2, n)."""
    y, x = np.asarray(y, float), np.asarray(x, float)
    ok = np.isfinite(y) & np.isfinite(x)
    y, x = y[ok], x[ok]
    n = len(y)
    if n < 30:
        return None, None, None, n
    X = np.column_stack([np.ones(n), x])
    XtXi = np.linalg.inv(X.T @ X)
    b = XtXi @ X.T @ y
    u = y - X @ b
    g = X * u[:, None]
    S = g.T @ g
    for L in range(1, lags + 1):
        w = 1 - L / (lags + 1)
        G = g[L:].T @ g[:-L]
        S += w * (G + G.T)
    V = XtXi @ S @ XtXi
    r2 = 1 - (u @ u) / ((y - y.mean()) @ (y - y.mean()))
    return float(b[1]), float(b[1] / math.sqrt(V[1, 1])), float(r2), n


def oos_r2(y, x, h, start_frac=0.4):
    """Campbell-Thompson out-of-sample R^2: forecasts at t use (x, y) pairs whose y was fully known by t (index <= t-h)."""
    y, x = np.asarray(y, float), np.asarray(x, float)
    ok = np.isfinite(y) & np.isfinite(x)
    y, x = y[ok], x[ok]
    n = len(y)
    if n < 300:
        return None
    s0 = int(n * start_frac)
    cx, cy, cxx, cxy = np.cumsum(x), np.cumsum(y), np.cumsum(x * x), np.cumsum(x * y)
    num = den = 0.0
    for t in range(s0, n):
        k = t - h          # pairs 0..k are known at t
        if k < 100:
            continue
        m = k + 1
        mx, my = cx[k] / m, cy[k] / m
        vx = cxx[k] / m - mx * mx
        b = (cxy[k] / m - mx * my) / vx if vx > 0 else 0.0
        f = my + b * (x[t] - mx)
        num += (y[t] - f) ** 2; den += (y[t] - my) ** 2
    return float(1 - num / den) if den > 0 else None


def spearman(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 20:
        return None
    ra = np.argsort(np.argsort(a[ok])); rb = np.argsort(np.argsort(b[ok]))
    return float(np.corrcoef(ra, rb)[0, 1])


def add(family, test, metric, value, t, n, **kw):
    RESULTS.append(dict(family=family, test=test, metric=metric, value=None if value is None else round(float(value), 6),
                        t=None if t is None else round(float(t), 3), p=pval(t), n=int(n or 0), **kw))


# ------------------------------------------------------------------ daily stock panel
SPECIAL = {"s&p cnx nifty": "Nifty 50", "cnx nifty": "Nifty 50", "cnx nifty junior": "Nifty Next 50", "cnx finance": "Nifty Financial Services",
           "cnx consumption": "Nifty India Consumption", "cnx service sector": "Nifty Services Sector", "cnx midcap": "NIFTY Midcap 100",
           "cnx smallcap": "NIFTY Smallcap 100", "india vix": "India VIX"}


def index_canon():
    """One series per index across NSE's renames (S&P CNX / CNX -> Nifty, 2013-2015). Continuity is checked: a canonical
    series whose return across a rename exceeds 10% is reported, so a wrong mapping cannot pass silently."""
    names = [r[0] for r in con.execute(f"select distinct index from {T('nse_indices')}").fetchall()]
    canon = {}
    for nm in names:
        l = nm.lower().strip()
        c = SPECIAL.get(l) or (("Nifty " + nm.split(" ", 2)[-1]) if l.startswith("s&p cnx ") else ("Nifty " + nm[4:]) if l.startswith("cnx ") else nm)
        canon[nm] = c
    con.execute("create or replace temp table ixmap (raw varchar, canon varchar)")
    con.executemany("insert into ixmap values (?, ?)", list(canon.items()))
    con.execute(f"""create or replace temp table ixc as select date, canon as index, open, high, low, close from (
        select i.*, m.canon, row_number() over (partition by lower(m.canon), i.date order by (lower(i.index) = lower(m.canon)) desc) rn
        from {T('nse_indices')} i join ixmap m on m.raw = i.index where i.close > 0) where rn = 1""")
    # series breaks: no Nifty equity index has moved 20% in a day (the worst real day, 23 Mar 2020, was -13%), so a larger
    # one-day move marks a base change or a mis-stitched rename; keep each series only after its last break (VIX exempt)
    brk = con.execute("""with x as (select index, date, close / lag(close) over (partition by lower(index) order by date) - 1 r from ixc)
                         select index, max(date) from x where abs(r) > 0.20 and lower(index) <> 'india vix' group by 1""").fetchall()
    for ix_, d_ in brk:
        con.execute("delete from ixc where index = ? and date < ?", [ix_, d_])
    print("index series truncated at breaks:", len(brk), [(b[0], str(b[1])) for b in brk if b[0] in SECTORS or b[0].lower().startswith(("nifty 50", "nifty smallcap", "nifty midcap"))], flush=True)
    jumps = con.execute("""with x as (select index, date, close / lag(close) over (partition by lower(index) order by date) - 1 r from ixc)
                           select index, date, round(r * 100, 1) from x where abs(r) > 0.10 and date < '2020-03-01' or abs(r) > 0.25 order by abs(r) desc limit 15""").fetchall()
    print("index renames mapped", sum(1 for k, v in canon.items() if k != v), "large one-day moves:", jumps, flush=True)


def panel():
    index_canon()
    con.execute(f"""create or replace temp table px as select date, symbol, close, value from {T('nse_equity')}
                    where series='EQ' and close > 0 and date >= '{START}' and isin like 'INE%'""")   # INE = company equity; excludes ETFs and fund units (INF)
    con.execute(f"create or replace temp table ca as select symbol, date, ratio from {T('nse_ca_inferred')}")
    con.execute("""create or replace temp table adj as
        select date, symbol, close, value,
               close * exp(coalesce(sum(ln(fr)) over (partition by symbol order by date desc rows between unbounded preceding and 1 preceding), 0)) ac
        from (select p.*, coalesce(c.ratio, 1) fr from px p left join ca c using (symbol, date))""")
    con.execute(f"""create or replace temp table mkt as select date, close / lag(close) over (order by date) - 1 mr
                    from ixc where index = 'Nifty 50' and date >= '{START}'""")
    con.execute("""create or replace temp table p0 as
        select a.date, a.symbol, a.close, a.value, a.ac,
               ln(a.ac / lag(a.ac) over w) lr,
               avg(a.value) over (partition by a.symbol order by a.date rows between 20 preceding and 1 preceding) liq20,
               max(a.ac) over (partition by a.symbol order by a.date rows between 250 preceding and 1 preceding) hi250,
               min(a.ac) over (partition by a.symbol order by a.date rows between 250 preceding and 1 preceding) lo250,
               count(*) over (partition by a.symbol order by a.date rows between 250 preceding and 1 preceding) h250,
               row_number() over w k
        from adj a window w as (partition by a.symbol order by a.date)""")
    con.execute("""create or replace temp table p as
        select p0.*, m.mr, least(greatest(lr - ln(1 + m.mr), -0.5), 0.5) ar
        from p0 join mkt m using (date) where lr is not null""")
    con.execute("create or replace temp table p as select *, sum(ar) over (partition by symbol order by k) cs from p")
    con.execute("""create or replace temp table pe as select date, symbol, k, close, value, liq20, ar, cs, hi250, lo250, h250, ac, lr,
        lead(cs, 1) over w - cs c1, lead(cs, 5) over w - cs c5, lead(cs, 20) over w - cs c20, lead(cs, 60) over w - cs c60
        from p window w as (partition by symbol order by k)""")
    print("panel rows", con.execute("select count(*) from pe").fetchone()[0], flush=True)


ELIG = "pe.liq20 >= 5e7 and pe.close >= 20"     # Rs 5 crore average daily value over the prior month, price >= Rs 20


def event_study(name, kind, ev_sql, note=""):
    """ev_sql returns (symbol, date). Dedupe: first event of this kind per symbol within 20 calendar days."""
    con.execute(f"""create or replace temp table ev as
        with e as (select distinct symbol, date from ({ev_sql})),
             d as (select *, lag(date) over (partition by symbol order by date) pd from e)
        select symbol, date from d where pd is null or date - pd > 20""")
    rows = con.execute(f"""select pe.date, pe.ar, pe.c1, pe.c5, pe.c20, pe.c60 from ev join pe using (symbol, date)
                           where {ELIG} and pe.c20 is not null""").fetchall()
    if len(rows) < 30:
        print("skip", name, len(rows)); return None
    by, by60 = {}, {}
    for d, a0, a1, a5, a20, a60 in rows:
        by.setdefault(d, []).append((a0, a1, a5, a20))
        if a60 is not None:
            by60.setdefault(d, []).append((a60, a60 - a1))
    # add days +2..+5 and +2..+20 (from the close of the day AFTER the event): the conservative tradable window when the
    # filing time is unknown (an after-hours filing moves the price only on day +1)
    by = {d: [(a0, a1, a5, a20, a5 - a1, a20 - a1) for a0, a1, a5, a20 in v] for d, v in by.items()}
    dm = np.array([np.mean(np.array(v), axis=0) for _, v in sorted(by.items())])
    arr = np.array([x for v in by.values() for x in v], float)
    out = dict(name=name, kind=kind, note=note, n=len(rows), dates=len(by), first=str(min(by)), last=str(max(by)))
    info = kind.startswith("announcement") or kind == "attention"   # information events (timing unknown) vs price-defined ones
    tradable = ("x5", "x20") if info else ("d5", "d20")
    out["tradable"] = list(tradable)
    for i, w in enumerate(["d0", "d1", "d5", "d20", "x5", "x20"]):
        m, t = nw_mean(dm[:, i], 0)
        out[w] = round(m * 100, 3); out[w + "_t"] = None if t is None else round(t, 2)
        out[w + "_hit"] = round(float((arr[:, i] > 0).mean()) * 100, 1)
        out[w + "_med"] = round(float(np.median(arr[:, i])) * 100, 3)
        # only tradable windows enter the multiple-testing pool: a price-defined event's day-0 move is true by construction,
        # and an announcement's day-0/day-1 move may happen before a trader could act
        if w in tradable:
            lab = {"d5": "drift days 1-5 %", "d20": "drift days 1-20 %", "x5": "drift days 2-5 %", "x20": "drift days 2-20 %"}[w]
            add("event", name, lab, m * 100, t, len(rows), kind=kind)
    # average cumulative abnormal return path, day -5 .. +20, relative to the close of day -1
    path = con.execute(f"""select q.k - pe.k off, avg(q.cs - pe.cs + pe.ar) from ev join pe using (symbol, date) join p q on q.symbol = pe.symbol and q.k between pe.k - 5 and pe.k + 20
                           where {ELIG} and pe.c20 is not null group by 1 order by 1""").fetchall()
    base = dict(path).get(-1, 0) if False else None
    out["path"] = [[int(o), round(v * 100, 3)] for o, v in path]
    d60 = [np.mean(np.array(v), axis=0) for _, v in sorted(by60.items())]
    if len(d60) >= 20:
        d60 = np.array(d60); col = 1 if info else 0
        m60, t60 = nw_mean(d60[:, col], 0)
        out["d60x"] = round(m60 * 100, 3); out["d60x_t"] = None if t60 is None else round(t60, 2); out["n60"] = int(sum(len(v) for v in by60.values()))
        add("event", name, "drift to day 60 %", m60 * 100, t60, out["n60"], kind=kind)
    print("event", name, out["n"], out["d0"], tradable, out[tradable[0]], out[tradable[0] + "_t"], out[tradable[1]], out[tradable[1] + "_t"], flush=True)
    return out


def events():
    res = []
    A = T("nse_announcements")
    cats = [("Bagging/Receiving of orders/contracts", "Order win"), ("Acquisition", "Acquisition"), ("Credit Rating", "Credit rating (any)"),
            ("Resignation", "Resignation (any)"), ("Change in Auditors", "Change in auditors"), ("Corporate Insolvency Resolution Process", "Insolvency (CIRP) update"),
            ("Dividend", "Dividend"), ("Investor Presentation", "Investor presentation"), ("Analysts/Institutional Investor Meet/Con. Call Updates", "Analyst / investor meet"),
            ("Allotment of Securities", "Allotment of securities"), ("Disclosure under SEBI Takeover Regulations", "Takeover-code disclosure"),
            ("Change in Management", "Change in management"), ("Action(s) taken or orders passed", "Regulatory action / order"),
            ("Clarification - Financial Results", "Exchange clarification sought"), ("Press Release", "Press release"), ("ESOP/ESOS/ESPS", "ESOP grant")]
    for c, label in cats:
        r = event_study(label, "announcement", f"select symbol, date from {A} where category = '{c.replace(chr(39), chr(39)*2)}'")
        if r: res.append(r)
    kw = [("CFO resignation", "category in ('Resignation','Cessation','Change in Management') and regexp_matches(lower(text), 'chief financial officer|\\bcfo\\b')"),
          ("Auditor resignation", "category in ('Change in Auditors','Resignation') and regexp_matches(lower(text), 'auditor') and regexp_matches(lower(text), 'resign')"),
          ("Credit rating upgrade", "category = 'Credit Rating' and regexp_matches(lower(text), 'upgrad')"),
          ("Credit rating downgrade", "category = 'Credit Rating' and regexp_matches(lower(text), 'downgrad')"),
          ("Buyback start (first filing)", "regexp_matches(lower(text), 'buy-?back') and category <> 'Daily Buy-Back of equity shares'"),
          ("Bonus issue", "regexp_matches(lower(text), 'bonus issue|issue of bonus')"),
          ("Stock split", "regexp_matches(lower(text), 'sub-?division|stock split|split of')"),
          ("Fund raise (QIP / preferential)", "regexp_matches(lower(text), 'qualified institutions placement|\\bqip\\b|preferential issue|preferential allotment')"),
          ("Share pledge / encumbrance", "regexp_matches(lower(text), 'pledge|encumbrance')"),
          ("GST / tax demand order", "regexp_matches(lower(text), 'demand order|show cause|tax demand|penalty')"),
          ("Default / delay in payment", "regexp_matches(lower(text), 'default|delay in payment|non-payment')")]
    for label, cond in kw:
        r = event_study(label, "announcement text", f"select symbol, date from {A} where {cond}")
        if r: res.append(r)
    B = T("nse_band_hits")
    for b, label in (("H", "Upper circuit hit"), ("L", "Lower circuit hit")):
        r = event_study(label, "price", f"select symbol, date from {B} where band = '{b}' and series = 'EQ'")
        if r: res.append(r)
    # price-derived events from the panel itself
    r = event_study("52-week-high breakout", "price", "select symbol, date from pe where h250 >= 240 and ac > hi250")
    if r: res.append(r)
    con.execute("""create or replace temp table vs as select symbol, date, lr, value / nullif(liq20, 0) vx from pe""")
    for label, cond in (("Volume shock, price up (>5x value, >+3%)", "vx > 5 and lr > 0.03"), ("Volume shock, price down (>5x value, <-3%)", "vx > 5 and lr < -0.03")):
        r = event_study(label, "volume", f"select symbol, date from vs where {cond}")
        if r: res.append(r)
    if ex("nse_delivery"):
        D = T("nse_delivery")
        con.execute(f"""create or replace temp table dl as select symbol, date, delivery_pct dp, traded_qty q,
                avg(delivery_pct) over w mdp, stddev_samp(delivery_pct) over w sdp, avg(traded_qty) over w mq
                from {D} where series = 'EQ' and date >= '{START}' window w as (partition by symbol order by date rows between 60 preceding and 1 preceding)""")
        con.execute("create or replace temp table dl2 as select dl.symbol, dl.date, dl.dp, dl.mdp, dl.sdp, dl.q, dl.mq, pe.lr from dl join pe using (symbol, date)")
        for label, cond in (("Delivery spike, price up", "dp > mdp + 2 * sdp and q > 2 * mq and lr > 0"), ("Delivery spike, price down", "dp > mdp + 2 * sdp and q > 2 * mq and lr < 0")):
            r = event_study(label, "delivery", f"select symbol, date from dl2 where {cond}")
            if r: res.append(r)
    if ex("wiki_views_hist"):
        con.execute(f"""create or replace temp table wv as select symbol, date, views,
                avg(views) over (partition by symbol order by date rows between 60 preceding and 1 preceding) mv from {T('wiki_views_hist')}""")
        span = con.execute("select min(date), count(distinct symbol) from wv").fetchone()
        r = event_study("Wikipedia attention spike (>4x 60-day average)", "attention", "select symbol, date from wv where mv >= 50 and views > 4 * mv",
                        note=f"English Wikipedia page views from {span[0]:%b %Y}, {span[1]} companies")
        if r: res.append(r)
    elif ex("wiki_views") and ex("wiki_map"):
        con.execute(f"""create or replace temp table wv as select m.symbol, v.date, v.views,
                avg(v.views) over (partition by m.symbol order by v.date rows between 60 preceding and 1 preceding) mv
                from {T('wiki_views')} v join (select distinct isin, nse_symbol symbol from {T('wiki_map')}) m using (isin)""")
        r = event_study("Wikipedia attention spike (>4x 60-day average)", "attention", "select symbol, date from wv where mv >= 50 and views > 4 * mv",
                        note="Wikipedia page views exist from Dec 2024 only")
        if r: res.append(r)
    return res


# ------------------------------------------------------------------ cross-sectional factors
def cross_section():
    con.execute("""create or replace temp table mo as
        select symbol, strftime(date, '%Y-%m') m, arg_max(ac, date) ac, arg_max(close, date) close, avg(value) av,
               stddev_samp(lr) sd, count(*) n, max(date) d, arg_max(hi250, date) hi250, arg_max(h250, date) h250
        from pe group by 1, 2""")
    extra = ""
    if ex("nse_mcap"):
        con.execute(f"""create or replace temp table mc as select symbol, strftime(date, '%Y-%m') m, arg_max(mcap_cr, date) mcap
                        from {T('nse_mcap')} where series = 'EQ' and mcap_cr > 0 group by 1, 2""")
    else:
        con.execute("create or replace temp table mc as select null symbol, null m, null mcap where false")
    if ex("nse_delivery"):
        con.execute(f"""create or replace temp table dm as select symbol, strftime(date, '%Y-%m') m, sum(deliverable_qty) / nullif(sum(traded_qty), 0) dp
                        from {T('nse_delivery')} where series = 'EQ' group by 1, 2""")
    con.execute(f"""create or replace temp table bh as select symbol, strftime(date, '%Y-%m') m, sum((band = 'H')::int) - sum((band = 'L')::int) netc, count(*) nc
                    from {T('nse_band_hits')} where series = 'EQ' group by 1, 2""")
    con.execute(f"""create or replace temp table an as select symbol, strftime(date, '%Y-%m') m, count(*) na from {T('nse_announcements')}
                    where category not in ('Declaration of NAV', 'Copy of Newspaper Publication', 'Loss of Share Certificates', 'Trading Window',
                    'Certificate under SEBI (Depositories and Participants) Regulations, 2018') group by 1, 2""")
    con.execute("""create or replace temp table f as select mo.*, mc.mcap, dm.dp, coalesce(bh.netc, 0) netc, coalesce(an.na, 0) na,
        lag(ac, 1) over w ac1, lag(ac, 3) over w ac3, lag(ac, 12) over w ac12, lead(ac, 1) over w acn, lead(ac, 3) over w acn3, lead(m, 1) over w mn,
        avg(av) over (partition by symbol order by m rows between 2 preceding and current row) liq3,
        sqrt(avg(sd * sd) over (partition by symbol order by m rows between 2 preceding and current row)) vol3,
        avg(dm.dp) over (partition by symbol order by m rows between 2 preceding and current row) dp3,
        avg(dm.dp) over (partition by symbol order by m rows between 8 preceding and 3 preceding) dp6,
        avg(coalesce(an.na, 0)) over (partition by symbol order by m rows between 11 preceding and 1 preceding) na12
        from mo left join mc using (symbol, m) left join dm using (symbol, m) left join bh using (symbol, m) left join an using (symbol, m)
        window w as (partition by symbol order by m)""")
    con.execute("""create or replace temp table u as select *, acn / ac - 1 fwd, acn3 / ac - 1 fwd3 from
        (select *, row_number() over (partition by m order by liq3 desc) lr_ from f where close >= 10 and n >= 10 and acn is not null) where lr_ <= 500""")
    SIG = {   # signal expression, sign (+1: high value expected to outperform), description
        "Momentum 12-1": ("ac1 / ac12 - 1", 1, "Return from 12 months to 1 month ago"),
        "Short-term reversal": ("ac / ac1 - 1", -1, "Last month's return (losers expected to bounce)"),
        "Low volatility": ("vol3", -1, "3-month daily return volatility (low expected to outperform)"),
        "Size (small minus big)": ("ln(mcap)", -1, "Log market capitalisation at month end"),
        "52-week-high proximity": ("case when h250 >= 240 then ac / hi250 end", 1, "Price relative to the prior 52-week high"),
        "Delivery share (3m)": ("dp3", 1, "Deliverable / traded quantity, 3-month average"),
        "Delivery share change": ("dp3 - dp6", 1, "3-month delivery share minus the 6 months before"),
        "Turnover (liquidity)": ("liq3 / nullif(mcap, 0)", -1, "Traded value / market cap (low turnover expected to outperform)"),
        "Net circuit hits": ("netc", -1, "Upper minus lower circuit hits last month (contrarian)"),
        "Announcement intensity": ("na - na12", 1, "Corporate filings last month minus the 12-month average"),
        "Medium-term momentum 3m": ("ac / ac3 - 1", 1, "Return over the last 3 months"),
    }
    out = []
    for name, (expr, sign, desc) in SIG.items():
        rows = con.execute(f"select m, mn, {expr} s, fwd, fwd3, lr_ from u where {expr} is not null order by m").fetchall()
        by = {}
        for m, mn, s, r1, r3, lq in rows:
            by.setdefault((m, mn), []).append((s, r1, r3, lq))
        ic_l, ic_s = [], []
        ics, ics3, spreads, months, qmeans = [], [], [], [], []
        for (m, mn), v in sorted(by.items()):
            if len(v) < 100:
                continue
            a = np.array(v, dtype=float)
            ic = spearman(a[:, 0], a[:, 1])
            big = a[:, 3] <= 100
            if big.sum() >= 50:
                v_ = spearman(a[big, 0], a[big, 1]); w_ = spearman(a[~big, 0], a[~big, 1])
                if v_ is not None: ic_l.append(sign * v_)
                if w_ is not None: ic_s.append(sign * w_)
            if ic is None:
                continue
            ics.append(sign * ic); months.append(mn)
            ic3 = spearman(a[:, 0], a[:, 2]) if np.isfinite(a[:, 2]).sum() > 100 else None
            if ic3 is not None:
                ics3.append(sign * ic3)
            # quintiles by rank (ties broken at random, fixed seed) so discrete signals still fill five buckets
            rk = np.lexsort((np.random.default_rng(len(a)).random(len(a)), a[:, 0]))
            b = np.empty(len(a), int); b[rk] = np.arange(len(a)) * 5 // len(a)
            qm = [float(np.nanmean(a[b == i, 1])) for i in range(5)]
            qmeans.append(qm)
            spreads.append(sign * (qm[4] - qm[0]))
        if len(ics) < 24:
            continue
        mic, tic = nw_mean(ics, 3)
        mic3, tic3 = nw_mean(ics3, 6) if len(ics3) > 24 else (None, None)
        sp = np.array(spreads)
        eq = np.cumprod(1 + sp)
        dd = float((eq / np.maximum.accumulate(eq) - 1).min())
        half = len(ics) // 2
        first = [i for i, mm in zip(ics, months) if mm <= "2020-12"]; second = [i for i, mm in zip(ics, months) if mm > "2020-12"]
        msp, tsp = nw_mean(sp, 3)
        r = dict(name=name, desc=desc, sign=sign, months=len(ics), first=months[0], last=months[-1], ic=round(mic, 4), ic_t=round(tic, 2), icir=round(mic / np.std(ics) * math.sqrt(12), 2),
                 ic_pos=round(float(np.mean(np.array(ics) > 0)) * 100, 1), ic3=None if mic3 is None else round(mic3, 4), ic3_t=None if tic3 is None else round(tic3, 2),
                 spread_m=round(msp * 100, 3), spread_t=round(tsp, 2), spread_ann=round(((1 + sp).prod() ** (12 / len(sp)) - 1) * 100, 2),
                 sharpe=round(float(sp.mean() / sp.std() * math.sqrt(12)), 2), maxdd=round(dd * 100, 1),
                 ic_2016_20=round(float(np.mean(first)), 4) if first else None, ic_2021_on=round(float(np.mean(second)), 4) if second else None,
                 quintiles=[round(x * 100, 3) for x in np.nanmean(np.array(qmeans), axis=0)],
                 cum=[[mm, round(float(e), 4)] for mm, e in zip(months, eq)],
                 ic_large=round(float(np.mean(ic_l)), 4) if ic_l else None, ic_large_t=nw_mean(ic_l, 3)[1] if len(ic_l) > 24 else None,
                 ic_rest=round(float(np.mean(ic_s)), 4) if ic_s else None, ic_rest_t=nw_mean(ic_s, 3)[1] if len(ic_s) > 24 else None,
                 sp=[[mm, round(float(x), 5)] for mm, x in zip(months, sp)], ics=[[mm, round(float(x), 4)] for mm, x in zip(months, ics)], expr=expr)
        if r["ic_large_t"] is not None:
            add("factor", name + " (top 100 by liquidity)", "rank IC (1m)", r["ic_large"], r["ic_large_t"], len(ic_l))
            add("factor", name + " (stocks 101-500)", "rank IC (1m)", r["ic_rest"], r["ic_rest_t"], len(ic_s))
        add("factor", name, "rank IC (1m)", mic, tic, len(ics))
        add("factor", name, "Q5-Q1 spread %/month", msp * 100, tsp, len(ics))
        out.append(r)
        print("factor", name, r["ic"], r["ic_t"], r["spread_ann"], r["sharpe"], flush=True)
    # factor behaviour by volatility regime at formation (India VIX month-end tercile)
    vix = dict(con.execute(f"select strftime(date, '%Y-%m'), arg_max(close, date) from ixc where index = 'India VIX' group by 1").fetchall())
    for r in out:
        rows = [(m, s) for (m, s) in zip([c[0] for c in r["cum"]], np.diff(np.r_[1.0, [c[1] for c in r["cum"]]]) / np.r_[1.0, [c[1] for c in r["cum"]]][:-1])]
        prev = {}
        for (mm, _) in rows:
            y, mo_ = int(mm[:4]), int(mm[5:])
            pm = f"{y - (mo_ == 1)}-{(mo_ - 2) % 12 + 1:02d}"
            prev[mm] = vix.get(pm)
        vals = [v for v in prev.values() if v]
        if len(vals) < 30:
            continue
        lo, hi = np.quantile(vals, [1 / 3, 2 / 3])
        g = {"Low VIX": [], "Mid VIX": [], "High VIX": []}
        for mm, s in rows:
            v = prev.get(mm)
            if v is None:
                continue
            g["Low VIX" if v <= lo else "High VIX" if v > hi else "Mid VIX"].append(s)
        r["by_vix"] = {k: [round(float(np.mean(x)) * 100, 3) if x else None, len(x)] for k, x in g.items()}
        r["vix_cuts"] = [round(float(lo), 1), round(float(hi), 1)]
    return out, SIG


# ------------------------------------------------------------------ market timing (daily)
def market_timing():
    con.execute(f"""create or replace temp table nf as select date, close, ln(close / lag(close) over (order by date)) r from ixc
                    where index = 'Nifty 50' and date >= '{START}' order by date""")
    nf = con.execute("select date, close, r from nf order by date").fetchall()
    dates = [r[0] for r in nf]; idx = {d: i for i, d in enumerate(dates)}
    r = np.array([x[2] if x[2] is not None else np.nan for x in nf], float)
    cr = np.nancumsum(np.nan_to_num(r))
    def fwd(h):
        o = np.full(len(r), np.nan)
        o[:-h] = cr[h:] - cr[:-h]
        return o
    F = {5: fwd(5), 20: fwd(20)}
    P = {}
    def put(name, rows, desc, src):
        a = np.full(len(dates), np.nan)
        for d, v in rows:
            if d in idx and v is not None:
                a[idx[d]] = v
        # carry the last value across non-publishing days (max 3)
        last, age = np.nan, 99
        for i in range(len(a)):
            if np.isfinite(a[i]):
                last, age = a[i], 0
            else:
                age += 1
                if age <= 3:
                    a[i] = last
        P[name] = (a, desc, src)
    put("India VIX level", con.execute(f"select date, close from ixc where index = 'India VIX'").fetchall(), "India VIX close", "NSE")
    vix = P["India VIX level"][0]
    put("India VIX 5-day change", [(d, vix[i] - vix[i - 5]) for i, d in enumerate(dates) if i >= 5], "VIX minus VIX 5 days earlier", "NSE")
    put("Nifty past 20-day return", [(d, cr[i] - cr[i - 20]) for i, d in enumerate(dates) if i >= 20], "Time-series momentum", "NSE")
    put("Nifty past 5-day return", [(d, cr[i] - cr[i - 5]) for i, d in enumerate(dates) if i >= 5], "Short-term reversal", "NSE")
    if ex("nse_poi"):
        q = con.execute(f"select date, participant, fut_idx_long / nullif(fut_idx_long + fut_idx_short, 0) from {T('nse_poi')} order by date").fetchall()
        for part, lab in (("FII", "FII index-futures long share"), ("Client", "Retail (client) index-futures long share"), ("Pro", "Proprietary index-futures long share")):
            rows = [(d, v) for d, p_, v in q if p_ == part]
            put(lab, rows, f"{part} long / (long + short) index-futures OI", "NSE participant OI")
            s = P[lab][0]
            put(lab + ", 5-day change", [(d, s[i] - s[i - 5]) for i, d in enumerate(dates) if i >= 5], "change over 5 days", "NSE participant OI")
    if ex("nse_fii_stats"):
        q = con.execute(f"select date, buy_value_cr - sell_value_cr from {T('nse_fii_stats')} where product = 'Index Futures' order by date").fetchall()
        d_ = dict(q)
        put("FII index-futures net buying, 5-day sum", [(d, sum(d_.get(dates[j], 0) or 0 for j in range(i - 4, i + 1))) for i, d in enumerate(dates) if i >= 4 and d in d_],
            "FII buy minus sell value, Rs crore", "NSE FII statistics")
    # PCR from the F&O bhavcopy
    q = con.execute(f"""select date, sum(case when option_type = 'PE' then oi end) / nullif(sum(case when option_type = 'CE' then oi end), 0)
                        from {T('nse_fo')} where symbol = 'NIFTY' and option_type in ('PE', 'CE') and date >= '{START}' group by 1""").fetchall()
    put("Nifty put-call OI ratio", q, "Put OI / call OI, all Nifty options", "NSE F&O bhavcopy")
    # breadth and market delivery from the stock panel
    q = con.execute("""select date, avg((lr > 0)::int), sum(case when h250 >= 240 and ac > hi250 then 1 else 0 end) from pe where liq20 >= 5e7 group by 1""").fetchall()
    put("Advancers share (liquid stocks)", [(d, a) for d, a, _ in q], "Share of liquid stocks up on the day", "NSE")
    adv = P["Advancers share (liquid stocks)"][0]
    put("Advancers share, 10-day mean", [(d, np.nanmean(adv[i - 9:i + 1])) for i, d in enumerate(dates) if i >= 9], "breadth thrust", "NSE")
    put("New 52-week highs (count)", [(d, n_) for d, _, n_ in q], "Liquid stocks closing above their prior 52-week high", "NSE")
    q = con.execute("""with ma as (select date, symbol, ac, avg(ac) over (partition by symbol order by date rows between 199 preceding and current row) m200,
                       count(*) over (partition by symbol order by date rows between 199 preceding and current row) c from pe where liq20 >= 5e7)
                       select date, avg((ac > m200)::int) from ma where c = 200 group by 1""").fetchall()
    put("Share of stocks above 200-day average", q, "breadth", "NSE")
    if ex("nse_delivery"):
        q = con.execute(f"select date, sum(deliverable_qty) / nullif(sum(traded_qty), 0) from {T('nse_delivery')} where series = 'EQ' group by 1").fetchall()
        put("Market delivery share", q, "Deliverable / traded quantity, all EQ", "NSE MTO")
    q = con.execute(f"select date, sum((band = 'H')::int) - sum((band = 'L')::int) from {T('nse_band_hits')} where series = 'EQ' group by 1").fetchall()
    put("Net circuit hits (upper minus lower)", q, "daily", "NSE PR bundle")
    rv20 = np.full(len(dates), np.nan)
    for i in range(20, len(dates)):
        rv20[i] = math.sqrt(np.nansum(r[i - 19:i + 1] ** 2) * 252 / 20) * 100
    put("Implied minus trailing realised vol (VIX - RV20)", [(d, vix[i] - rv20[i]) for i, d in enumerate(dates) if np.isfinite(vix[i]) and np.isfinite(rv20[i])], "ex-ante volatility risk premium", "NSE")
    if ex("events_daily"):
        q = con.execute(f"select date, protests + strikes + blockades, tone_mean from {T('events_daily')} order by date").fetchall()
        d_ = {d: (a, b) for d, a, b in q}
        rows = []
        for i, d in enumerate(dates):
            win = [d_.get(dates[j], (None, None))[0] for j in range(max(0, i - 19), i + 1)]
            win = [w for w in win if w is not None]
            if len(win) >= 15:
                rows.append((d, float(np.mean(win))))
        put("Protests + strikes + blockades, 20-day mean", rows, "GDELT India event counts", "GDELT")
        put("News tone (GDELT India)", [(d, b) for d, (a, b) in d_.items()], "average tone of India events", "GDELT")
    if ex("portwatch_chokepoints"):
        q = con.execute(f"""select cast(date as date), avg(n_total) over (order by date rows between 29 preceding and current row) from {T('portwatch_chokepoints')}
                            where portname = 'Strait of Hormuz' order by date""").fetchall() if "portname" in [c[0] for c in con.execute(f"describe select * from {T('portwatch_chokepoints')}").fetchall()] else []
        if q:
            put("Hormuz transits, 30-day mean", q, "IMF PortWatch daily transits", "IMF PortWatch")
    out = []
    for name, (x, desc, src) in P.items():
        if np.isfinite(x).sum() < 300:
            continue
        mu, sd = np.nanmean(x), np.nanstd(x)
        z = (x - mu) / sd
        rec = dict(name=name, desc=desc, source=src, n=int(np.isfinite(x).sum()), first=str(dates[int(np.argmax(np.isfinite(x)))]))
        for h in (5, 20):
            b, t, r2, n = nw_slope(F[h], z, h)
            if b is None:
                continue
            rec[f"b{h}"] = round(b * 1e4, 1); rec[f"t{h}"] = round(t, 2); rec[f"r2_{h}"] = round(r2 * 100, 2)
            o = oos_r2(F[h], z, h)
            rec[f"oos{h}"] = None if o is None else round(o * 100, 2)
            cov = np.array([not (dt.date(2020, 2, 1) <= d <= dt.date(2020, 6, 30)) for d in dates])
            b2, t2, _, _ = nw_slope(np.where(cov, F[h], np.nan), z, h)
            rec[f"t{h}_xcovid"] = None if t2 is None else round(t2, 2)
            # stability: slope t-stat in each half of the sample
            half = len(dates) // 2
            m1 = np.arange(len(dates)) < half
            b3, t3, _, _ = nw_slope(np.where(m1, F[h], np.nan), z, h); b4, t4, _, _ = nw_slope(np.where(~m1, F[h], np.nan), z, h)
            rec[f"t{h}_h1"] = None if t3 is None else round(t3, 2); rec[f"t{h}_h2"] = None if t4 is None else round(t4, 2)
            add("timing", name, f"bp per 1 sd, next {h} days", b * 1e4, t, n)
        ok = np.isfinite(x) & np.isfinite(F[20])
        qs = np.quantile(x[ok], [0.2, 0.4, 0.6, 0.8])
        bq = np.searchsorted(qs, x[ok], side="right")
        rec["q20"] = [round(float(np.mean(F[20][ok][bq == i])) * 100, 2) for i in range(5)]
        rec["latest"] = round(float(x[np.isfinite(x)][-1]), 4); rec["latest_z"] = round(float(z[np.isfinite(z)][-1]), 2)
        out.append(rec)
        print("timing", name, rec.get("b20"), rec.get("t20"), rec.get("oos20"), flush=True)
    return out


# ------------------------------------------------------------------ macro (monthly, publication-lagged)
def macro():
    nfm = dict(con.execute(f"""select strftime(date, '%Y-%m') m, ln(arg_max(close, date) / arg_min(open, date)) from ixc
                              where index = 'Nifty 50' group by 1""").fetchall())
    def shift(m, k):
        y, mo_ = int(m[:4]), int(m[5:]) + k
        while mo_ > 12: y += 1; mo_ -= 12
        while mo_ < 1: y -= 1; mo_ += 12
        return f"{y}-{mo_:02d}"
    S = {}
    if ex("amfi_monthly"):
        S["AMFI equity net inflow (Rs cr)"] = dict(con.execute(f"""select month, sum(net_flow_cr) from {T('amfi_monthly')} where replace(lower(category), ' ', '') = 'subtotal-ii' and lower("group") like '%equity%' group by 1""").fetchall())
    if ex("oecd_cli"):
        cli = dict(con.execute(f"select period, value from {T('oecd_cli')} where area = 'India' and measure = 'Composite leading indicator (CLI)'").fetchall())
        S["OECD India CLI, 3-month change"] = {m: cli[m] - cli.get(shift(m, -3)) for m in cli if shift(m, -3) in cli}
        us = dict(con.execute(f"select period, value from {T('oecd_cli')} where area = 'United States' and measure = 'Composite leading indicator (CLI)'").fetchall())
        S["OECD US CLI, 3-month change"] = {m: us[m] - us.get(shift(m, -3)) for m in us if shift(m, -3) in us}
    if ex("fao_food_prices"):
        f_ = dict(con.execute(f"select month, value from {T('fao_food_prices')} where \"index\" = 'Food Price Index'").fetchall())
        S["FAO food price index, YoY %"] = {m: (f_[m] / f_[shift(m, -12)] - 1) * 100 for m in f_ if shift(m, -12) in f_}
    if ex("wb_pinksheet"):
        if True:
            b_ = dict(con.execute(f"select month, price from {T('wb_pinksheet')} where commodity = 'Crude oil, Brent'").fetchall())
            S["Brent crude, YoY %"] = {m: (b_[m] / b_[shift(m, -12)] - 1) * 100 for m in b_ if shift(m, -12) in b_ and b_[shift(m, -12)]}
    out = []
    for name, ser in S.items():
        ms = sorted(m for m in ser if ser[m] is not None and shift(m, 2) in nfm)
        if len(ms) < 36:
            SKIPPED.append(dict(name=name, months=len(ms), first=min(ser) if ser else None)); continue
        x = np.array([ser[m] for m in ms], float); y = np.array([nfm[shift(m, 2)] for m in ms], float)
        z = (x - x.mean()) / x.std()
        b, t, r2, n = nw_slope(y, z, 2)
        rec = dict(name=name, n=n, first=ms[0], last=ms[-1], b=round(b * 100, 2), t=round(t, 2), r2=round(r2 * 100, 1), rho=round(spearman(x, y), 3))
        add("macro", name, "Nifty % per 1 sd, month m+2", b * 100, t, n)
        out.append(rec)
        print("macro", rec, flush=True)
    return out


# ------------------------------------------------------------------ calendar and regimes
def calendar():
    rows = con.execute(f"""select date, ln(close / lag(close) over (order by date)) r from ixc where index = 'Nifty 50' order by date""").fetchall()
    rows = [(d, r) for d, r in rows if r is not None]
    first = str(rows[0][0])
    out = dict(first=first, n=len(rows))
    dow = {}
    for d, r in rows:
        dow.setdefault(d.strftime("%a"), []).append(r)
    out["dow"] = []
    for k in ("Mon", "Tue", "Wed", "Thu", "Fri"):
        m, t = nw_mean(dow.get(k, []), 0)
        out["dow"].append([k, round(m * 1e4, 1), round(t, 2), len(dow.get(k, []))])
        add("calendar", f"Day of week: {k}", "bp/day", m * 1e4, t, len(dow.get(k, [])))
    # turn of month: last trading day + first three of the next month
    ms = {}
    for i, (d, r) in enumerate(rows):
        ms.setdefault(d.strftime("%Y-%m"), []).append(i)
    tom = set()
    keys = sorted(ms)
    for a, b in zip(keys, keys[1:]):
        tom.add(ms[a][-1]); tom.update(ms[b][:3])
    x_in = [rows[i][1] for i in range(len(rows)) if i in tom]; x_out = [rows[i][1] for i in range(len(rows)) if i not in tom]
    m1, t1 = nw_mean(x_in, 0); m0, t0 = nw_mean(x_out, 0)
    diff = m1 - m0; se = math.sqrt(np.var(x_in) / len(x_in) + np.var(x_out) / len(x_out)); td = diff / se
    out["tom"] = dict(in_bp=round(m1 * 1e4, 1), out_bp=round(m0 * 1e4, 1), diff_t=round(td, 2), n_in=len(x_in), share_of_total=round(sum(x_in) / sum(r for _, r in rows) * 100, 0))
    add("calendar", "Turn of month (last + first 3 days) vs rest", "bp/day difference", diff * 1e4, td, len(rows))
    # monthly F&O expiry week (week ending on the Nifty monthly futures expiry)
    exps = sorted({e for (e,) in con.execute(f"""select distinct try_cast(expiry as date) from {T('nse_fo')} where symbol = 'NIFTY' and instrument in ('FUTIDX', 'IDF')""").fetchall() if e})
    if not exps:
        exps = []
    exp_set = set()
    di = {d: i for i, (d, _) in enumerate(rows)}
    for e in exps:
        if e in di:
            i = di[e]; exp_set.update(range(max(0, i - 4), i + 1))
    if exp_set:
        a = [rows[i][1] for i in exp_set]; b = [rows[i][1] for i in range(len(rows)) if i not in exp_set]
        diff = np.mean(a) - np.mean(b); td = diff / math.sqrt(np.var(a) / len(a) + np.var(b) / len(b))
        out["expiry"] = dict(in_bp=round(np.mean(a) * 1e4, 1), out_bp=round(np.mean(b) * 1e4, 1), diff_t=round(td, 2), n_in=len(a), expiries=len([e for e in exps if e in di]))
        add("calendar", "Monthly expiry week vs other days", "bp/day difference", diff * 1e4, td, len(rows))
    mo = {}
    for d, r in rows:
        mo.setdefault(d.month, []).append(r)
    out["month"] = []
    for k in range(1, 13):
        m, t = nw_mean(mo[k], 0)
        out["month"].append([dt.date(2000, k, 1).strftime("%b"), round(m * 1e4 * 21, 0), round(t, 2), len(mo[k])])
        add("calendar", f"Month: {dt.date(2000, k, 1).strftime('%b')}", "bp per month (21 x daily mean)", m * 1e4 * 21, t, len(mo[k]))
    # volatility clustering: autocorrelation of |r| vs r
    r = np.array([x for _, x in rows])
    out["acf_r"] = [round(float(np.corrcoef(r[:-k], r[k:])[0, 1]), 3) for k in (1, 2, 5, 10, 20)]
    out["acf_abs"] = [round(float(np.corrcoef(abs(r[:-k]), abs(r[k:]))[0, 1]), 3) for k in (1, 2, 5, 10, 20)]
    out["tails"] = dict(kurtosis=round(float(((r - r.mean()) ** 4).mean() / r.var() ** 2), 1), worst=[[str(rows[i][0]), round(float(r[i]) * 100, 2)] for i in np.argsort(r)[:5]],
                        share_4sd=round(float((abs(r - r.mean()) > 4 * r.std()).mean()) * 100, 2))
    return out


# ------------------------------------------------------------------ alt-data panels
def alt_panels():
    out = []
    if ex("landsat_thermal"):
        rows = con.execute(f"""with q as (select plant, symbol, strftime(cast(date as date), '%Y') || '-Q' || cast(quarter(cast(date as date)) as varchar) qt, avg(hot_km2_10) h, count(*) n
                                 from {T('landsat_thermal')} where symbol <> '' group by 1, 2, 3),
                               qq as (select *, lag(h, 4) over (partition by plant order by qt) h4, lag(n, 4) over (partition by plant order by qt) n4 from q),
                               px as (select symbol, strftime(date, '%Y') || '-Q' || cast(quarter(date) as varchar) qt, sum(ar) car from pe group by 1, 2)
                          select qq.plant, qq.qt, ln((qq.h + 0.05) / (qq.h4 + 0.05)) dx, nx.car from qq
                          join px nx on nx.symbol = qq.symbol and nx.qt = (case when right(qq.qt, 1) = '4' then cast(cast(left(qq.qt, 4) as int) + 1 as varchar) || '-Q1'
                               else left(qq.qt, 6) || cast(cast(right(qq.qt, 1) as int) + 1 as varchar) end)
                          where qq.h4 is not null and qq.n >= 2 and qq.n4 >= 2""").fetchall()
        if len(rows) >= 40:
            x = np.array([r[2] for r in rows]); y = np.array([r[3] for r in rows])
            rho = spearman(x, y)
            rng = np.random.default_rng(7); perm = [spearman(x, rng.permutation(y)) for _ in range(2000)]
            p = float(np.mean(np.abs(perm) >= abs(rho)))
            t = math.copysign(abs(np.sqrt(2) * _erfinv(1 - p)), rho) if 0 < p < 1 else None
            out.append(dict(name="Plant heat YoY vs next-quarter excess return", n=len(rows), rho=round(rho, 3), p=round(p, 3),
                            note="Landsat hot area (>10 °C above background), quarterly mean vs same quarter a year earlier; operator stock excess return over Nifty in the following quarter; permutation p-value"))
            add("alt", "Plant heat YoY -> next-quarter excess return", "Spearman rho", rho, t, len(rows))
    if ex("tranco_ranks"):
        rows = con.execute(f"""with r as (select symbol, month, min(rank) rk from {T('tranco_ranks')} where rank is not null group by 1, 2),
                               c as (select symbol, month, ln(lag(rk, 3) over (partition by symbol order by month) / rk) imp from r),
                               px as (select symbol, strftime(date, '%Y-%m') m, sum(ar) car from pe group by 1, 2)
                          select c.symbol, c.month, c.imp, sum(px.car) fwd from c join px on px.symbol = c.symbol
                               and px.m > c.month and px.m <= strftime(cast(c.month || '-01' as date) + interval 3 month, '%Y-%m')
                          where c.imp is not null group by 1, 2, 3 having count(*) = 3""").fetchall()
        if len(rows) >= 100:
            by = {}
            for s, m, imp, f in rows:
                by.setdefault(m, []).append((imp, f))
            ics = [spearman([a for a, _ in v], [b for _, b in v]) for m, v in sorted(by.items()) if len(v) >= 20]
            ics = [i for i in ics if i is not None]
            m_, t_ = nw_mean(ics, 3)
            out.append(dict(name="Web-rank improvement (3m) vs next-3-month excess return", n=len(rows), months=len(ics), ic=None if m_ is None else round(m_, 3), t=None if t_ is None else round(t_, 2),
                            note="Tranco rank change of listed companies' domains; monthly cross-sectional rank IC; overlapping 3-month windows (Newey-West, 3 lags)"))
            add("alt", "Tranco web-rank improvement -> next 3m excess return", "rank IC", m_, t_, len(ics))
    return out


def _erfinv(y):
    a = 0.147
    ln = math.log(1 - y * y)
    s = 2 / (math.pi * a) + ln / 2
    return math.copysign(math.sqrt(math.sqrt(s * s - ln / a) - s), y)


# ------------------------------------------------------------------ extended families
IDX = lambda name: f"(select date, open, close from ixc where lower(index) = lower('{name}') and close > 0)"


def tcorr(r, n):
    return None if r is None or n < 5 or abs(r) >= 1 else r * math.sqrt((n - 2) / (1 - r * r))


def pead():
    """Post-earnings-announcement drift: results-day reaction (day 0 + day 1 abnormal return) sorted into quintiles within
    each calendar quarter; drift measured from the close of day +1."""
    A = T("nse_announcements")
    con.execute(f"""create or replace temp table ev as
        -- results meetings: board-meeting outcomes inside SEBI's filing windows (45 days after a quarter, 60 after Q4), or any
        -- filing whose text names financial results; NSE's announcement text does not tag results consistently across years
        with e as (select distinct symbol, date from {A} where (category = 'Outcome of Board Meeting' and (
                      (month(date) = 1 and day(date) >= 10) or (month(date) = 2 and day(date) <= 14) or (month(date) = 4 and day(date) >= 10) or month(date) = 5
                      or (month(date) = 7 and day(date) >= 10) or (month(date) = 8 and day(date) <= 14) or (month(date) = 10 and day(date) >= 10) or (month(date) = 11 and day(date) <= 14)))
                      or (category in ('Outcome of Board Meeting', 'Financial Results Updates', 'Publish Audited Results') and regexp_matches(lower(text), '(audited|unaudited|financial) results?'))),
             d as (select *, lag(date) over (partition by symbol order by date) pd from e)
        select symbol, date from d where pd is null or date - pd > 45""")
    rows = con.execute(f"""select strftime(pe.date, '%Y') || 'Q' || quarter(pe.date) q, pe.ar + pe.c1 re, pe.c20 - pe.c1 d20, pe.c60 - pe.c1 d60
                           from ev join pe using (symbol, date) where {ELIG} and pe.c60 is not null""").fetchall()
    by = {}
    for q, re, d20, d60 in rows:
        by.setdefault(q, []).append((re, d20, d60))
    qs, sp20, sp60, qm = [], [], [], []
    for q, v in sorted(by.items()):
        if len(v) < 60:
            continue
        a = np.array(v, float)
        b = np.empty(len(a), int); b[np.argsort(a[:, 0], kind="stable")] = np.arange(len(a)) * 5 // len(a)
        m = [[float(a[b == i, j].mean()) for j in range(3)] for i in range(5)]
        qm.append(m); qs.append(q)
        sp20.append(m[4][1] - m[0][1]); sp60.append(m[4][2] - m[0][2])
    if len(qs) < 8:
        return None
    M = np.array(qm).mean(axis=0)
    m20, t20 = nw_mean(sp20, 1); m60, t60 = nw_mean(sp60, 1)
    add("pead", "Results reaction Q5 minus Q1", "drift days 2-20 %", m20 * 100, t20, len(qs))
    add("pead", "Results reaction Q5 minus Q1", "drift days 2-60 %", m60 * 100, t60, len(qs))
    for i, lab in ((0, "worst"), (4, "best")):
        x = [qq[i][2] for qq in qm]
        mm, tt = nw_mean(x, 1)
        add("pead", f"Results reaction, {lab} quintile", "drift days 2-60 %", mm * 100, tt, len(qs))
    out = dict(events=len(rows), quarters=len(qs), first=qs[0], last=qs[-1], reaction=[round(x * 100, 2) for x in M[:, 0]],
               d20=[round(x * 100, 2) for x in M[:, 1]], d60=[round(x * 100, 2) for x in M[:, 2]],
               sp20=round(m20 * 100, 2), sp20_t=round(t20, 2), sp60=round(m60 * 100, 2), sp60_t=round(t60, 2))
    print("pead", out, flush=True)
    return out


def derivatives_events():
    res = []
    FO = T("nse_fo")
    con.execute(f"""create or replace temp table sf as select date, symbol, sum(oi) oi from {FO}
                    where instrument in ('FUTSTK', 'STF') and oi > 0 and date >= '{START}' group by 1, 2""")
    con.execute("create or replace temp table sfc as select date, symbol, ln(oi / lag(oi) over (partition by symbol order by date)) doi from sf")
    # expiry and rollover days move total OI mechanically: drop days where market-wide stock-futures OI moved > 5%
    con.execute("""create or replace temp table okd as select date from (select date, ln(sum(oi) / lag(sum(oi)) over (order by date)) m from sf group by date) where abs(m) <= 0.05""")
    con.execute("create or replace temp table oi2 as select s.symbol, s.date, s.doi, pe.lr from sfc s join okd using (date) join pe using (symbol, date) where s.doi is not null")
    for label, cond in (("Long buildup (price up >1%, futures OI up >5%)", "lr > 0.01 and doi > 0.05"), ("Short buildup (price down >1%, OI up >5%)", "lr < -0.01 and doi > 0.05"),
                        ("Short covering (price up >1%, OI down >5%)", "lr > 0.01 and doi < -0.05"), ("Long unwinding (price down >1%, OI down >5%)", "lr < -0.01 and doi < -0.05")):
        r = event_study(label, "derivatives", f"select symbol, date from oi2 where {cond}")
        if r: res.append(r)
    if ex("nse_ban"):
        con.execute(f"""create or replace temp table bn as select b.symbol, b.date from {T('nse_ban')} b""")
        r = event_study("Enters F&O ban (95% of market-wide limit)", "derivatives",
                        """select b.symbol, b.date from bn b where not exists (select 1 from bn c where c.symbol = b.symbol and c.date < b.date and b.date - c.date <= 4)""",
                        note="ban list archived from Jul 2025")
        if r: res.append(r)
    r = event_study("52-week-low breakdown", "price", "select symbol, date from pe where h250 >= 240 and ac < lo250")
    if r: res.append(r)
    con.execute(f"""create or replace temp table uc as select h.symbol, h.date, pe.k from {T('nse_band_hits')} h join pe using (symbol, date) where h.band = 'H' and h.series = 'EQ'""")
    r = event_study("Second consecutive upper circuit", "price", "select a.symbol, a.date from uc a join uc b on a.symbol = b.symbol and b.k = a.k - 1")
    if r: res.append(r)
    con.execute(f"""create or replace temp table lc as select h.symbol, h.date, pe.k from {T('nse_band_hits')} h join pe using (symbol, date) where h.band = 'L' and h.series = 'EQ'""")
    r = event_study("Second consecutive lower circuit", "price", "select a.symbol, a.date from lc a join lc b on a.symbol = b.symbol and b.k = a.k - 1")
    if r: res.append(r)
    return res


def overnight():
    """Where returns come from: overnight (previous close to open) vs intraday (open to close), liquid stocks, equal weight."""
    rows = con.execute(f"""select e.date, avg(ln(e.open / e.prev_close)) ov, avg(ln(e.close / e.open)) intra, count(*) n,
                                  avg(case when pe.liq20 >= 1e9 then ln(e.open / e.prev_close) end) ov_big, avg(case when pe.liq20 >= 1e9 then ln(e.close / e.open) end) in_big
                           from {T('nse_equity')} e join pe using (symbol, date)
                           where e.series = 'EQ' and e.open > 0 and e.prev_close > 0 and {ELIG.replace('pe.close', 'e.close')}
                             and abs(ln(e.open / e.prev_close)) < 0.2 and not exists (select 1 from ca where ca.symbol = e.symbol and ca.date = e.date)
                           group by 1 order by 1""").fetchall()
    d = [r[0] for r in rows]
    ov = np.array([r[1] for r in rows]); it = np.array([r[2] for r in rows])
    ovb = np.array([np.nan if r[4] is None else r[4] for r in rows]); itb = np.array([np.nan if r[5] is None else r[5] for r in rows])
    out = dict(first=str(d[0]), days=len(d))
    for k, x in (("overnight", ov), ("intraday", it), ("overnight_big", ovb), ("intraday_big", itb)):
        m, t = nw_mean(list(x[np.isfinite(x)]), 5)
        out[k] = round(m * 1e4, 2); out[k + "_t"] = round(t, 2); out[k + "_ann"] = round(m * 252 * 100, 1)
        add("overnight", {"overnight": "Overnight return (all liquid stocks)", "intraday": "Intraday return (all liquid stocks)",
                          "overnight_big": "Overnight return (value >= Rs 100 cr/day)", "intraday_big": "Intraday return (value >= Rs 100 cr/day)"}[k], "bp/day", m * 1e4, t, len(x))
    step = max(1, len(d) // 300)
    co, ci = np.cumsum(ov), np.cumsum(it)
    out["cum"] = [[str(d[i]), round(float(co[i]) * 100, 2), round(float(ci[i]) * 100, 2)] for i in range(0, len(d), step)]
    yrs = {}
    for dd, a, b in zip(d, ov, it):
        yrs.setdefault(dd.year, [0, 0]); yrs[dd.year][0] += a; yrs[dd.year][1] += b
    out["by_year"] = [[y, round(v[0] * 100, 1), round(v[1] * 100, 1)] for y, v in sorted(yrs.items())]
    print("overnight", {k: v for k, v in out.items() if k not in ("cum", "by_year")}, flush=True)
    return out


def vrp():
    """Variance risk premium: India VIX (30-day implied vol, annualised) minus realised Nifty vol over the next 21 trading days."""
    rows = con.execute(f"""select n.date, n.close, v.close from {IDX('Nifty 50')} n join {IDX('India VIX')} v using (date) order by n.date""").fetchall()
    d = [r[0] for r in rows]; px = np.array([r[1] for r in rows]); vx = np.array([r[2] for r in rows])
    r = np.r_[np.nan, np.diff(np.log(px))]
    rv = np.full(len(r), np.nan); rvb = np.full(len(r), np.nan)
    for i in range(len(r) - 21):
        rv[i] = math.sqrt(np.nansum(r[i + 1:i + 22] ** 2) * 252 / 21) * 100
    for i in range(21, len(r)):
        rvb[i] = math.sqrt(np.nansum(r[i - 20:i + 1] ** 2) * 252 / 21) * 100
    gap = vx - rv
    ok = np.isfinite(gap)
    m, t = nw_mean(list(gap[ok]), 21)
    add("vrp", "India VIX minus next-21-day realised Nifty vol", "vol points", m, t, ok.sum())
    q = np.quantile(vx[ok], [0.2, 0.4, 0.6, 0.8]); b = np.searchsorted(q, vx[ok], side="right")
    step = max(1, len(d) // 300)
    out = dict(first=str(d[0]), days=int(ok.sum()), mean_gap=round(m, 2), t=round(t, 2), pos_share=round(float((gap[ok] > 0).mean()) * 100, 1),
               mean_vix=round(float(vx[ok].mean()), 2), mean_rv=round(float(rv[ok].mean()), 2),
               by_vix=[[round(float(vx[ok][b == i].mean()), 1), round(float(gap[ok][b == i].mean()), 2), round(float((gap[ok][b == i] > 0).mean()) * 100, 0)] for i in range(5)],
               series=[[str(d[i]), round(float(vx[i]), 2), None if not np.isfinite(rv[i]) else round(float(rv[i]), 2)] for i in range(0, len(d), step)],
               latest=[str(d[-1]), round(float(vx[-1]), 2), round(float(rvb[-1]), 2)])
    print("vrp", {k: v for k, v in out.items() if k != "series"}, flush=True)
    return out, d, vx - rvb


def combined(factors, SIG):
    """Multi-factor composite with out-of-sample selection: at each formation month, use only signals whose mean rank IC
    over all PRIOR months (at least 12) is positive; composite = average percentile rank of those signals."""
    names = [f["name"] for f in factors if f["first"] <= "2019-12"]           # long-history signals only
    icm = {f["name"]: dict(f["ics"]) for f in factors}
    sgn = {n: SIG[n][1] for n in names}
    cols = ", ".join(f"{SIG[n][0]} s{i}" for i, n in enumerate(names))
    rows = con.execute(f"select m, mn, symbol, fwd, {cols} from u order by m").fetchall()
    by = {}
    for r_ in rows:
        by.setdefault((r_[0], r_[1]), []).append(r_[2:])
    prev_top, series, used_hist = None, [], []
    COST = 0.005   # assumed round-trip cost per unit of turnover: brokerage, STT, stamp duty, exchange fees, impact
    for (m, mn), v in sorted(by.items()):
        use = []
        for i, n in enumerate(names):
            past = [x for mm, x in icm[n].items() if mm <= m]   # IC of month mm is known at the end of mm
            if len(past) >= 12 and np.mean(past) > 0:
                use.append(i)
        if not use or len(v) < 200:
            continue
        sy = [x[0] for x in v]; fw = np.array([x[1] for x in v], float)
        Z = []
        for i in use:
            col = np.array([np.nan if x[2 + i] is None else x[2 + i] for x in v], float) * sgn[names[i]]
            rk = np.full(len(col), np.nan); okc = np.isfinite(col)
            rk[okc] = np.argsort(np.argsort(col[okc])) / max(1, okc.sum() - 1)
            Z.append(rk)
        Z = np.array(Z); cnt = np.isfinite(Z).sum(0)
        comp = np.where(cnt >= max(1, len(use) // 2), np.nanmean(np.where(np.isfinite(Z), Z, np.nan), axis=0), np.nan)
        okk = np.isfinite(comp) & np.isfinite(fw)
        if okk.sum() < 200:
            continue
        idx = np.where(okk)[0]
        order = idx[np.argsort(comp[idx])]
        n10 = len(order) // 10
        bot, top = order[:n10], order[-n10:]
        topset = {sy[i] for i in top}
        turn = 1.0 if prev_top is None else 1 - len(topset & prev_top) / len(topset)
        prev_top = topset
        series.append((mn, float(fw[top].mean()), float(fw[bot].mean()), float(fw[okk].mean()), turn, len(use)))
        used_hist.append((m, [names[i] for i in use]))
    if len(series) < 24:
        return None
    S = np.array([s[1:] for s in series])
    ex_ = S[:, 0] - S[:, 2]; ls = S[:, 0] - S[:, 1]
    net_ex = ex_ - S[:, 3] * COST
    me, te = nw_mean(ex_, 3); ml, tl = nw_mean(ls, 3); mn_, tn = nw_mean(net_ex, 3)
    add("model", "Composite top decile minus universe", "% / month", me * 100, te, len(S))
    add("model", "Composite top minus bottom decile", "% / month", ml * 100, tl, len(S))
    add("model", "Composite top decile minus universe, after assumed costs", "% / month", mn_ * 100, tn, len(S))
    ann = lambda x: ((1 + x).prod() ** (12 / len(x)) - 1) * 100
    eqv = lambda x: np.cumprod(1 + x)
    dd = lambda x: float((eqv(x) / np.maximum.accumulate(eqv(x)) - 1).min()) * 100
    yrs = {}
    for s_, e_, u_ in zip(series, S[:, 0], S[:, 2]):
        y = s_[0][:4]; yrs.setdefault(y, [1, 1]); yrs[y][0] *= 1 + e_; yrs[y][1] *= 1 + u_
    # current ranks: latest formation month, no forward return yet
    lm = con.execute("select max(m) from f").fetchone()[0]
    cur_use = [i for i, n in enumerate(names) if len(icm[n]) >= 12 and np.mean(list(icm[n].values())) > 0]
    cols2 = ", ".join(f"{SIG[names[i]][0]} s{j}" for j, i in enumerate(cur_use))
    cr = con.execute(f"""select symbol, {cols2} from (select *, row_number() over (partition by m order by liq3 desc) lr_ from f where close >= 10 and n >= 10 and m = '{lm}') where lr_ <= 500""").fetchall()
    Z = []
    for j, i in enumerate(cur_use):
        col = np.array([np.nan if x[1 + j] is None else x[1 + j] for x in cr], float) * sgn[names[i]]
        rk = np.full(len(col), np.nan); okc = np.isfinite(col); rk[okc] = np.argsort(np.argsort(col[okc])) / max(1, okc.sum() - 1); Z.append(rk)
    Z = np.array(Z); comp = np.nanmean(Z, axis=0)
    top_now = [[cr[i][0], round(float(comp[i]), 3)] + [None if not np.isfinite(Z[j, i]) else round(float(Z[j, i]), 2) for j in range(len(cur_use))] for i in np.argsort(-np.nan_to_num(comp, nan=-1))[:25]]
    out = dict(months=len(S), first=series[0][0], last=series[-1][0], cost=COST, signals=[names[i] for i in cur_use], signals_all=names,
               top_ann=round(ann(S[:, 0]), 1), uni_ann=round(ann(S[:, 2]), 1), bot_ann=round(ann(S[:, 1]), 1),
               ex_m=round(me * 100, 2), ex_t=round(te, 2), ls_m=round(ml * 100, 2), ls_t=round(tl, 2), net_m=round(mn_ * 100, 2), net_t=round(tn, 2),
               ex_sharpe=round(float(ex_.mean() / ex_.std() * math.sqrt(12)), 2), ls_sharpe=round(float(ls.mean() / ls.std() * math.sqrt(12)), 2),
               ex_dd=round(dd(ex_), 1), top_dd=round(dd(S[:, 0]), 1), uni_dd=round(dd(S[:, 2]), 1), turnover=round(float(S[1:, 3].mean()) * 100, 0),
               hit=round(float((ex_ > 0).mean()) * 100, 0),
               cum=[[s_[0], round(float(a), 3), round(float(b), 3), round(float(c), 3)] for s_, a, b, c in zip(series, eqv(S[:, 0]), eqv(S[:, 2]), eqv(S[:, 1]))],
               by_year=[[y, round((v[0] - 1) * 100, 1), round((v[1] - 1) * 100, 1)] for y, v in sorted(yrs.items())],
               formation=lm, top_now=top_now)
    print("model", {k: v for k, v in out.items() if k not in ("cum", "top_now", "by_year")}, flush=True)
    return out


def factor_years(factors):
    out = []
    for f in factors:
        yrs = {}
        for mm, x in f["sp"]:
            yrs.setdefault(mm[:4], 1.0); yrs[mm[:4]] *= 1 + x
        out.append([f["name"], {y: round((v - 1) * 100, 1) for y, v in yrs.items()}])
    return out


def momentum_crash(factors):
    nf_ = dict(con.execute(f"select strftime(date, '%Y-%m'), arg_max(close, date) from {IDX('Nifty 50')} group by 1").fetchall())
    ms = sorted(nf_)
    out = []
    for f in factors:
        if not f["name"].startswith(("Momentum", "Medium-term", "52-week")):
            continue
        up, dn = [], []
        for mm, x in f["sp"]:                     # mm = holding month; formation = previous month
            i = ms.index(mm) if mm in ms else -1
            if i < 13:
                continue
            past = nf_[ms[i - 1]] / nf_[ms[i - 13]] - 1
            (dn if past < 0 else up).append(x)
        if len(dn) >= 6:
            a, ta = nw_mean(up, 3); b, tb = nw_mean(dn, 0)
            out.append(dict(name=f["name"], up=round(a * 100, 2), up_t=round(ta, 2), up_n=len(up), down=round(b * 100, 2), down_t=None if tb is None else round(tb, 2), down_n=len(dn)))
            add("factor", f"{f['name']} after a falling market (Nifty 12m < 0)", "Q5-Q1 %/month", b * 100, tb, len(dn))
    return out


SECTORS = ["Nifty Auto", "Nifty Bank", "Nifty IT", "Nifty FMCG", "Nifty Pharma", "Nifty Metal", "Nifty Realty", "Nifty Energy", "Nifty PSU Bank", "Nifty Media",
           "Nifty Infrastructure", "Nifty Financial Services", "Nifty Commodities", "Nifty MNC", "Nifty PSE", "Nifty Private Bank", "Nifty Oil & Gas",
           "Nifty Consumer Durables", "Nifty India Consumption", "Nifty CPSE", "Nifty Healthcare Index", "Nifty Services Sector"]


def sectors():
    q = ",".join(f"lower('{x}')" for x in SECTORS)
    rows = con.execute(f"""select lower(index) ix, strftime(date, '%Y-%m') m, arg_max(close, date) c from ixc
                           where lower(index) in ({q}) and close > 0 group by 1, 2""").fetchall()
    px = {}
    for ix, m, c in rows:
        px.setdefault(m, {})[ix] = c
    ms = sorted(px)
    nm = {x.lower(): x for x in SECTORS}
    res = {}
    for lab, look, skip, sign in (("Sector momentum 12-1", 12, 1, 1), ("Sector momentum 6-1", 6, 1, 1), ("Sector 1-month reversal", 1, 0, -1)):
        sp, ics, picks = [], [], []
        for i in range(look + 1, len(ms) - 1):
            m, mn = ms[i], ms[i + 1]
            cand = [s for s in px[m] if s in px[ms[i - look]] and s in px[ms[i - skip]] and s in px[mn]]
            if len(cand) < 10:
                continue
            sig = {s: sign * (px[ms[i - skip]][s] / px[ms[i - look]][s] - 1) for s in cand}
            fw = {s: px[mn][s] / px[m][s] - 1 for s in cand}
            o = sorted(cand, key=lambda s: sig[s])
            sp.append(np.mean([fw[s] for s in o[-3:]]) - np.mean([fw[s] for s in o[:3]]))
            ics.append(spearman([sig[s] for s in cand], [fw[s] for s in cand]))
            picks.append((mn, [nm[s] for s in o[-3:]]))
        if len(sp) < 36:
            continue
        m_, t_ = nw_mean(sp, 3); mi, ti = nw_mean(ics, 3)
        add("sector", lab, "top 3 minus bottom 3 sectors, %/month", m_ * 100, t_, len(sp))
        res[lab] = dict(months=len(sp), first=picks[0][0], spread=round(m_ * 100, 2), t=round(t_, 2), ic=round(mi, 3), ic_t=round(ti, 2),
                        ann=round(((1 + np.array(sp)).prod() ** (12 / len(sp)) - 1) * 100, 1), hit=round(float((np.array(sp) > 0).mean()) * 100, 0))
    # current sector momentum ranking (12-1)
    lm = ms[-1]
    cur = []
    if len(ms) > 13:
        for s in px[lm]:
            if s in px[ms[-13]] and s in px[ms[-2]]:
                cur.append([nm[s], round((px[ms[-2]][s] / px[ms[-13]][s] - 1) * 100, 1), round((px[lm][s] / px[ms[-2]][s] - 1) * 100, 1)])
    cur.sort(key=lambda r: -r[1])
    # sector seasonality vs Nifty: mean excess return by calendar month, best/worst cell
    nfm = dict(con.execute(f"select strftime(date, '%Y-%m'), arg_max(close, date) from {IDX('Nifty 50')} group by 1").fetchall())
    seas = []
    for s in sorted({k for v in px.values() for k in v}):
        cells = {}
        for i in range(1, len(ms)):
            a, b = ms[i - 1], ms[i]
            if s in px[a] and s in px[b] and a in nfm and b in nfm:
                cells.setdefault(int(b[5:]), []).append((px[b][s] / px[a][s]) / (nfm[b] / nfm[a]) - 1)
        if cells and min(len(v) for v in cells.values()) >= 8:
            row = [nm[s]] + [round(float(np.mean(cells.get(k, [np.nan]))) * 100, 2) for k in range(1, 13)]
            tt = [nw_mean(cells[k], 0)[1] for k in range(1, 13)]
            seas.append(dict(sector=nm[s], means=row[1:], t=[None if x is None else round(x, 2) for x in tt], years=min(len(v) for v in cells.values())))
            for k in range(12):
                add("seasonality", f"{nm[s]} in {dt.date(2000, k + 1, 1).strftime('%b')} vs Nifty", "excess %/month", row[1 + k], tt[k], len(cells[k + 1]))
    print("sectors", res, flush=True)
    return dict(tests=res, current=cur, as_of=lm, seasonality=seas)


def lead_lag():
    out = []
    for small in ("Nifty Smallcap 250", "NIFTY Smallcap 100", "NIFTY Midcap 100", "Nifty Midcap 150"):
        rows = con.execute(f"""select n.date, ln(n.close / lag(n.close) over (order by n.date)), ln(s.close / lag(s.close) over (order by n.date))
                               from {IDX('Nifty 50')} n join {IDX(small)} s using (date) order by n.date""").fetchall()
        rows = [r for r in rows if r[1] is not None and r[2] is not None]
        if len(rows) < 500:
            continue
        a = np.array([r[1] for r in rows]); b = np.array([r[2] for r in rows])
        bb, tt, r2, n = nw_slope(b[1:], a[:-1], 5)
        bs, ts, _, _ = nw_slope(a[1:], b[:-1], 5)
        ac = float(np.corrcoef(b[:-1], b[1:])[0, 1]); acn = float(np.corrcoef(a[:-1], a[1:])[0, 1])
        add("leadlag", f"Nifty 50 today -> {small} tomorrow", "slope", bb, tt, n)
        out.append(dict(index=small, first=str(rows[0][0]), n=n, slope=round(bb, 3), t=round(tt, 2), rev_slope=round(bs, 3), rev_t=round(ts, 2), ac_small=round(ac, 3), ac_nifty=round(acn, 3)))
    print("leadlag", out, flush=True)
    return out


def monsoon():
    if not ex("imd_rain_india_parts"):
        return None
    rows = con.execute(f"""select year(date) y, sum(rain_mm), count(*) from {T('imd_rain_india_parts')} where month(date) between 6 and 9 group by 1 having count(*) = 122 order by 1""").fetchall()
    jj = {y: v for y, v, _ in rows}
    base = [jj[y] for y in range(1971, 2021) if y in jj]
    if len(base) < 30:
        return None
    lpa = float(np.mean(base))
    dep = {y: (v / lpa - 1) * 100 for y, v in jj.items()}
    res = []
    for sec in ["Nifty 50", "Nifty FMCG", "Nifty Auto", "Nifty India Consumption", "Nifty Metal", "Nifty Realty", "Nifty Bank"]:
        px = con.execute(f"select year(date), arg_max(close, date) filter (where month(date) = 8), arg_max(close, date) filter (where month(date) = 12) from {IDX(sec)} group by 1").fetchall()
        nfy = {y: (a, b) for y, a, b in con.execute(f"select year(date), arg_max(close, date) filter (where month(date) = 8), arg_max(close, date) filter (where month(date) = 12) from {IDX('Nifty 50')} group by 1").fetchall()}
        pts = []
        for y, a, b in px:
            if a and b and y in dep and y in nfy and nfy[y][0] and nfy[y][1]:
                rr = (b / a - 1) * 100 if sec == "Nifty 50" else ((b / a) / (nfy[y][1] / nfy[y][0]) - 1) * 100
                pts.append((y, dep[y], rr))
        if len(pts) < 8:
            continue
        xa, ya = np.array([p[1] for p in pts]), np.array([p[2] for p in pts])
        rho = float(np.corrcoef(np.argsort(np.argsort(xa)), np.argsort(np.argsort(ya)))[0, 1])
        n = len(pts); t = tcorr(rho, n)
        add("monsoon", f"JJAS rain departure -> {sec} Sep-Dec {'return' if sec == 'Nifty 50' else 'excess return'}", "Spearman rho", rho, t, n)
        res.append(dict(index=sec, n=n, first=pts[0][0], rho=round(rho, 3), t=None if t is None else round(t, 2), points=[[p[0], round(p[1], 1), round(p[2], 1)] for p in pts]))
    out = dict(lpa=round(lpa, 1), lpa_years=len(base), departures=[[y, round(v, 1)] for y, v in sorted(dep.items())], tests=res)
    print("monsoon", {k: v for k, v in out.items() if k != "departures"}, flush=True)
    return out


def holidays_drawdowns():
    rows = con.execute(f"select date, close from {IDX('Nifty 50')} order by date").fetchall()
    d = [r[0] for r in rows]; c = np.array([r[1] for r in rows])
    r = np.r_[np.nan, np.diff(np.log(c))]
    pre, oth = [], []
    for i in range(1, len(d) - 1):
        gap = np.busday_count(d[i], d[i + 1])          # weekdays between today and next session
        (pre if gap > 1 else oth).append(r[i])
    m1 = np.mean(pre); m0 = np.nanmean(oth)
    td = (m1 - m0) / math.sqrt(np.var(pre) / len(pre) + np.nanvar(oth) / len(oth))
    add("calendar", "Day before an exchange holiday vs other days", "bp/day difference", (m1 - m0) * 1e4, td, len(pre))
    hol = dict(pre_bp=round(m1 * 1e4, 1), other_bp=round(m0 * 1e4, 1), t=round(td, 2), n=len(pre), up_share=round(float((np.array(pre) > 0).mean()) * 100, 0))
    # drawdown episodes deeper than 10%: peak, trough, depth, recovery date, trading days from peak to recovery
    eps, peak_i, trough_i, in_dd = [], 0, 0, False
    for i in range(1, len(c)):
        if c[i] >= c[peak_i]:
            if in_dd:
                eps.append([str(d[peak_i]), str(d[trough_i]), round((c[trough_i] / c[peak_i] - 1) * 100, 1), str(d[i]), i - peak_i])
            in_dd = False; peak_i = i; trough_i = i
        else:
            if c[i] < c[trough_i]:
                trough_i = i
            if c[trough_i] / c[peak_i] - 1 <= -0.10:
                in_dd = True
    if in_dd:
        eps.append([str(d[peak_i]), str(d[trough_i]), round((c[trough_i] / c[peak_i] - 1) * 100, 1), None, None])
    eps = [e for e in eps if e[2] <= -10]
    return hol, dict(first=str(d[0]), episodes=eps)


def fund_persistence():
    """Do mutual-fund winners keep winning? Direct growth plans of open-ended equity funds, grouped by their (latest) SEBI
    category. Each month: rank funds within category by trailing 12-month NAV return; compare with the next 12 months.
    Statistic: within-category Spearman correlation (count-weighted), Newey-West t with 12 lags (overlapping windows);
    and how often a top-quartile fund stays top-quartile (25% = pure chance)."""
    if not (ex("amfi_nav") and ex("amfi_schemes")):
        return None
    con.execute(f"""create or replace temp table fs_ as select scheme_code, trim(regexp_extract(category, 'Equity Schemes? - ([^)]+)', 1)) cat from {T('amfi_schemes')}
                    where category ilike '%Equity Scheme%' and (lower(plan) like '%direct%' or lower(name) like '%direct%')
                      and (lower(option) like '%growth%' or lower(name) like '%growth%')
                      and not regexp_matches(lower(name || ' ' || coalesce(option, '')), 'idcw|dividend|bonus|segregated')""")
    con.execute(f"""create or replace temp table fm as select n.scheme_code, s.cat, strftime(n.date, '%Y-%m') m, arg_max(n.nav, n.date) nav
                    from {T('amfi_nav')} n join fs_ s using (scheme_code) where n.nav > 0 group by 1, 2, 3""")
    con.execute("""create or replace temp table fp as select *, nav / lag(nav, 12) over w - 1 past, lead(nav, 12) over w / nav - 1 fut
                   from fm window w as (partition by scheme_code order by m)""")
    rows = con.execute("select m, cat, past, fut from fp where past is not null and fut is not null and abs(past) < 3 and abs(fut) < 3 and cat <> '' order by m").fetchall()
    by = {}
    for m, c, a, b in rows:
        by.setdefault(m, {}).setdefault(c, []).append((a, b))
    series, stay, cats = [], [], {}
    for m, cs in sorted(by.items()):
        num = den = 0; st_n = st_d = 0
        for c, v in cs.items():
            if len(v) < 8:
                continue
            a = np.array(v)
            rr = float(np.corrcoef(np.argsort(np.argsort(a[:, 0])), np.argsort(np.argsort(a[:, 1])))[0, 1])
            num += rr * len(v); den += len(v)
            cats.setdefault(c, []).append(rr)
            q = len(v) // 4
            topp = set(np.argsort(-a[:, 0])[:q]); topf = set(np.argsort(-a[:, 1])[:q])
            st_n += len(topp & topf); st_d += len(topp)
        if den:
            series.append((m, num / den)); stay.append(st_n / st_d if st_d else np.nan)
    if len(series) < 24:
        return None
    mm, tt = nw_mean([x for _, x in series], 12)
    add("funds", "Mutual-fund 12-month performance persistence (within category)", "Spearman rho", mm, tt, len(series))
    out = dict(months=len(series), first=series[0][0], last=series[-1][0], funds=len({r for r in con.execute("select distinct scheme_code from fp where past is not null and fut is not null").fetchall()}),
               rho=round(mm, 3), t=round(tt, 2), stay_top=round(float(np.nanmean(stay)) * 100, 1),
               by_cat=sorted([[c, round(float(np.mean(v)), 3), len(v)] for c, v in cats.items() if len(v) >= 24], key=lambda r: -r[1]),
               series=[[m, round(x, 3)] for m, x in series])
    print("funds", {k: v for k, v in out.items() if k != "series"}, flush=True)
    return out


def us_overnight():
    """US-session data dated t (Cboe closes at 16:15 ET = 01:45-02:45 IST on t+1; ECB reference rate at 14:15 CET = after the
    Indian close) against the Nifty's next session: the gap (close t to open t+1) and the full day (close t to close t+1).
    Everything on the right-hand side is public before Indian markets open on t+1."""
    nf = con.execute("select date, open, close from ixc where index = 'Nifty 50' order by date").fetchall()
    d = [r[0] for r in nf]; op = np.array([r[1] or np.nan for r in nf], float); cl = np.array([r[2] for r in nf], float)
    nxt_gap = np.r_[np.log(op[1:] / cl[:-1]), np.nan]; nxt_day = np.r_[np.log(cl[1:] / cl[:-1]), np.nan]
    S = {}
    if ex("cboe_vol"):
        for ix in ("VIX", "OVX", "VXEEM", "GVZ"):
            S[f"US {ix} daily change"] = dict(con.execute(f"select date, close / lag(close) over (order by date) - 1 from {T('cboe_vol')} where index = '{ix}' order by date").fetchall())
    if ex("us_treasury_yields"):
        S["US 10-year yield change (bp)"] = dict(con.execute(f"select date, (yield_pct - lag(yield_pct) over (order by date)) * 100 from {T('us_treasury_yields')} where tenor = '10 Yr' order by date").fetchall())
    if ex("ecb_fx"):
        S["USD/INR change (ECB cross)"] = dict(con.execute(f"""with x as (select date, max(case when currency = 'INR' then per_eur end) / max(case when currency = 'USD' then per_eur end) r
                                                              from {T('ecb_fx')} group by 1) select date, r / lag(r) over (order by date) - 1 from x order by date""").fetchall())
    out = []
    for name, ser in S.items():
        x = np.array([ser.get(dd, np.nan) if ser.get(dd) is not None else np.nan for dd in d], float)
        for lab, y in (("gap", nxt_gap), ("day", nxt_day)):
            ok = np.isfinite(x) & np.isfinite(y) & (np.abs(y) < 0.2)
            if ok.sum() < 500:
                continue
            z = (x - np.nanmean(x[ok])) / np.nanstd(x[ok])
            b, tt, r2, n = nw_slope(np.where(ok, y, np.nan), z, 1)
            rho = spearman(x[ok], y[ok])
            add("us_overnight", f"{name} -> Nifty next {'opening gap' if lab == 'gap' else 'day'}", "bp per 1 sd", b * 1e4, tt, n)
            out.append(dict(name=name, target=lab, n=n, b_bp=round(b * 1e4, 1), t=round(tt, 2), r2=round(r2 * 100, 1), rho=round(rho, 3)))
    print("us_overnight", out, flush=True)
    return out


def bh(q=0.10):
    ps = [(i, r["p"]) for i, r in enumerate(RESULTS) if r["p"] is not None]
    ps.sort(key=lambda x: x[1])
    m = len(ps); cut = 0
    for k, (i, p) in enumerate(ps, 1):
        if p <= q * k / m:
            cut = k
    keep = {i for i, _ in ps[:cut]}
    for i, r in enumerate(RESULTS):
        r["fdr_pass"] = i in keep
    return m, cut


def main():
    panel()
    E = events()
    E += derivatives_events()
    PE = pead()
    X, SIG = cross_section()
    MODEL = combined(X, SIG)
    FY = factor_years(X)
    MC = momentum_crash(X)
    M = market_timing()
    MA = macro()
    C = calendar()
    HOL, DD = holidays_drawdowns()
    C["holiday"] = HOL
    AL = alt_panels()
    ON = overnight()
    VR, _, _ = vrp()
    SEC = sectors()
    LL = lead_lag()
    MON = monsoon()
    FP = fund_persistence()
    USO = us_overnight()
    m, cut = bh()
    # plain-language findings: survivors ranked by |t|
    fnd = sorted([r for r in RESULTS if r["fdr_pass"]], key=lambda r: -abs(r["t"] or 0))
    os.makedirs(os.path.join(WH, "quant_tests"), exist_ok=True)
    cols = ["family", "test", "metric", "value", "t", "p", "n", "fdr_pass"]
    pq.write_table(pa.table({c: [r.get(c) for r in RESULTS] for c in cols}), os.path.join(WH, "quant_tests", "all.parquet"), compression="zstd")
    asof = con.execute(f"select max(date) from ixc where index = 'Nifty 50'").fetchone()[0]
    for f_ in X:
        f_.pop("expr", None)
    J = dict(as_of=str(asof), tests=m, survivors=cut, q=0.10, events=E, factors=X, timing=M, macro=MA, calendar=C, alt=AL,
             pead=PE, model=MODEL, factor_years=FY, momentum_crash=MC, overnight=ON, vrp=VR, sectors=SEC, leadlag=LL, monsoon=MON, drawdowns=DD, funds=FP, us_overnight=USO,
             skipped=SKIPPED, findings=[{k: r[k] for k in ("family", "test", "metric", "value", "t", "n")} for r in fnd],
             all=[{k: r.get(k) for k in cols} for r in RESULTS],
             method=__doc__.strip())
    json.dump(J, open(os.path.join(ROOT, "site", "db", "quant_tests.json"), "w"), default=str, separators=(",", ":"))
    print("tests", m, "survive BH", cut)


if __name__ == "__main__":
    main()
