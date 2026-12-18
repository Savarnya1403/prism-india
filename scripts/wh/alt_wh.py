#!/usr/bin/env python3
"""Alternative-data warehouse tables.

wiki_map       company -> English Wikipedia article, accepted only when BOTH checks pass:
               (1) Wikidata links the article's item to the company by NSE ticker, BSE scrip code
                   (mapped to ISIN through BSE's bhavcopy) or ISIN; and
               (2) the article title matches the company name (first significant word; companies
                   named "... India" must map to a title containing India/Indian; group pages rejected).
wiki_views     daily user page views, 2 years, for every accepted article (Wikimedia REST API)
app_charts     Apple's India App Store charts (top free / top grossing, 14 genres), snapshot per run
"""
import datetime as dt, json, os, re, subprocess, time, urllib.parse
import duckdb
from common import WH, write_parquet

UA = "PRISM-India-research/1.0 (public data catalogue; contact via repository)"


def get(url, tries=3, pause=0.15):
    for i in range(tries):
        r = subprocess.run(["curl", "-sS", "-L", "-m", "90", "-A", UA, url], capture_output=True, text=True)
        time.sleep(pause)
        try:
            return json.loads(r.stdout)
        except Exception:
            time.sleep(5 * (i + 1))
    return None


def sparql(q):
    return get("https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q, "format": "json"}), tries=4, pause=2)["results"]["bindings"]


STOP = {"the", "of", "and", "ltd", "limited", "india", "indian", "company", "corporation", "co", "industries", "&"}


def name_ok(company, title):
    t = title.replace("_", " ")
    if re.search(r"\bGroup\b|disambiguation|^List of", t):
        return False
    if re.search(r"\bIndia\b", company, re.I) and not re.search(r"\bIndia(n)?\b", t):
        return False
    words = [w for w in re.findall(r"[A-Za-z0-9']+", company) if w.lower() not in STOP]
    return bool(words) and words[0].lower() in t.lower()


def wiki():
    import csv, glob, io, zipfile
    from common import RAW
    cm = sorted(glob.glob(os.path.join(RAW, "nse", "cm_2*.zip")))[-1]
    z = zipfile.ZipFile(cm)
    nse = [(r["TckrSymb"], r["ISIN"]) for r in csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8")) if r["SctySrs"] == "EQ"]
    bf = sorted(glob.glob(os.path.join(RAW, "bse", "bse_2*.csv")))[-1]
    bse = [(r["FinInstrmId"], r["ISIN"], r["FinInstrmNm"]) for r in csv.DictReader(open(bf, encoding="utf-8", errors="ignore"))]
    isin_by_nse = {s: i for s, i in nse}
    isin_by_bse = {c: i for c, i, _ in bse}
    name_by_isin = {i: n for _, i, n in bse}
    nse_by_isin = {i: s for s, i in nse}
    links = sparql('SELECT ?item ?ticker ?article ?ex WHERE { ?ex rdfs:label ?l . VALUES ?l { "National Stock Exchange of India"@en "Bombay Stock Exchange"@en } '
                   '?item p:P414 ?st . ?st ps:P414 ?ex . ?st pq:P249 ?ticker . ?article schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> . }')
    links2 = sparql('SELECT ?item ?isin ?article WHERE { ?item wdt:P946 ?isin . FILTER(STRSTARTS(?isin, "INE")) ?article schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> . }')
    cand = {}
    for b in links:
        t = b["ticker"]["value"].strip()
        isin = isin_by_nse.get(t) or isin_by_bse.get(t)
        if isin:
            cand.setdefault(isin, set()).add((b["article"]["value"].rsplit("/", 1)[-1], "wikidata:P414+P249"))
    for b in links2:
        cand.setdefault(b["isin"]["value"], set()).add((b["article"]["value"].rsplit("/", 1)[-1], "wikidata:P946"))
    rows = []
    for isin, arts in cand.items():
        company = name_by_isin.get(isin, "")
        ok = sorted({a for a, _ in arts if company and name_ok(company, urllib.parse.unquote(a))})
        if len(ok) == 1:  # ambiguous (several passing articles) are dropped
            rows.append(dict(isin=isin, nse_symbol=nse_by_isin.get(isin), company=company, article=urllib.parse.unquote(ok[0]).replace("_", " "),
                             evidence=";".join(sorted({e for a, e in arts if a == ok[0] or urllib.parse.unquote(a) == ok[0]}))))
    write_parquet("wiki_map", "all", {k: [r[k] for r in rows] for k in ("isin", "nse_symbol", "company", "article", "evidence")})
    print("wiki_map candidates", len(cand), "accepted", len(rows), flush=True)
    end = dt.date.today() - dt.timedelta(1); start = end - dt.timedelta(730)
    d_, i_, v_ = [], [], []
    for r in rows:
        art = urllib.parse.quote(r["article"].replace(" ", "_"), safe="")
        j = get(f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/{art}/daily/{start:%Y%m%d}/{end:%Y%m%d}")
        for x in (j or {}).get("items", []):
            d_.append(dt.date(int(x["timestamp"][:4]), int(x["timestamp"][4:6]), int(x["timestamp"][6:8]))); i_.append(r["isin"]); v_.append(x["views"])
    write_parquet("wiki_views", "all", {"date": d_, "isin": i_, "views": v_})
    print("wiki_views rows", len(v_), flush=True)


GENRES = {"All": None, "Finance": 6015, "Shopping": 6024, "Food & Drink": 6023, "Travel": 6003, "Entertainment": 6016, "Games": 6014, "Lifestyle": 6012,
          "Business": 6000, "Health & Fitness": 6013, "Education": 6017, "Social Networking": 6005, "Productivity": 6007, "News": 6009}


def apps():
    today = dt.date.today()
    rows = []
    for chart in ("topfreeapplications", "topgrossingapplications"):
        for g, gid in GENRES.items():
            url = f"https://itunes.apple.com/in/rss/{chart}/limit=100{'/genre=' + str(gid) if gid else ''}/json"
            j = get(url, pause=1)
            for k, e in enumerate(((j or {}).get("feed") or {}).get("entry") or []):
                rows.append(dict(date=today, chart=chart.replace("applications", ""), genre=g, rank=k + 1, app=e["im:name"]["label"], developer=e.get("im:artist", {}).get("label"),
                                 category=e.get("category", {}).get("attributes", {}).get("label"), app_id=e.get("id", {}).get("attributes", {}).get("im:id")))
    write_parquet("app_charts", today.isoformat(), {k: [r[k] for r in rows] for k in ("date", "chart", "genre", "rank", "app", "developer", "category", "app_id")})
    print("app_charts", len(rows), flush=True)


def views_only(pause=1.0):
    """Re-pull page views for the saved verified map (used when Wikimedia throttles mid-run)."""
    import pyarrow.parquet as pq
    m = pq.read_table(os.path.join(WH, "wiki_map", "all.parquet")).to_pylist()
    end = dt.date.today() - dt.timedelta(1); start = end - dt.timedelta(730)
    d_, i_, v_, miss = [], [], [], 0
    for r in m:
        art = urllib.parse.quote(r["article"].replace(" ", "_"), safe="")
        j = get(f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/{art}/daily/{start:%Y%m%d}/{end:%Y%m%d}", tries=2, pause=pause)
        items = (j or {}).get("items", [])
        miss += not items
        for x in items:
            d_.append(dt.date(int(x["timestamp"][:4]), int(x["timestamp"][4:6]), int(x["timestamp"][6:8]))); i_.append(r["isin"]); v_.append(x["views"])
    write_parquet("wiki_views", "all", {"date": d_, "isin": i_, "views": v_})
    print("wiki_views rows", len(v_), "articles missing", miss, flush=True)


if __name__ == "__main__":
    import sys
    if "views" in sys.argv:
        views_only()
    else:
        apps()
        wiki()
