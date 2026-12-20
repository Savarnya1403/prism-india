#!/usr/bin/env python3
"""Correlations and sensitivities for Indian stocks. Output: site/db/corr.json, warehouse/stock_sensitivities.

Universe: the 500 most traded NSE company shares over the last year (ETFs excluded), split- and bonus-adjusted prices.
  1. Per stock (weekly returns): beta to the Nifty 50 (last 3 years and by calendar year), R^2, stock-specific volatility,
     closest peers by raw and by market-adjusted (residual) correlation.
  2. Sensitivities: weekly return beyond what the Nifty explains, per 1 sd weekly move in USD/INR (ECB), US VIX and OVX
     (Cboe), US 10-year yield (US Treasury), India VIX (NSE) and FII net index-futures buying (NSE), same week and next
     week; monthly beta to Brent (World Bank). Newey-West t; all p-values in one Benjamini-Hochberg pool (q = 10%).
  3. Hidden clusters: average-linkage clustering of residual correlations (last 3 years); clusters that span NSE industries.
  4. Correlation regime: average pairwise correlation of the 100 most traded stocks over rolling 26 weeks; does it
     predict the Nifty's next 13 weeks?
  5. Pairs trading (distance method, Gatev-Goetzmann-Rouwenhorst): every six months, the 20 closest same-industry pairs among
     stock-futures names over the prior 250 days; trade the next 125 days when the normalised spread exceeds 2 sd, exit when
     it crosses zero. Gross and after an assumed cost; shorting only where stock futures exist.
  6. Lead-lag inside industries: do the three most traded names lead their smaller peers the next day?
"""
import datetime as dt, importlib.util, json, math, os
import numpy as np, pyarrow as pa, pyarrow.parquet as pq
HERE = os.path.dirname(__file__)
spec = importlib.util.spec_from_file_location("tests", os.path.join(HERE, "tests.py"))
t = importlib.util.module_from_spec(spec); spec.loader.exec_module(t)
con, T, ex, nw_mean, nw_slope = t.con, t.T, t.ex, t.nw_mean, t.nw_slope
ROOT, WH = t.ROOT, t.WH
PAIR_COST = 0.01     # assumed round trip for a pair trade (two legs in and out): brokerage, STT, stamp duty, fees, impact
TESTS = []


def pval(x):
    return t.pval(x)


def bh(rows, key="p", q=0.10):
    ps = sorted([(i, r[key]) for i, r in enumerate(rows) if r.get(key) is not None], key=lambda x: x[1])
    m = len(ps); cut = 0
    for k, (_, p_) in enumerate(ps, 1):
        if p_ <= q * k / m:
            cut = k
    return {i for i, _ in ps[:cut]}, m, cut


def weekly(series_rows):
    """(date, value) -> {monday: mean value}"""
    d = {}
    for dd, v in series_rows:
        if v is None:
            continue
        w = dd - dt.timedelta(dd.weekday())
        d.setdefault(w, []).append(v)
    return {w: float(np.mean(v)) for w, v in d.items()}


