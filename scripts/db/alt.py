#!/usr/bin/env python3
"""Alternative data: attention, apps and news, from public APIs.

- Wikipedia daily pageviews (Wikimedia REST API) for NIFTY 100 companies' English articles,
  article titles resolved with the MediaWiki search API.
- Apple App Store India charts (Apple Marketing Tools RSS): top free, top paid apps.
- GDELT DOC 2.0: 3-month daily news volume and average tone for NIFTY 50 companies
  (paced at one request every 6 s as GDELT asks; failures are recorded, not retried aggressively).
Output: data/db/alt.json
"""
import csv, datetime as dt, json, os, re, subprocess, time, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UA = "PRISM-India-research/1.0 (public data catalogue; contact via repository)"
OUT = os.path.join(ROOT, "data", "db", "alt.json")


def get(url, tries=3, sleep=0.2):
    for i in range(tries):
        r = subprocess.run(["curl", "-sS", "-L", "-m", "60", "-A", UA, url], capture_output=True, text=True)
        time.sleep(sleep)
        try:
            return json.loads(r.stdout)
        except Exception:
            time.sleep(2 * (i + 1))
    return None


def nifty(n):
    url = f"https://www.niftyindices.com/IndexConstituent/ind_nifty{n}list.csv"
    path = os.path.join(ROOT, "data", "sources", f"nifty{n}.csv")
    subprocess.run(["curl", "-sS", "-L", "-m", "60", "-A", "Mozilla/5.0", "-o", path, url], check=True)
    return list(csv.DictReader(open(path, encoding="utf-8-sig")))


OVERRIDE = {"Coal India Ltd.": "Coal India", "Mahindra & Mahindra Ltd.": "Mahindra & Mahindra"}
REJECT = {"Bajaj Group", "Bosch (company)", "Coal in India", "HDFC Life|HDFC Asset Management Company Ltd.", "Mahindra Last Mile Mobility Limited",
          "Shriram Group", "Siemens", "Solar power in India"}


def wiki_title(company):
    if company in OVERRIDE:
        return OVERRIDE[company]
    t = _wiki_title(company)
    if t in REJECT or f"{t}|{company}" in REJECT:
        return None
    return t


def _wiki_title(company):
    q = company.replace(" Ltd.", "").replace(" Limited", "").replace(" Ltd", "")
    d = get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(dict(action="query", list="search", srsearch=q + " company India", srlimit=1, format="json")))
    hits = (d or {}).get("query", {}).get("search", [])
    if not hits:
        return None
    t = hits[0]["title"]
    words = [w for w in re.findall(r"[A-Za-z]+", q) if len(w) > 2 and w.lower() not in ("and", "the", "of", "company", "corporation", "limited", "ltd")]
    # guard against parent-company or unrelated articles
    if "India" in q and "India" not in t and "Indian" not in t:
        return None
    if not words or words[0].lower() not in t.lower():
        return None
    if any(x in t for x in ("(disambiguation)", "List of")):
        return None
    return t


def main():
    old = json.load(open(OUT)) if os.path.exists(OUT) else {}
    end = dt.date.today() - dt.timedelta(1)
    start = end - dt.timedelta(730)
    n100 = nifty("100")
    n50 = {r["Symbol"] for r in nifty("50")}
    attention = []
    for r in n100:
        title = wiki_title(r["Company Name"])
        if not title:
            continue
        art = urllib.parse.quote(title.replace(" ", "_"), safe="")
        d = get(f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/{art}/daily/{start:%Y%m%d}/{end:%Y%m%d}")
        items = (d or {}).get("items", [])
        if not items:
            continue
        attention.append(dict(symbol=r["Symbol"], company=r["Company Name"], industry=r["Industry"], article=title,
                              start=items[0]["timestamp"][:8], views=[x["views"] for x in items]))
        print("wiki", r["Symbol"], title, len(items), flush=True)
    apps = {}
    for chart in ("top-free", "top-paid"):
        d = get(f"https://rss.applemarketingtools.com/api/v2/in/apps/{chart}/100/apps.json")
        if d:
            apps[chart] = dict(updated=d["feed"].get("updated"), apps=[dict(rank=i + 1, name=a["name"], developer=a.get("artistName"), genre=(a.get("genres") or [{}])[0].get("name") if a.get("genres") else None, url=a.get("url")) for i, a in enumerate(d["feed"]["results"])])
    hist = old.get("apps_history", [])
    if apps.get("top-free"):
        hist = [h for h in hist if h["date"] != end.isoformat()] + [dict(date=dt.date.today().isoformat(), top_free=[a["name"] for a in apps["top-free"]["apps"]])]
    news, news_err = [], []
    for r in ([] if os.environ.get("SKIP_NEWS") else n100):
        if r["Symbol"] not in n50:
            continue
        q = '"' + r["Company Name"].replace(" Ltd.", "").replace(" Limited", "") + '"'
        base = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode(dict(query=q + " sourcecountry:IN", timespan="3months", format="json"))
        vol = get(base + "&mode=timelinevolraw", tries=1, sleep=6)
        if vol is None and len(news_err) >= 3 and not news:
            news_err.append(r["Symbol"]); print("gdelt throttled; stopping news pull", flush=True); break
        tone = get(base + "&mode=timelinetone", tries=1, sleep=6)
        if not vol or not tone:
            news_err.append(r["Symbol"]); continue
        v = {x["date"][:8]: x["value"] for x in vol["timeline"][0]["data"]}
        t = {x["date"][:8]: x["value"] for x in tone["timeline"][0]["data"]}
        days = sorted(v)
        news.append(dict(symbol=r["Symbol"], company=r["Company Name"], days=days, articles=[v[d] for d in days], tone=[round(t.get(d, 0), 3) for d in days]))
        print("gdelt", r["Symbol"], len(days), flush=True)
    if not news and old.get("news"):
        news = old["news"]
    json.dump(dict(generated_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                   attention=dict(source="Wikimedia pageviews API (en.wikipedia, user agent)", end=end.isoformat(), companies=attention),
                   apps=dict(source="Apple Marketing Tools RSS, India storefront", charts=apps), apps_history=hist[-120:],
                   news=dict(source="GDELT DOC 2.0 API, sourcecountry:IN, 3 months", companies=news, failed=news_err)),
              open(OUT, "w"), separators=(",", ":"))
    print("attention", len(attention), "apps", {k: len(v["apps"]) for k, v in apps.items()}, "news", len(news), "news failed", len(news_err))


if __name__ == "__main__":
    main()