def main():
    t.index_canon(); t.panel()
    liq = [r[0] for r in con.execute("select symbol from (select symbol, avg(value) v from pe where date >= current_date - 365 group by 1) order by v desc limit 500").fetchall()]
    rank = {s: i for i, s in enumerate(liq)}
    ind = dict(con.execute(f"select symbol, industry from {T('nse_industry')}").fetchall()) if ex("nse_industry") else {}
    names = dict(con.execute(f"select symbol, company from {T('nse_industry')}").fetchall()) if ex("nse_industry") else {}
    q = ",".join(f"'{s}'" for s in liq)
    rows = con.execute(f"select symbol, date_trunc('week', date) w, arg_max(ac, date) from adj where symbol in ({q}) and date >= '2015-12-28' group by 1, 2").fetchall()
    nf = con.execute("select date_trunc('week', date) w, arg_max(close, date) from ixc where index = 'Nifty 50' and date >= '2015-12-28' group by 1 order by 1").fetchall()
    W = sorted({(w.date() if hasattr(w, 'date') else w) for w, _ in nf})
    wi = {w: i for i, w in enumerate(W)}
    P = np.full((len(W), len(liq)), np.nan)
    for s, w, v in rows:
        w = w.date() if hasattr(w, 'date') else w
        if w in wi:
            P[wi[w], rank[s]] = v
    R = np.log(P[1:] / P[:-1])
    R[np.abs(R) > 0.7] = np.nan            # guard against an unadjusted corporate action
    npx = np.array([v for _, v in nf], float)
    RN = np.log(npx[1:] / npx[:-1])
    WK = W[1:]
    print("weekly matrix", R.shape, flush=True)
    # ---------------- 1. betas, peers
    last3 = np.array([w >= WK[-1] - dt.timedelta(days=3 * 365) for w in WK])
    per = {}
    resid = np.full_like(R, np.nan)
    for j, s in enumerate(liq):
        y = R[:, j]
        ok = np.isfinite(y) & last3
        if ok.sum() < 80:
            continue
        b, a = np.polyfit(RN[ok], y[ok], 1)
        e = y - (a + b * RN)
        resid[:, j] = e
        r2 = 1 - np.nanvar(e[ok]) / np.nanvar(y[ok])
        bh_ = {}
        for yr in range(2016, WK[-1].year + 1):
            m_ = np.isfinite(y) & np.array([w.year == yr for w in WK])
            if m_.sum() >= 30:
                bh_[yr] = round(float(np.polyfit(RN[m_], y[m_], 1)[0]), 2)
        per[s] = dict(name=names.get(s, s), industry=ind.get(s, ""), rank=rank[s] + 1, beta=round(float(b), 2), r2=round(float(r2) * 100, 0),
                      vol=round(float(np.nanstd(y[ok]) * math.sqrt(52) * 100), 1), idio=round(float(np.nanstd(e[ok]) * math.sqrt(52) * 100), 1), beta_hist=bh_, factors={})
    syms = [s for s in liq if s in per]
    idx = [liq.index(s) for s in syms]
    E = resid[np.ix_(last3, idx)]; Y = R[np.ix_(last3, idx)]
    def cmat(X):
        Z = (X - np.nanmean(X, 0)) / np.nanstd(X, 0)
        Z = np.where(np.isfinite(Z), Z, 0.0)
        n = np.isfinite(X).astype(float)
        cnt = n.T @ n
        C = (Z.T @ Z) / np.maximum(cnt, 1)
        C[cnt < 60] = np.nan
        return C
    CR, CE = cmat(Y), cmat(E)
    for a, s in enumerate(syms):
        for key, C in (("peers", CE), ("peers_raw", CR)):
            row = C[a].copy(); row[a] = np.nan
            o = [i for i in np.argsort(-np.nan_to_num(row, nan=-9))[:8] if np.isfinite(row[i])]
            per[s][key] = [[syms[i], round(float(row[i]), 2)] for i in o]
    # most correlated pairs overall (residual) and the most negatively correlated
    iu = np.triu_indices(len(syms), 1)
    vals = CE[iu]
    ordr = np.argsort(-np.nan_to_num(vals, nan=-9))
    top_pairs = [[syms[iu[0][k]], syms[iu[1][k]], round(float(vals[k]), 2), ind.get(syms[iu[0][k]], ""), ind.get(syms[iu[1][k]], "")] for k in ordr[:40]]
    neg = [[syms[iu[0][k]], syms[iu[1][k]], round(float(vals[k]), 2), ind.get(syms[iu[0][k]], ""), ind.get(syms[iu[1][k]], "")] for k in np.argsort(np.nan_to_num(vals, nan=9))[:15]]
    # ---------------- 3. clusters (average linkage on residual correlation, stop below 0.30)
    D = np.nan_to_num(CE, nan=0.0)
    groups = [[i] for i in range(len(syms))]
    S = D.copy(); np.fill_diagonal(S, -9)
    sizes = np.ones(len(syms))
    active = np.ones(len(syms), bool)
    while True:
        Sm = np.where(np.outer(active, active), S, -9)
        k = np.argmax(Sm); i, j = divmod(k, len(syms))
        if Sm[i, j] < 0.30:
            break
        # merge j into i (average linkage)
        S[i, :] = (S[i, :] * sizes[i] + S[j, :] * sizes[j]) / (sizes[i] + sizes[j]); S[:, i] = S[i, :]; S[i, i] = -9
        sizes[i] += sizes[j]; groups[i] += groups[j]; active[j] = False; S[j, :] = -9; S[:, j] = -9
    clusters = []
    for i in np.where(active)[0]:
        g = groups[i]
        if len(g) < 3:
            continue
        mem = [syms[x] for x in g]
        inds = {}
        for m_ in mem:
            inds[ind.get(m_, "Unclassified")] = inds.get(ind.get(m_, "Unclassified"), 0) + 1
        sub = CE[np.ix_(g, g)]
        avgc = float(np.nanmean(sub[np.triu_indices(len(g), 1)]))
        clusters.append(dict(size=len(g), avg_corr=round(avgc, 2), members=sorted(mem, key=lambda m_: rank[m_]),
                             industries=sorted(inds.items(), key=lambda x: -x[1]), cross=len(inds) > 1))
    clusters.sort(key=lambda c: (-c["avg_corr"]))
    for c in clusters:
        for m_ in c["members"]:
            per[m_]["cluster"] = clusters.index(c) + 1
    print("clusters", len(clusters), [(c["size"], c["avg_corr"]) for c in clusters[:8]], flush=True)
    # ---------------- 2. sensitivities
    F = {}
    def wchg(rows, log=True):
        lv = weekly(rows); ks = sorted(lv)
        return {ks[i]: (math.log(lv[ks[i]] / lv[ks[i - 1]]) if log else lv[ks[i]] - lv[ks[i - 1]]) for i in range(1, len(ks)) if (ks[i] - ks[i - 1]).days == 7 and (not log or lv[ks[i - 1]] > 0)}
    if ex("ecb_fx"):
        F["USD/INR"] = wchg(con.execute(f"select date, max(case when currency = 'INR' then per_eur end) / max(case when currency = 'USD' then per_eur end) from {T('ecb_fx')} where date >= '2015-12-01' group by 1").fetchall())
    if ex("cboe_vol"):
        F["US VIX"] = wchg(con.execute(f"select date, close from {T('cboe_vol')} where index = 'VIX' and date >= '2015-12-01'").fetchall())
        F["Oil volatility (OVX)"] = wchg(con.execute(f"select date, close from {T('cboe_vol')} where index = 'OVX' and date >= '2015-12-01'").fetchall())
    if ex("us_treasury_yields"):
        F["US 10-year yield"] = wchg(con.execute(f"select date, yield_pct from {T('us_treasury_yields')} where tenor = '10 Yr' and date >= '2015-12-01'").fetchall(), log=False)
    F["India VIX"] = wchg(con.execute("select date, close from ixc where index = 'India VIX' and date >= '2015-12-01'").fetchall())
    if ex("nse_fii_stats"):
        fr = con.execute(f"select date, buy_value_cr - sell_value_cr from {T('nse_fii_stats')} where product = 'Index Futures'").fetchall()
        d = {}
        for dd, v in fr:
            w = dd - dt.timedelta(dd.weekday()); d[w] = d.get(w, 0) + (v or 0)
        F["FII index-futures net buying"] = d
    FN = list(F)
    for fname, fs in F.items():
        x = np.array([fs.get(w, np.nan) for w in WK], float)
        okx = np.isfinite(x)
        mu, sd = np.nanmean(x), np.nanstd(x)
        z = (x - mu) / sd
        for j, s in enumerate(liq):
            if s not in per:
                continue
            y = R[:, j]
            ok = okx & np.isfinite(y)
            if ok.sum() < 150:
                continue
            bm = np.polyfit(RN[ok], y[ok], 1)
            e = np.where(ok, y - np.polyval(bm, RN), np.nan)
            b, tt, _, n = nw_slope(e, z, 2)
            e1 = np.r_[e[1:], np.nan]
            bl, tl, _, nl = nw_slope(e1, z, 2)
            per[s]["factors"][fname] = [round(b * 100, 2), round(tt, 2), None if bl is None else round(bl * 100, 2), None if tl is None else round(tl, 2)]
            TESTS.append(dict(symbol=s, factor=fname, timing="same week", b=b * 100, t=tt, n=n, p=pval(tt)))
            if tl is not None:
                TESTS.append(dict(symbol=s, factor=fname, timing="next week", b=bl * 100, t=tl, n=nl, p=pval(tl)))
    if ex("wb_pinksheet"):
        br = dict(con.execute(f"select month, price from {T('wb_pinksheet')} where commodity = 'Crude oil, Brent'").fetchall())
        bm_ = sorted(br); brr = {bm_[i]: math.log(br[bm_[i]] / br[bm_[i - 1]]) for i in range(1, len(bm_))}
        mp = {}
        for s, m, c in con.execute(f"select symbol, strftime(date, '%Y-%m'), arg_max(ac, date) from adj where symbol in ({q}) and date >= '2015-12-01' group by 1, 2").fetchall():
            mp.setdefault(s, {})[m] = c
        nm = dict(con.execute("select strftime(date, '%Y-%m'), arg_max(close, date) from ixc where index = 'Nifty 50' group by 1").fetchall())
        for s in per:
            ms = sorted(mp.get(s, {}))
            ret = {ms[i]: math.log(mp[s][ms[i]] / mp[s][ms[i - 1]]) - math.log(nm[ms[i]] / nm[ms[i - 1]]) for i in range(1, len(ms)) if ms[i] in nm and ms[i - 1] in nm}
            com = [m for m in ret if m in brr]
            if len(com) >= 36:
                b, tt, _, n = nw_slope(np.array([ret[m] for m in com]), np.array([brr[m] for m in com]), 2)
                per[s]["factors"]["Brent (monthly beta)"] = [round(b, 3), round(tt, 2), None, None]
                TESTS.append(dict(symbol=s, factor="Brent (monthly beta)", timing="same month", b=b, t=tt, n=n, p=pval(tt)))
        FN.append("Brent (monthly beta)")
    keep, m_tests, cut = bh(TESTS)
    surv = sorted([TESTS[i] for i in keep], key=lambda r: -abs(r["t"]))
    print("sensitivity tests", m_tests, "survive", cut, flush=True)
    # industry heatmap: average same-week sensitivity and share of stocks with |t| >= 2
    heat = {}
    for s, d in per.items():
        if not d["industry"]:
            continue
        for f, v in d["factors"].items():
            heat.setdefault(d["industry"], {}).setdefault(f, []).append(v)
    heatmap = []
    for i_, fd in sorted(heat.items()):
        row = dict(industry=i_, n=len([s for s in per if per[s]["industry"] == i_]))
        for f in FN:
            v = fd.get(f, [])
            row[f] = [round(float(np.mean([x[0] for x in v])), 3), round(float(np.mean([abs(x[1]) >= 2 for x in v])) * 100, 0)] if v else None
        heatmap.append(row)
    # beta movers
    movers = []
    for s, d in per.items():
        h = d["beta_hist"]; ys = sorted(h)
        if len(ys) >= 6:
            early = np.mean([h[y] for y in ys[:3]]); late = np.mean([h[y] for y in ys[-2:]])
            movers.append([s, d["industry"], round(float(early), 2), round(float(late), 2), round(float(late - early), 2)])
    movers.sort(key=lambda r: r[4])
    # ---------------- 4. correlation regime (top 100)
    top = [liq.index(s) for s in syms[:100]]
    reg = []
    for i in range(26, len(WK) + 1):
        X = R[i - 26:i][:, top]
        ok = np.isfinite(X).sum(0) >= 22
        X = X[:, ok]
        if X.shape[1] < 50:
            continue
        X = np.where(np.isfinite(X), X, np.nanmean(X, 0))
        C = np.corrcoef(X.T)
        avgc = float(np.nanmean(C[np.triu_indices(C.shape[0], 1)]))
        disp = float(np.nanmean(np.nanstd(R[i - 4:i][:, top], axis=1)))
        reg.append((WK[i - 1], avgc, disp))
    rw = [r[0] for r in reg]; rc = np.array([r[1] for r in reg])
    cum = np.r_[0, np.cumsum(RN)]
    fwd = []
    for w in rw:
        i = WK.index(w) + 1
        fwd.append(cum[i + 13] - cum[i] if i + 13 < len(cum) else np.nan)
    fwd = np.array(fwd)
    z = (rc - rc.mean()) / rc.std()
    b, tt, r2, n = nw_slope(fwd, z, 13)
    okf = np.isfinite(fwd)
    qs = np.quantile(rc[okf], [0.2, 0.4, 0.6, 0.8]); qb = np.searchsorted(qs, rc[okf], side="right")
    regime = dict(series=[[str(w), round(c, 3), round(d * 100, 2)] for w, c, d in reg], latest=round(float(rc[-1]), 3), pct=round(float((rc < rc[-1]).mean()) * 100, 0),
                  b13=round(b * 100, 2), t13=round(tt, 2), q13=[round(float(np.mean(fwd[okf][qb == k])) * 100, 2) for k in range(5)], n=n)
    TESTS_regime = dict(test="Average pairwise correlation -> next 13-week Nifty", b=b * 100, t=tt, n=n)
    print("regime", regime["latest"], regime["pct"], regime["b13"], regime["t13"], flush=True)
    # ---------------- 6. lead-lag within industries (daily)
    con.execute(f"create or replace temp table dl as select symbol, date, ar from pe where symbol in ({q}) and date >= '2016-01-01'")
    ll = []
    allx, ally = [], []
    for i_ in sorted({per[s]['industry'] for s in per if per[s]['industry']}):
        mem = sorted([s for s in per if per[s]["industry"] == i_], key=lambda s: rank[s])
        if len(mem) < 8:
            continue
        lead, fol = mem[:3], mem[3:]
        rows_ = con.execute(f"""select date, avg(case when symbol in ({",".join("'" + x + "'" for x in lead)}) then ar end), avg(case when symbol in ({",".join("'" + x + "'" for x in fol)}) then ar end)
                                from dl group by 1 order by 1""").fetchall()
        a_ = np.array([r[1] if r[1] is not None else np.nan for r in rows_]); f_ = np.array([r[2] if r[2] is not None else np.nan for r in rows_])
        x = a_[:-1]; y = f_[1:]
        b1, t1, _, n1 = nw_slope(y, x, 2)
        b2, t2, _, _ = nw_slope(a_[1:], f_[:-1], 2)
        if b1 is None:
            continue
        ll.append(dict(industry=i_, leaders=lead, followers=len(fol), b=round(b1, 3), t=round(t1, 2), rev_b=round(b2, 3), rev_t=round(t2, 2), n=n1))
        TESTS.append(dict(symbol="", factor=f"Lead-lag: {i_} leaders -> followers next day", timing="next day", b=b1, t=t1, n=n1, p=pval(t1)))
    ll.sort(key=lambda r: -r["t"])
    print("leadlag", [(r["industry"], r["b"], r["t"]) for r in ll[:6]], flush=True)
    # ---------------- 5. pairs trading
    pairs = pairs_trading(liq, ind, rank)
    # ---------------- save
    os.makedirs(os.path.join(WH, "stock_sensitivities"), exist_ok=True)
    cols = ["symbol", "factor", "timing", "b", "t", "n", "p"]
    pq.write_table(pa.table({c: [r.get(c) for r in TESTS] for c in cols}), os.path.join(WH, "stock_sensitivities", "all.parquet"), compression="zstd")
    out = dict(as_of=str(WK[-1]), universe=len(per), weeks=int(last3.sum()), factors=FN, stocks=per, top_pairs=top_pairs, neg_pairs=neg, clusters=clusters,
               sens=dict(tests=m_tests, survivors=cut, top=[dict(symbol=r["symbol"], name=names.get(r["symbol"], r["symbol"]), industry=ind.get(r["symbol"], ""), factor=r["factor"], timing=r["timing"],
                                                                b=round(r["b"], 3), t=round(r["t"], 2), n=r["n"]) for r in surv[:80]]),
               heatmap=heatmap, beta_movers=dict(up=movers[-15:][::-1], down=movers[:15]), regime=regime, leadlag=ll, pairs=pairs, method=__doc__.strip())
    json.dump(out, open(os.path.join(ROOT, "site", "db", "corr.json"), "w"), default=str, separators=(",", ":"))
    print("corr.json", os.path.getsize(os.path.join(ROOT, "site", "db", "corr.json")) // 1024, "KB")


def pairs_trading(liq, ind, rank):
    top = liq[:300]
    q = ",".join(f"'{s}'" for s in top)
    rows = con.execute(f"select symbol, date, ac from adj where symbol in ({q}) and date >= '2013-01-01' order by date").fetchall()
    D = sorted({r[1] for r in rows}); di = {d: i for i, d in enumerate(D)}
    si = {s: i for i, s in enumerate(top)}
    P = np.full((len(D), len(top)), np.nan)
    for s, d, v in rows:
        P[di[d], si[s]] = v
    fo = {}
    if ex("nse_fo"):
        for s, y, h in con.execute(f"select symbol, year(date), (month(date) > 6)::int from {T('nse_fo')} where instrument in ('FUTSTK', 'STF') and date >= '2013-01-01' group by 1, 2, 3").fetchall():
            fo.setdefault((y, h), set()).add(s)
    daily = np.zeros(len(D)); used = np.zeros(len(D)); trades = []
    starts = [i for i in range(250, len(D) - 1) if (D[i].month in (1, 7)) and (D[i - 1].month not in (1, 7))]
    for st in starts:
        f0, f1, t1 = st - 250, st, min(st + 125, len(D) - 1)
        key = (D[st].year, int(D[st].month > 6))
        elig = [s for s in top if s in fo.get(key, set()) and ind.get(s) and np.isfinite(P[f0:f1, si[s]]).all()]
        if len(elig) < 20:
            continue
        N = {s: P[f0:f1, si[s]] / P[f0, si[s]] for s in elig}
        cand = []
        for a in range(len(elig)):
            for b in range(a + 1, len(elig)):
                sa, sb = elig[a], elig[b]
                if ind.get(sa) != ind.get(sb):
                    continue
                d_ = N[sa] - N[sb]
                cand.append((float((d_ ** 2).sum()), sa, sb, float(d_.std())))
        cand.sort()
        for ssd, sa, sb, sig in cand[:20]:
            pa_ = P[f1:t1 + 1, si[sa]] / P[f0, si[sa]]; pb_ = P[f1:t1 + 1, si[sb]] / P[f0, si[sb]]
            if not (np.isfinite(pa_).all() and np.isfinite(pb_).all()):
                continue
            sp = pa_ - pb_
            pos, entry = 0, None
            for k in range(1, len(sp)):
                ra = pa_[k] / pa_[k - 1] - 1; rb = pb_[k] / pb_[k - 1] - 1
                if pos != 0:
                    r = (rb - ra) if pos == 1 else (ra - rb)        # pos 1: short A, long B
                    daily[f1 + k] += r; used[f1 + k] += 1
                    if (pos == 1 and sp[k] <= 0) or (pos == -1 and sp[k] >= 0) or k == len(sp) - 1:
                        cumr = (pb_[k] / pb_[entry] - pa_[k] / pa_[entry]) if pos == 1 else (pa_[k] / pa_[entry] - pb_[k] / pb_[entry])
                        trades.append(dict(a=sa, b=sb, industry=ind.get(sa), start=str(D[f1 + entry]), end=str(D[f1 + k]), days=k - entry, ret=cumr, converged=k != len(sp) - 1))
                        pos = 0
                        continue
                if pos == 0 and k < len(sp) - 1:
                    if sp[k] > 2 * sig:
                        pos, entry = 1, k
                    elif sp[k] < -2 * sig:
                        pos, entry = -1, k
    if not trades:
        return None
    # portfolio: committed capital = 20 pairs per window; daily return = sum of open-pair returns / 20
    port = daily / 20.0
    act = [i for i in range(len(D)) if D[i] >= D[starts[0]]]
    x = port[act]
    m, tt = nw_mean(list(x), 5)
    n_tr = len(trades); yrs = len(act) / 250
    cost_ann = n_tr / yrs * PAIR_COST / 20
    ann = ((1 + x).prod() ** (250 / len(x)) - 1) * 100
    eq = np.cumprod(1 + x)
    rets = np.array([tr["ret"] for tr in trades])
    by_y = {}
    for i, v in zip(act, x):
        by_y.setdefault(D[i].year, 1.0); by_y[D[i].year] *= 1 + v
    TESTS.append(dict(symbol="", factor="Pairs trading (distance method), committed capital", timing="daily", b=m * 100, t=tt, n=len(x), p=pval(tt)))
    out = dict(trades=n_tr, windows=len(starts), ann_gross=round(ann, 1), ann_net=round(ann - cost_ann * 100, 1), t=round(tt, 2),
               sharpe=round(float(x.mean() / x.std() * math.sqrt(250)), 2), maxdd=round(float((eq / np.maximum.accumulate(eq) - 1).min()) * 100, 1),
               avg_trade=round(float(rets.mean()) * 100, 2), win=round(float((rets > 0).mean()) * 100, 0), converged=round(float(np.mean([tr["converged"] for tr in trades])) * 100, 0),
               avg_days=round(float(np.mean([tr["days"] for tr in trades])), 0), cost=PAIR_COST,
               by_year=[[y, round((v - 1) * 100, 1)] for y, v in sorted(by_y.items())],
               curve=[[str(D[act[i]]), round(float(eq[i]), 4)] for i in range(0, len(act), 5)],
               by_industry=sorted([[k, len(v), round(float(np.mean(v)) * 100, 2), round(float(np.mean(np.array(v) > 0)) * 100, 0)] for k, v in
                                   {i_: [tr["ret"] for tr in trades if tr["industry"] == i_] for i_ in {tr["industry"] for tr in trades}}.items() if len(v) >= 10], key=lambda r: -r[2]),
               recent=sorted(trades, key=lambda tr: tr["start"])[-20:])
    for r in out["recent"]:
        r["ret"] = round(r["ret"] * 100, 2)
    print("pairs", {k: v for k, v in out.items() if k not in ("curve", "recent", "by_year", "by_industry")}, flush=True)
    return out


if __name__ == "__main__":
    main()
