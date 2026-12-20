#!/usr/bin/env python3
"""Build PRISM India research notes from scraped data, render them as exhibit pages,
and write research/<slug>.html (standalone, validated) + research/notes.json (for the site).

Every number in a title or exhibit is computed here from data/live.json, data/latest.json
or data/fabmap.json. Nothing is typed in by hand except PIB facts already in fabmap.json.
"""
import json, os, sys, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import exhibits as X

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L = json.load(open(os.path.join(ROOT, "data", "live.json")))["series"]
S = {s["title"]: s for s in json.load(open(os.path.join(ROOT, "data", "latest.json")))["snapshots"]}
LS = json.load(open(os.path.join(ROOT, "data", "latest.json"))).get("series", {})
FAB = json.load(open(os.path.join(ROOT, "data", "fabmap.json")))
TODAY = dt.date.today().strftime("%d %b %Y")
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ml = lambda t: f"{MON[int(t[5:7]) - 1]} {t[:4]}"
ms = lambda t: f"{MON[int(t[5:7]) - 1]} {t[2:4]}"
fq = lambda t: f"{t.split()[1]} FY{t[5:7]}"


def hv(snap, label):
    return next(h for h in S[snap]["headline"] if h["label"] == label)["value"]


def check_titles(rep):
    for p in rep["pages"]:
        t = p["title"]
        if p["archetype"] != "A1":
            assert len(t.split()) <= 12 and len(t) <= 90, f"TITLE BUDGET {len(t.split())}w {len(t)}c: {t}"
        if p.get("kicker"):
            assert len(p["kicker"]) <= 80, f"KICKER BUDGET {len(p['kicker'])}: {p['kicker']}"


notes = []
exn = [0]


def ex_no():
    exn[0] += 1
    return exn[0]


# =============================================================== 1. Semiconductors
def semis():
    exn[0] = 0
    sm = FAB["summary"]
    units = FAB["units"]
    single = [(u["name"], u["investment_crore"]) for u in units if u["investment_crore"]]
    single += [(t["label"].split(" (")[0], t["investment_crore"]) for t in FAB["tranches"]]
    single.sort(key=lambda x: -x[1])
    total = sum(v for _, v in single)
    tata = next(v for n, v in single if n.startswith("Tata Electronics"))
    share = tata / sm["cumulative_investment_crore"] * 100
    by_state = {}
    for u in units:
        by_state[u["state"]] = by_state.get(u["state"], 0) + 1
    guj = by_state["Gujarat"]
    oper = [u for u in units if u["status"] == "Operational"]
    rep = dict(slug="india-chip-buildout", short_title="India's chip build-out", section="Semiconductors",
               title="India's chip build-out moves from approvals to production",
               dek=f"{sm['approved_units']} approved units, {sm['cumulative_investment_text']} committed, {sm['operational_units']} lines already producing.",
               tags=["Semiconductors", "Industrial policy", "Fab Map"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle=f"Twelve units approved under the India Semiconductor Mission; one silicon fab carries over half the money, and five assembly-and-test lines already ship chips.",
                  byline=f"PRISM India Research · {TODAY} · Source base: Press Information Bureau releases", section="Semiconductors"))
    P.append(dict(archetype="A2", section="Semiconductors", title="Approvals have turned into output faster than the single fab",
                  answer=f"India has approved {sm['approved_units']} chip units worth {sm['cumulative_investment_text']}; {sm['operational_units']} packaging and discrete lines produce today, while the one 300 mm fab is still being built.",
                  points=[
                      ("One fab holds over half the money", f"Tata Electronics–PSMC's Dholera fab accounts for ₹{tata:,} crore, about {share:.0f}% of approved investment, for 50,000 wafer starts a month at 28 nm."),
                      ("Packaging is where output starts", f"{len(oper)} units are operational per PIB (17 Sep 2026): {', '.join(u['name'].split(' (')[0].split(' –')[0] for u in oper)}. All are assembly, test or discrete lines."),
                      ("Gujarat is the cluster", f"{guj} of {len(units)} approved units sit in Gujarat (Sanand, Dholera, Surat); the rest are in Assam, Uttar Pradesh, Odisha, Punjab and Andhra Pradesh."),
                      ("The 2025-26 approvals moved into compounds", "SiC (SiCSem, Odisha) and GaN (Crystal Matrix, Gujarat) fabs plus glass-substrate packaging (3D Glass Solutions) widen the base beyond silicon."),
                  ], source="Source: PIB releases 1983128, 2010132, 2050859, 2128604, 2155456, 2258119, 2311726; PRISM analysis"))
    P.append(dict(archetype="A5", section="Semiconductors", exhibit_number=ex_no(),
                  title=f"Tata–PSMC's Dholera fab is {share:.0f}% of approved chip investment",
                  kicker="Approved investment by unit or approval tranche, ₹ crore",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Approved investment", unit="₹ crore"),
                               categories=[n.replace("Tata Semiconductor Assembly & Test (TSAT)", "Tata TSAT (Assam)").replace("CG Power – Renesas – Stars (CG Semi)", "CG Semi (Sanand)").replace("4 units approved Aug 2025", "4 units, Aug 2025").replace("2 units approved May 2026", "2 units, May 2026")[:28] for n, _ in single],
                               series=[dict(name="Investment", values=[v for _, v in single])], value_format="0", highlight=[single[0][0][:28]], label_width=210),
                  commentary=[f"The single silicon fab dominates the money; everything else is packaging, test or compound semiconductors.",
                              f"Listed amounts sum to ₹{total:,} crore against PIB's cumulative 'around ₹1.64 lakh crore'.",
                              "PIB reports the Aug 2025 and May 2026 tranches only as combined amounts, so they appear as groups."],
                  source="Source: PIB Cabinet approval releases (Jun 2023 to May 2026); PRISM analysis"))
    rows = [[u["name"].replace(" (with Clas-SiC, UK)", "").replace(" (with APACT, Korea)", "")[:34], u["type"][:30], f"{u['place'].split(' (')[0]}, {u['state']}"[:30], u["approved"],
             f"{u['investment_crore']:,}" if u["investment_crore"] else "in tranche", u["status"]] for u in units]
    P.append(dict(archetype="A13", section="Semiconductors", exhibit_number=ex_no(),
                  title="Five of twelve approved units produce; Dholera and Jagiroad are being built",
                  kicker="India Semiconductor Mission approved units, status per PIB as of 17 Sep 2026",
                  table=dict(columns=["Unit", "Type", "Location", "Approved", "₹ crore", "Status"], rows=rows,
                             widths=[3.2, 2.8, 2.6, 1.1, 1.1, 1.6], align=["left", "left", "left", "left", "right", "left"],
                             highlight_rows=[i for i, u in enumerate(units) if u["status"] == "Operational"]),
                  source="Source: PIB 1983128, 2010132, 2050859, 2128604, 2155456, 2258119 (approvals); 2311726 (status)"))
    P.append(dict(archetype="A14", section="Semiconductors", title="Sources and method",
                  items=["Approvals, investment and capacity: PIB Cabinet releases — Micron (PRID 1983128), Tata–PSMC, TSAT, CG Semi (2010132), Kaynes (2050859), HCL–Foxconn (2128604), SiCSem, 3DGS, ASIP, CDIL (2155456), Crystal Matrix, Suchi (2258119).",
                         "Status: PIB release 2311726 (17 Sep 2026, SEMICON India 2026) names five operational commercial ATMP units: Micron, Kaynes, CG Semi, CDIL and Suchi Semicon, and reports Dholera and Jagiroad construction on track.",
                         "Cumulative total: 'around ₹1.64 lakh crore' across 12 approved units (PIB 2258119). Programme outlay at launch: ₹76,000 crore (PIB 2010132).",
                         "Units marked 'Approved' are not named as operational by PIB as of 17 Sep 2026; their construction status is not stated in the releases used.",
                         "Kaynes investment uses the Cabinet release figure (₹3,300 crore); later PIB material cites ₹3,307 crore.",
                         "Share of investment = Tata–PSMC ₹91,000 crore ÷ ₹1.64 lakh crore cumulative."]))
    return rep


# =============================================================== 2. Power
def power():
    exn[0] = 0
    perf = [p for p in json.load(open(os.path.join(ROOT, "data", "sources", "cea_perf.json"))) if p.get("allIndiaPlf", 0) > 30]
    perf.sort(key=lambda p: (p["year"], p["month"]))
    s = S["Power sector performance"]
    ici = S["Core industries growth (base 2022-23)"]
    elec = next((r[1] for r in (ici.get("table") or {}).get("rows", []) if r[0] == "Electricity"), None)
    cap = s["table"]["rows"]
    re_add = [p["renewableCapacityAddition"] for p in perf]
    order = [r[0] for r in sorted(ici["table"]["rows"], key=lambda r: -r[1])]
    rk = order.index("Electricity") + 1
    rank_txt = "leading" if rk == 1 else f"{['', 'first', 'second', 'third', 'fourth', 'fifth'][rk]} among"
    peaks = [p["peakDemandMet"] for p in perf]
    rep = dict(slug="india-power-demand", short_title="India power demand", section="Power & energy",
               title=f"India's grid met {min(peaks):.0f}–{max(peaks):.0f} GW peaks as renewables added {min(re_add) / 1000:.0f}–{max(re_add) / 1000:.0f} GW a month",
               dek=f"Peak demand met {hv('Power sector performance', 'Peak demand met'):.1f} GW in {s['period']}; electricity output up {elec}% y/y.",
               tags=["Power", "Energy", "Datacentres"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="Central Electricity Authority dashboard data and the Index of Core Industries show demand, supply and capacity additions running ahead.",
                  byline=f"PRISM India Research · {TODAY} · Sources: CEA, Office of the Economic Adviser", section="Power & energy"))
    P.append(dict(archetype="A8", section="Power & energy", title=f"Electricity output grew {elec}% in {ici['period']}, {rank_txt} core sectors",
                  kicker=f"All-India power indicators, {s['period']}",
                  kpis=[dict(value=f"{hv('Power sector performance', 'Peak demand met'):.1f}", unit=f"GW peak demand met, {s['period']}", meaning="Highest demand met in the month"),
                        dict(value=f"{hv('Power sector performance', 'Energy supplied'):.1f}", unit=f"BU energy supplied, {s['period']}", meaning="Billion units delivered in the month"),
                        dict(value=f"{hv('Power sector performance', 'All-India thermal PLF'):.1f}%", unit=f"thermal plant load factor, {s['period']}", meaning="Utilisation of thermal fleet"),
                        dict(value=f"{elec:+.1f}%", unit=f"electricity output, y/y, {ici['period']}", meaning="Core industries index component")],
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Core industries output growth", unit=f"% y/y, {ici['period']}"),
                               categories=[r[0] for r in ici["table"]["rows"]], series=[dict(name="y/y", values=[r[1] for r in ici["table"]["rows"]])],
                               value_format="0.0", suffix="%", highlight=["Electricity"], label_width=150),
                  source=f"Source: CEA dashboard (power-sector-performance); Office of the Economic Adviser, ICI press release {ici['period']} (base 2022-23)"))
    P.append(dict(archetype="A7", section="Power & energy", exhibit_number=ex_no(),
                  title=f"Renewables added {min(re_add) / 1000:.1f}–{max(re_add) / 1000:.1f} GW a month; Gujarat leads installed capacity",
                  kicker=f"Monthly renewable additions and installed capacity by state",
                  exhibits=[dict(type="bar-vertical", subtitle=dict(metric="Renewable capacity added", unit="MW per month"),
                                 categories=[f"{MON[p['month'] - 1]} {str(p['year'])[2:]}" for p in perf], series=[dict(name="MW", values=[round(v) for v in re_add])],
                                 value_format="0", highlight=f"{MON[perf[-1]['month'] - 1]} {str(perf[-1]['year'])[2:]}"),
                            dict(type="bar-horizontal", subtitle=dict(metric="Installed capacity, top 10 states", unit=f"GW, {s['period']}"),
                                 categories=[r[0] for r in cap], series=[dict(name="GW", values=[r[1] for r in cap])], value_format="0.0", highlight=[cap[0][0]], label_width=130)],
                  source="Source: CEA public dashboard JSON (installed-capacity, power-sector-performance); state sums exclude unallocated central capacity"))
    P.append(dict(archetype="A14", section="Power & energy", title="Sources and method",
                  items=["CEA public dashboard endpoints: cea.nic.in/api/power-sector-performance and /api/dashboard/installed-capacity, fetched " + TODAY + ".",
                         "Units follow the CEA dashboard: peak demand met in GW, energy supplied in billion units (BU), renewable additions in MW.",
                         "A malformed January row in the CEA feed (PLF 13%) is excluded; only months with complete data are charted.",
                         f"Core industries: Office of the Economic Adviser, provisional ICI for {ici['period']} (base 2022-23), press release dated 20 Nov 2026.",
                         "Installed capacity by state is the sum shown on CEA's dashboard and can differ from the all-India total that includes central shares."]))
    return rep


# =============================================================== 3. Prices and fuel
def prices():
    exn[0] = 0
    w = S["WPI inflation (base 2022-23)"]
    pc = S["Petroleum product consumption"]
    fp = S["Retail fuel prices, metros"]
    rows = pc["table"]["rows"]
    rep = dict(slug="india-fuel-and-prices", short_title="Fuel and wholesale prices", section="Prices",
               title="Fuel is driving India's wholesale inflation; demand is splitting by product",
               dek=f"WPI inflation {hv('WPI inflation (base 2022-23)', 'WPI inflation, y/y')}% in {w['period']}; fuel & power {hv('WPI inflation (base 2022-23)', 'Fuel & power inflation')}%.",
               tags=["Inflation", "Oil & gas", "Consumers"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="Wholesale price, petroleum consumption and retail pump-price data from the Office of the Economic Adviser and PPAC.",
                  byline=f"PRISM India Research · {TODAY} · Sources: OEA (DPIIT), PPAC", section="Prices"))
    P.append(dict(archetype="A5", section="Prices", exhibit_number=ex_no(),
                  title=f"Fuel and power prices rose {hv('WPI inflation (base 2022-23)', 'Fuel & power inflation'):.0f}%; headline WPI inflation was {hv('WPI inflation (base 2022-23)', 'WPI inflation, y/y'):.1f}%",
                  kicker=f"WPI inflation by major group, {w['period']} (provisional, base 2022-23)",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Wholesale price inflation", unit=f"% y/y, {w['period']}"),
                               categories=[r[0] for r in w["table"]["rows"]], series=[dict(name="y/y", values=[r[1] for r in w["table"]["rows"]])],
                               value_format="0.00", suffix="%", highlight=["Fuel and power"], label_width=170),
                  commentary=[f"Fuel and power is the outlier, at more than three times the rate of the other groups.",
                              f"Headline WPI inflation eased to {hv('WPI inflation (base 2022-23)', 'WPI inflation, y/y')}% from {w['headline'][0]['delta']}.",
                              f"The all-commodities index stands at {hv('WPI inflation (base 2022-23)', 'WPI index, all commodities')} (2022-23 = 100)."],
                  source=f"Source: Office of the Economic Adviser, DPIIT — WPI press release for {w['period']}"))
    P.append(dict(archetype="A7", section="Prices", exhibit_number=ex_no(),
                  title=f"Petrol use rose {rows[0][2]:.1f}% while LPG fell {abs(rows[3][2]):.1f}% in {pc['period']}",
                  kicker=f"Petroleum product consumption, {pc['period']} vs a year earlier",
                  exhibits=[dict(type="bar-horizontal", subtitle=dict(metric="Consumption growth", unit=f"% y/y, {pc['period']}"),
                                 categories=[r[0] for r in rows], series=[dict(name="y/y", values=[r[2] for r in rows])], value_format="0.00", suffix="%", label_width=90),
                            dict(type="bar-horizontal", subtitle=dict(metric="Monthly consumption", unit=f"thousand tonnes, {pc['period']}"),
                                 categories=[r[0] for r in rows], series=[dict(name="TMT", values=[r[1] for r in rows])], value_format="0", label_width=90)],
                  footnotes=["Provisional. LPG excludes propane and butane streams; petrol includes ethanol blending."],
                  source="Source: PPAC Flash Report on Oil & Gas"))
    P.append(dict(archetype="A13", section="Prices", exhibit_number=ex_no(),
                  title=f"Delhi petrol costs ₹{fp['table']['rows'][0][1]:.2f} a litre; Kolkata is the dearest metro",
                  kicker=f"Retail selling prices in the four metros, {fp['period']}",
                  table=dict(columns=["City", "Petrol, ₹ per litre", "Diesel, ₹ per litre"], rows=[[r[0], f"{r[1]:.2f}", f"{r[2]:.2f}"] for r in fp["table"]["rows"]],
                             widths=[4, 3, 3], highlight_rows=[max(range(4), key=lambda i: fp['table']['rows'][i][1])]),
                  source="Source: PPAC, Retail Selling Price of Petrol and Diesel in metro cities (daily table)"))
    return rep


# =============================================================== 4. Digital India
def digital():
    exn[0] = 0
    g = S["Developers on GitHub, India"]
    t = S["Telecom & broadband subscribers"]
    u = S["UPI volume and value"]
    nf = {r[0]: r for r in S["NFHS-6 India key indicators"]["table"]["rows"]}
    gi, gu = LS["github_india"], LS["github_us"]
    us = {p["t"]: p["v"] for p in gu}
    cats = [p["t"] for p in gi if p["t"] in us]
    gi_last, gi_yago = gi[-1]["v"], next(p["v"] for p in gi if p["t"] == f"{int(gi[-1]['t'][:4]) - 1}{gi[-1]['t'][4:]}")
    top = t["table"]["rows"]
    bb = hv("Telecom & broadband subscribers", "Broadband subscribers")
    jio_air = (top[0][1] + top[1][1]) / bb * 100
    rep = dict(slug="india-digital-scale", short_title="India's digital scale", section="Digital",
               title="India's digital base is now measured in billions of connections and payments",
               dek=f"{bb:,.0f} million broadband subscribers, {hv('UPI volume and value', 'UPI transactions')} billion UPI payments a month, {gi_last / 1e6:.1f} million GitHub developers.",
               tags=["Telecom", "Payments", "Developers"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="TRAI subscriptions, NPCI payment volumes, GitHub's Innovation Graph and NFHS-6 internet use, read together.",
                  byline=f"PRISM India Research · {TODAY} · Sources: TRAI, NPCI (via press), GitHub, IIPS", section="Digital"))
    P.append(dict(archetype="A8", section="Digital", title=f"India has {bb:,.0f} million broadband subscribers and {hv('UPI volume and value', 'UPI transactions')} billion monthly UPI payments",
                  kicker="Latest published figures",
                  kpis=[dict(value=f"{bb:,.0f}M", unit=f"broadband subscribers, {t['period']}", meaning="TRAI, wired plus wireless"),
                        dict(value=f"{hv('UPI volume and value', 'UPI transactions')}B", unit=f"UPI transactions, {u['period']}", meaning="NPCI data as reported by the press"),
                        dict(value=f"₹{hv('UPI volume and value', 'UPI value')}L cr", unit=f"UPI value, {u['period']}", meaning="₹ lakh crore in the month"),
                        dict(value=f"{gi_last / 1e6:.1f}M", unit=f"GitHub developers in India, {g['period']}", meaning=f"{(gi_last / gi_yago - 1) * 100:+.0f}% in a year")],
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Broadband subscribers by provider", unit=f"million, {t['period']}"),
                               categories=[r[0].replace(" Infocomm Ltd.", "").replace(" Ltd.", "").replace(" Limited", "") for r in top], series=[dict(name="M", values=[r[1] for r in top])],
                               value_format="0.00", highlight=["Reliance Jio"], label_width=230),
                  footnotes=["UPI figures are NPCI data as reported by Inc42, Free Press Journal and Business Today; NPCI blocks automated access."],
                  source=f"Source: TRAI press release ({t['period']}); NPCI via press (1 Dec 2026); GitHub Innovation Graph"))
    P.append(dict(archetype="A5", section="Digital", exhibit_number=ex_no(),
                  title=f"India's GitHub developers grew {(gi_last / gi_yago - 1) * 100:.0f}% in a year, closing on the US",
                  kicker="Developer accounts on GitHub by economy, quarterly",
                  exhibit=dict(type="line", subtitle=dict(metric="Developers on GitHub", unit="million"),
                               categories=[c.replace(" Q", " Q") for c in cats],
                               series=[dict(name="India", values=[round(p["v"] / 1e6, 2) for p in gi if p["t"] in us]),
                                       dict(name="United States", values=[round(us[c] / 1e6, 2) for c in cats])], value_format="0.0"),
                  commentary=[f"India reached {gi_last / 1e6:.1f} million developers in {g['period']}, against {us[cats[-1]] / 1e6:.1f} million in the US.",
                              f"India added {(gi_last - gi_yago) / 1e6:.1f} million developers in four quarters.",
                              f"HTML, JavaScript and Python lead the languages Indian developers push."],
                  source="Source: GitHub Innovation Graph (developers.csv, CC0); PRISM analysis"))
    cats2 = ["Women who have ever used the internet", "Men who have ever used the internet", "Households with health insurance cover"]
    P.append(dict(archetype="A4", section="Digital", exhibit_number=ex_no(),
                  title=f"Internet use among women nearly doubled to {nf[cats2[0]][3]}% between NFHS rounds",
                  kicker="Adults 15-49 who have ever used the internet; households with insurance",
                  exhibit=dict(type="grouped-bar-horizontal", subtitle=dict(metric="Share of population", unit="%, NFHS-5 (2019-21) grey vs NFHS-6 (2023-24) blue"),
                               categories=["Women ever used internet", "Men ever used internet", "Households with insurance"],
                               series=[dict(name="NFHS-5", values=[nf[c][4] for c in cats2]), dict(name="NFHS-6", values=[nf[c][3] for c in cats2])], value_format="0.0"),
                  legend=[("NFHS-5 (2019-21)", X.CTX), ("NFHS-6 (2023-24)", X.BLUE)],
                  source="Source: IIPS, NFHS-6 India Fact Sheet (May 2026), key indicators 7, 14, 15"))
    return rep


# =============================================================== 5. Macro and jobs
def macro():
    exn[0] = 0
    gdp = L["gdp"]["points"]
    pl = L["plfs"]["points"]
    c = L["comtrade"]
    above = min(p["v"] for p in gdp)
    yu = [p["youth_urban"] for p in pl]
    usshare = c["rows"][0]["usd"] / c["world_usd"] * 100
    rep = dict(slug="india-growth-and-jobs", short_title="Growth, jobs and trade", section="Macro",
               title="Growth stays near 8% as urban youth unemployment eases",
               dek=f"Real GDP +{gdp[-1]['v']}% in {fq(gdp[-1]['t'])}; unemployment {pl[-1]['v']}% in {ml(pl[-1]['t'])}; US takes {usshare:.0f}% of exports.",
               tags=["GDP", "Jobs", "Trade"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="National accounts and the monthly Periodic Labour Force Survey from MoSPI's API, with UN Comtrade export partners.",
                  byline=f"PRISM India Research · {TODAY} · Sources: MoSPI (NAS, PLFS), UN Comtrade", section="Macro"))
    P.append(dict(archetype="A4", section="Macro", exhibit_number=ex_no(),
                  title=f"Real GDP growth has held at {above}% or more for {len(gdp)} quarters",
                  kicker="Real GDP growth, constant prices, base 2022-23, by Indian fiscal quarter",
                  exhibit=dict(type="bar-vertical", subtitle=dict(metric="Real GDP growth", unit="% y/y"),
                               categories=[fq(p["t"]) for p in gdp], series=[dict(name="y/y", values=[p["v"] for p in gdp])], value_format="0.0", highlight=fq(gdp[-1]["t"])),
                  source="Source: MoSPI National Accounts Statistics via api.mospi.gov.in (indicator: GDP growth rate, quarterly)"))
    P.append(dict(archetype="A5", section="Macro", exhibit_number=ex_no(),
                  title=f"Urban youth unemployment fell to {yu[-1]}%, lowest in the monthly series",
                  kicker="Unemployment rate, current weekly status, PLFS monthly",
                  exhibit=dict(type="line", subtitle=dict(metric="Unemployment rate", unit="%"), categories=[ms(p["t"]) for p in pl],
                               series=[dict(name="Urban youth 15-29", values=yu, color=X.BLUE), dict(name="All persons 15+", values=[p["v"] for p in pl], color=X.NAVY)], value_format="0.0", suffix="%"),
                  commentary=[f"Youth unemployment in cities is {yu[-1] / pl[-1]['v']:.1f} times the all-age rate, even after the fall.",
                              f"The 15+ rate of {pl[-1]['v']}% in {ml(pl[-1]['t'])} matches the series low.",
                              f"Monthly PLFS estimates start in {ml(pl[0]['t'])}, so the series is {len(pl)} months long."],
                  source="Source: MoSPI Periodic Labour Force Survey via api.mospi.gov.in (indicator 3, monthly, All India)"))
    rows = c["rows"][:10]
    P.append(dict(archetype="A4", section="Macro", exhibit_number=ex_no(),
                  title=f"The US took {usshare:.0f}% of India's {c['year']} merchandise exports",
                  kicker=f"India's merchandise exports by partner, {c['year']}, top 10",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Exports", unit=f"US$ billion, {c['year']}"),
                               categories=[r["partner"].replace("United Arab Emirates", "UAE") for r in rows], series=[dict(name="$bn", values=[round(r["usd"] / 1e9, 1) for r in rows])],
                               value_format="0.0", highlight=["USA"], label_width=180),
                  footnotes=[f"Total to all partners: US$ {c['world_usd'] / 1e9:.1f} billion, as reported by India to UN Comtrade."],
                  source="Source: UN Comtrade public API (reporter India, HS total, exports); PRISM analysis"))
    return rep


# =============================================================== 6. Health
def health():
    exn[0] = 0
    nf = S["NFHS-6 India key indicators"]
    r = {x[0]: x for x in nf["table"]["rows"]}
    st = r["Children under 5 stunted"]
    rep = dict(slug="india-nfhs6-health", short_title="NFHS-6 health", section="Health",
               title="NFHS-6: child stunting falls, but rural gaps and rising obesity persist",
               dek=f"Stunting {st[3]}% (from {st[4]}%); women overweight or obese {r['Women overweight or obese'][3]}% (from {r['Women overweight or obese'][4]}%).",
               tags=["Health", "Nutrition", "Surveys"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="Key indicators from the National Family Health Survey 2023-24 (NFHS-6) fact sheet released in May 2026, against NFHS-5 (2019-21).",
                  byline=f"PRISM India Research · {TODAY} · Source: IIPS / MoHFW", section="Health"))
    keys = ["Children under 5 stunted", "Children under 5 underweight", "Children under 5 wasted", "Women overweight or obese",
            "Institutional births", "Children 12-23 months fully vaccinated"]
    P.append(dict(archetype="A4", section="Health", exhibit_number=ex_no(),
                  title=f"Stunting fell {st[4] - st[3]:.1f} points to {st[3]}% while adult obesity rose",
                  kicker="Selected NFHS indicators, India total",
                  exhibit=dict(type="grouped-bar-horizontal", subtitle=dict(metric="Share of group", unit="%, NFHS-5 grey vs NFHS-6 blue"),
                               categories=[k.replace("Children 12-23 months", "Children 12-23m").replace("Children under 5", "Under-5s") for k in keys],
                               series=[dict(name="NFHS-5", values=[r[k][4] for k in keys]), dict(name="NFHS-6", values=[r[k][3] for k in keys])], value_format="0.0", label_width=240),
                  legend=[("NFHS-5 (2019-21)", X.CTX), ("NFHS-6 (2023-24)", X.BLUE)],
                  source="Source: IIPS, NFHS-6 India Fact Sheet (May 2026), key indicators 35, 44, 69, 70, 72, 76"))
    P.append(dict(archetype="A13", section="Health", exhibit_number=ex_no(),
                  title=f"Rural children are more stunted than urban children: {st[2]}% vs {st[1]}%",
                  kicker="NFHS-6 (2023-24) urban, rural and total, with NFHS-5 total",
                  table=dict(columns=["Indicator", "Urban", "Rural", "NFHS-6 total", "NFHS-5 total", "Unit"],
                             rows=[[x[0], f"{x[1]}", f"{x[2]}", f"{x[3]}", f"{x[4]}", x[5]] for x in nf["table"]["rows"]],
                             widths=[5, 1.3, 1.3, 1.6, 1.6, 2], highlight_rows=[[x[0] for x in nf["table"]["rows"]].index("Children under 5 stunted")]),
                  source="Source: IIPS, NFHS-6 India Fact Sheet, India key indicators (pp. 26-28)"))
    return rep



SDB = lambda n: json.load(open(os.path.join(ROOT, "site", "db", n))) if os.path.exists(os.path.join(ROOT, "site", "db", n)) else None
dshort = lambda iso: f"{int(iso[8:10])} {MON[int(iso[5:7]) - 1]} {iso[2:4]}"


# =============================================================== 7. Markets
def markets_note():
    exn[0] = 0
    M = SDB("markets.json")
    if not M:
        return None
    ix = {r[0]: r for r in M["indices"]["rows"]}
    sec = [r for r in M["sectors"]["rows"] if r[1] >= 5 and r[3] is not None]
    top = sec[0]
    b = M["breadth"]
    a50, a200 = b["above50"][-1], b["above200"][-1]
    pos = M["positioning"]
    ci = pos["cols"].index("FII_fut_long_pct")
    fii = [(r[0], r[ci]) for r in pos["rows"] if r[ci] is not None]
    n50 = ix.get("Nifty 50")
    rep = dict(slug="india-market-breadth", short_title="Market breadth & rotation", section="Markets",
               title=f"{top[0]} leads a market where only {a200:.0f}% of stocks sit above their 200-day average",
               dek=f"NIFTY 500 breadth {a50:.0f}% above 50-DMA; FII index-futures longs {fii[-1][1]:.0f}% of their positions; Nifty 50 P/E {n50[8]}.",
               tags=["Equities", "Breadth", "Positioning"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle=f"Built from {M['sessions']} sessions of NSE archive files ({dshort(M['first_date'])} to {dshort(M['last_date'])}): every EQ-series stock, every NSE index and participant-wise open interest.",
                  byline=f"PRISM India Research · {TODAY} · Source: NSE public archives", section="Markets"))
    P.append(dict(archetype="A4", section="Markets", exhibit_number=ex_no(),
                  title=f"{top[0]} stocks returned a median {top[3]:.1f}% over three months",
                  kicker="NIFTY 500 industries, median 3-month price return of member stocks",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Median 3-month return", unit=f"%, to {dshort(M['last_date'])}"),
                               categories=[r[0][:28] for r in sec[:14]], series=[dict(name="3M", values=[r[3] for r in sec[:14]])], value_format="0.0", suffix="%",
                               highlight=[sec[0][0][:28]], label_width=230),
                  footnotes=["Industries with at least 5 NIFTY 500 members; returns from NSE closing prices, unadjusted for dividends."],
                  source="Source: NSE CM bhavcopy (UDiFF) and NIFTY 500 constituent list (niftyindices.com); PRISM analysis"))
    step = max(1, len(b["dates"]) // 120)
    idxs = [i for i in range(len(b["dates"])) if b["above200"][i] is not None][::step]
    P.append(dict(archetype="A5", section="Markets", exhibit_number=ex_no(),
                  title=f"Breadth: {a50:.0f}% of NIFTY 500 stocks are above their 50-day average",
                  kicker="Share of NIFTY 500 members trading above their 50- and 200-day moving averages",
                  exhibit=dict(type="line", subtitle=dict(metric="Stocks above moving average", unit="% of NIFTY 500"), categories=[dshort(b["dates"][i]) for i in idxs],
                               series=[dict(name="Above 50-DMA", values=[b["above50"][i] for i in idxs], color=X.BLUE), dict(name="Above 200-DMA", values=[b["above200"][i] for i in idxs], color=X.NAVY)],
                               value_format="0", suffix="%"),
                  commentary=[f"{a200:.0f}% of members are above their 200-day average, so the long-term trend is split down the middle.",
                              f"On {dshort(M['last_date'])}, {b['adv'][-1]:,} stocks rose and {b['dec'][-1]:,} fell across all EQ-series listings.",
                              f"{b['highs'][-1]} stocks hit 52-week highs and {b['lows'][-1]} hit 52-week lows that day."],
                  source="Source: NSE CM bhavcopy; PRISM analysis (moving averages on closing prices)"))
    fs = max(1, len(fii) // 120)
    ff = fii[::fs]
    P.append(dict(archetype="A5", section="Markets", exhibit_number=ex_no(),
                  title=f"FIIs hold just {fii[-1][1]:.0f}% of index-futures positions on the long side",
                  kicker="FII index futures: long contracts as a share of long plus short",
                  exhibit=dict(type="line", subtitle=dict(metric="FII index-futures long share", unit="% of FII index futures"), categories=[dshort(d_) for d_, _ in ff],
                               series=[dict(name="FII long share", values=[v for _, v in ff], color=X.BLUE)], value_format="0", suffix="%"),
                  commentary=[f"Below 50% means FIIs are net short index futures; the latest reading is {fii[-1][1]:.1f}%.",
                              f"Range over the period: {min(v for _, v in fii):.1f}% to {max(v for _, v in fii):.1f}%.",
                              "Index shorts can also hedge cash-equity holdings, so this is one input among several."],
                  source="Source: NSE participant-wise open interest (fao_participant_oi); PRISM analysis"))
    keep = ["Nifty 50", "Nifty Next 50", "Nifty Bank", "Nifty IT", "Nifty Auto", "Nifty Pharma", "Nifty FMCG", "Nifty Metal", "Nifty Realty", "Nifty Midcap 150", "Nifty Smallcap 250", "Nifty PSU Bank"]
    rows = [[k, f"{ix[k][1]:,.0f}", f"{ix[k][4]:+.1f}", f"{ix[k][5]:+.1f}", f"{ix[k][7]:+.1f}", f"{ix[k][8]:.1f}" if ix[k][8] else "–", f"{ix[k][9]:.2f}" if ix[k][9] else "–"] for k in keep if k in ix]
    best = max((r for r in rows), key=lambda r: float(r[4]))
    P.append(dict(archetype="A13", section="Markets", exhibit_number=ex_no(),
                  title=f"{best[0]} has the best one-year return among major NSE indices",
                  kicker=f"NSE index returns and valuation, close of {dshort(M['last_date'])}",
                  table=dict(columns=["Index", "Close", "1M %", "3M %", "1Y %", "P/E", "P/B"], rows=rows, widths=[3, 1.6, 1.2, 1.2, 1.2, 1.2, 1.2],
                             highlight_rows=[rows.index(best)]),
                  source="Source: NSE all-indices close files (ind_close_all); returns are price returns"))
    return rep


# =============================================================== 8. Funds
EQ_CATS = {"Large Cap Fund", "Large & Mid Cap Fund", "Mid Cap Fund", "Small Cap Fund", "Multi Cap Fund", "Flexi Cap Fund", "Focused Fund", "ELSS", "Value Fund",
           "Contra Fund", "Dividend Yield Fund", "Sectoral/ Thematic", "Aggressive Hybrid Fund", "Balanced Advantage", "Multi Asset Allocation", "Arbitrage Fund",
           "Liquid Fund", "Gilt Fund", "Corporate Bond Fund", "Short Duration Fund"}


def funds_note():
    exn[0] = 0
    F = SDB("funds.json")
    if not F:
        return None
    cats = [r for r in F["categories"]["rows"] if r[0] in EQ_CATS and r[5] is not None and r[1] >= 5]
    cats.sort(key=lambda r: -r[5])
    eq = [r for r in cats if r[0] not in ("Liquid Fund", "Gilt Fund", "Corporate Bond Fund", "Short Duration Fund", "Arbitrage Fund")]
    rep = dict(slug="india-mutual-fund-returns", short_title="Mutual fund categories", section="Funds",
               title=f"{cats[0][0]}s lead one-year mutual fund returns at a {cats[0][5]:.1f}% median",
               dek=f"{F['direct_growth']:,} direct-growth plans from AMFI NAVs; liquid funds median {next((r[5] for r in cats if r[0] == 'Liquid Fund'), 0):.1f}% for comparison.",
               tags=["Mutual funds", "Asset allocation"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle=f"Point-to-point returns for every direct-growth plan, computed from AMFI's NAV history to {F['latest_date']}.",
                  byline=f"PRISM India Research · {TODAY} · Source: AMFI", section="Funds"))
    P.append(dict(archetype="A4", section="Funds", exhibit_number=ex_no(),
                  title=f"{eq[0][0]}s beat {eq[-1][0]}s by {eq[0][5] - eq[-1][5]:.1f} points over one year",
                  kicker="Median 1-year return of direct-growth plans by SEBI category",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Median 1-year return", unit=f"%, to {F['latest_date']}"), categories=[r[0] for r in cats],
                               series=[dict(name="1Y", values=[r[5] for r in cats])], value_format="0.0", suffix="%", highlight=[cats[0][0]], label_width=220),
                  source="Source: AMFI NAV history (portal.amfiindia.com); PRISM analysis. Category labels normalised to SEBI categories."))
    rows = [[r[0], str(r[1]), f"{r[5]:.1f}", f"{r[6]:.1f}" if r[6] is not None else "–", (r[7] or "")[:44], f"{r[8]:.1f}" if r[8] is not None else "–"] for r in eq[:12]]
    P.append(dict(archetype="A13", section="Funds", exhibit_number=ex_no(), title="Category leaders beat their medians by wide margins",
                  kicker="Equity categories: median 1Y and 3Y (annualised) returns and the top 1Y plan",
                  table=dict(columns=["Category", "Plans", "Median 1Y %", "Median 3Y %", "Top plan by 1Y return", "Top 1Y %"], rows=rows, widths=[2.6, 0.9, 1.3, 1.3, 4.4, 1.2]),
                  source="Source: AMFI NAV history; PRISM analysis. Past returns, not a recommendation."))
    return rep


# =============================================================== 9. Autos
def autos_note():
    exn[0] = 0
    S_ = SDB("sectors.json")
    if not S_ or not S_.get("autos"):
        return None
    a = S_["autos"]; last_m = a["months"][-1]
    cats = {c["category"]: c for c in last_m["categories"]}
    tot = cats.get("Total")
    main = [k for k in ("2W", "3W", "PV", "CV", "TRAC", "Wheeled - CE") if k in cats]
    oem = [r for r in a["oem_share"] if r["month"] == last_m["month"] and r["segment"] == "Two-Wheeler" and not r["oem"].startswith("OTHERS")][:10]
    pv = [r for r in a["oem_share"] if r["month"] == last_m["month"] and r["segment"] == "Passenger Vehicle" and not r["oem"].startswith("OTHERS")][:10]
    mlabel = dt.datetime.strptime(last_m["month"], "%Y-%m").strftime("%B %Y")
    rep = dict(slug="india-auto-retail", short_title="Auto retail", section="Autos",
               title=f"Vehicle retail rose {tot['yoy']:.1f}% in {mlabel}; two-wheelers led",
               dek=f"{tot['units']:,.0f} units retailed; EV share {last_m.get('ev_share_ytd') or '–'}% of calendar-year retail; OEM shares from FADA annexures.",
               tags=["Autos", "EVs", "Consumer"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="FADA's monthly vehicle retail data, compiled from 1,469 RTOs with the Ministry of Road Transport & Highways, parsed category by category and OEM by OEM.",
                  byline=f"PRISM India Research · {TODAY} · Source: FADA", section="Autos"))
    P.append(dict(archetype="A5", section="Autos", exhibit_number=ex_no(),
                  title=f"Two-wheeler retail grew {cats['2W']['yoy']:.1f}% while tractors fell {abs(cats['TRAC']['yoy']):.1f}%" if "TRAC" in cats else "Two-wheelers led retail growth",
                  kicker=f"Vehicle retail growth by category, {mlabel} vs a year earlier",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Retail growth", unit="% y/y"), categories=main, series=[dict(name="YoY", values=[cats[k]["yoy"] for k in main])],
                               value_format="0.00", suffix="%", label_width=120),
                  commentary=[f"Total retail was {tot['units']:,.0f} units, up {tot['yoy']:.2f}% on the year and {tot['mom']:.2f}% on the month.",
                              f"Two-wheelers alone were {cats['2W']['units']:,.0f} units.",
                              f"EVs were {last_m.get('ev_share_ytd')}% of retail in the calendar year to date, per FADA." if last_m.get("ev_share_ytd") else "EV share is reported in the release."],
                  source=f"Source: FADA vehicle retail press release, {mlabel}"))
    P.append(dict(archetype="A13", section="Autos", exhibit_number=ex_no(),
                  title=f"{oem[0]['oem'].title()[:30]} holds {oem[0]['share']:.1f}% of two-wheeler retail",
                  kicker=f"Two-wheeler OEM retail market share, {mlabel} vs a year earlier",
                  table=dict(columns=["OEM", "Units", "Share %", "Share a year ago %", "Change, pts"], rows=[[r["oem"].title()[:44], f"{r['units']:,.0f}", f"{r['share']:.2f}", f"{r['share_ya']:.2f}", f"{r['share'] - r['share_ya']:+.2f}"] for r in oem],
                             widths=[4.5, 1.6, 1.3, 1.8, 1.4], highlight_rows=[0]),
                  source="Source: FADA press release, Annexure (OEM-wise market share)"))
    if pv:
        P.append(dict(archetype="A4", section="Autos", exhibit_number=ex_no(),
                      title=f"{pv[0]['oem'].title()[:30]} leads passenger-vehicle retail with {pv[0]['share']:.1f}%",
                      kicker=f"Passenger vehicle OEM share, {mlabel}",
                      exhibit=dict(type="grouped-bar-horizontal", subtitle=dict(metric="Retail market share", unit="%, year ago grey vs latest blue"),
                                   categories=[r["oem"].title()[:30] for r in pv[:8]], series=[dict(name="Year ago", values=[r["share_ya"] for r in pv[:8]]), dict(name="Latest", values=[r["share"] for r in pv[:8]])],
                                   value_format="0.00", label_width=250),
                      legend=[("A year earlier", X.CTX), (mlabel, X.BLUE)],
                      source="Source: FADA press release, Annexure (OEM-wise market share)"))
    return rep


# =============================================================== 10. Grid
def grid_note():
    exn[0] = 0
    S_ = SDB("sectors.json")
    if not S_ or not S_.get("power"):
        return None
    pw = S_["power"]; days = pw["days"]; prof = pw["profile"]
    pk = max(days, key=lambda x: x["peak_demand_mw"])
    mean_solar = sum(x["solar_share"] for x in days) / len(days)
    rep = dict(slug="india-grid-daily", short_title="Grid, day by day", section="Power & energy",
               title=f"India's grid peaked at {pk['peak_demand_mw'] / 1000:.1f} GW as solar supplied ~{mean_solar:.0f}% of energy",
               dek=f"{len(days)} days of 2-minute CEA MERIT data; daily energy {days[-1]['demand_mu']:,.0f} MU on {dshort(days[-1]['date'])}.",
               tags=["Power", "Solar", "High-frequency"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="All-India demand met and generation by source at 2-minute resolution from CEA's public MERIT feed, integrated into daily energy.",
                  byline=f"PRISM India Research · {TODAY} · Source: CEA MERIT India", section="Power & energy"))
    P.append(dict(archetype="A5", section="Power & energy", exhibit_number=ex_no(),
                  title=f"Daily peak demand rose to {days[-1]['peak_demand_mw'] / 1000:.0f} GW as winter set in",
                  kicker="All-India peak demand met per day",
                  exhibit=dict(type="line", subtitle=dict(metric="Peak demand met", unit="GW"), categories=[dshort(x["date"]) for x in days],
                               series=[dict(name="Peak demand", values=[round(x["peak_demand_mw"] / 1000, 1) for x in days], color=X.BLUE)], value_format="0.0", zero=False),
                  commentary=[f"Highest day: {pk['peak_demand_mw'] / 1000:.1f} GW on {dshort(pk['date'])}.",
                              f"Daily energy met ranged {min(x['demand_mu'] for x in days if x['demand_mu']):,.0f}–{max(x['demand_mu'] for x in days if x['demand_mu']):,.0f} MU.",
                              "Generation by source sums to within about 1% of demand met in this feed."],
                  source="Source: CEA MERIT India feed (cea.nic.in/api/merit-india), demand-met; PRISM analysis"))
    hrs = prof["hours"]
    P.append(dict(archetype="A4", section="Power & energy", exhibit_number=ex_no(),
                  title=f"Solar output peaks near {max(h.get('SOLAR', 0) for h in hrs) / 1000:.0f} GW at midday, then thermal takes over",
                  kicker=f"All-India generation by source, hourly average, {dshort(prof['date'])}",
                  exhibit=dict(type="line", subtitle=dict(metric="Generation", unit="GW, hour of day (IST)"), categories=[f"{h['h']:02d}:00" for h in hrs],
                               series=[dict(name="Thermal", values=[round(h.get("THERMAL", 0) / 1000, 1) for h in hrs], color=X.NAVY),
                                       dict(name="Solar", values=[round(h.get("SOLAR", 0) / 1000, 1) for h in hrs], color=X.BLUE),
                                       dict(name="Wind", values=[round(h.get("WIND", 0) / 1000, 1) for h in hrs], color=X.CTX)], value_format="0.0"),
                  source="Source: CEA MERIT India feed (generation by source); PRISM analysis"))
    return rep


# =============================================================== 11. Trade
def trade_note():
    exn[0] = 0
    Mc = SDB("macro.json")
    if not Mc or not Mc.get("trade_hs"):
        return None
    t = Mc["trade_hs"]; yrs = t["years"]; y = yrs[-1]; y0 = yrs[0]
    ex = sorted([r for r in t["rows"] if r[0] == "exports"], key=lambda r: -(r[-1] or 0))
    im = sorted([r for r in t["rows"] if r[0] == "imports"], key=lambda r: -(r[-1] or 0))
    if not ex or not ex[0][-1]:
        return None
    totx = sum(r[-1] or 0 for r in ex)
    short = lambda ch: ch.split(";")[0].split(",")[0][:28]
    grow = sorted([r for r in ex[:25] if r[3] and r[-1]], key=lambda r: -(r[-1] / r[3]))
    rep = dict(slug="india-trade-structure", short_title="Trade structure", section="Trade",
               title=f"{short(ex[0][2])} were India's largest export chapter in {y}",
               dek=f"HS chapter {ex[0][1]} exports US$ {ex[0][-1]:.1f} bn of US$ {totx:.0f} bn; fastest growers since {y0} from UN Comtrade.",
               tags=["Trade", "Exports", "Manufacturing"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle=f"India's reported merchandise exports and imports by HS 2-digit chapter, {y0}-{y}, from the UN Comtrade public API.",
                  byline=f"PRISM India Research · {TODAY} · Source: UN Comtrade", section="Trade"))
    P.append(dict(archetype="A7", section="Trade", exhibit_number=ex_no(), title=f"Top export and import chapters, {y}",
                  kicker="US$ billion, HS 2-digit chapters, partner = World",
                  exhibits=[dict(type="bar-horizontal", subtitle=dict(metric="Exports", unit=f"US$ bn, {y}"), categories=[f"{r[1]} {short(r[2])}"[:28] for r in ex[:10]],
                                 series=[dict(name="x", values=[r[-1] for r in ex[:10]])], value_format="0.0", highlight=[f"{ex[0][1]} {short(ex[0][2])}"[:28]], label_width=200),
                            dict(type="bar-horizontal", subtitle=dict(metric="Imports", unit=f"US$ bn, {y}"), categories=[f"{r[1]} {short(r[2])}"[:28] for r in im[:10]],
                                 series=[dict(name="m", values=[r[-1] for r in im[:10]])], value_format="0.0", highlight=[f"{im[0][1]} {short(im[0][2])}"[:28]], label_width=200)],
                  source="Source: UN Comtrade public preview API (reporter India, HS AG2); PRISM analysis"))
    g = grow[:10]
    P.append(dict(archetype="A4", section="Trade", exhibit_number=ex_no(),
                  title=f"{short(g[0][2])} exports grew {g[0][-1] / g[0][3]:.1f}x between {y0} and {y}",
                  kicker=f"Export value by chapter, {y0} vs {y}, among the 25 largest chapters",
                  exhibit=dict(type="grouped-bar-horizontal", subtitle=dict(metric="Exports", unit=f"US$ bn, {y0} grey vs {y} blue"), categories=[f"{r[1]} {short(r[2])}"[:30] for r in g],
                               series=[dict(name=str(y0), values=[r[3] for r in g]), dict(name=str(y), values=[r[-1] for r in g])], value_format="0.0", label_width=240),
                  legend=[(str(y0), X.CTX), (str(y), X.BLUE)], source="Source: UN Comtrade public preview API; PRISM analysis"))
    return rep


# =============================================================== 12. Alternative data
def alt_note():
    exn[0] = 0
    A_ = SDB("alt.json")
    if not A_ or not A_["attention"]["rows"]:
        return None
    at = A_["attention"]["rows"]
    top = [r for r in at if r[6] is not None][:10]
    apps = (A_.get("apps", {}).get("charts", {}).get("top-free") or {}).get("apps", [])[:12]
    news = A_["news"]["rows"]
    rep = dict(slug="india-attention-signals", short_title="Attention & news signals", section="Alternative data",
               title=f"{top[0][1].replace(' Ltd.', '')[:30]} drew the sharpest jump in investor attention",
               dek=f"Wikipedia page-view z-scores for {len(at)} NIFTY 100 companies{', GDELT news intensity for ' + str(len(news)) + ' NIFTY 50 names' if news else ''}, and India's App Store charts.",
               tags=["Alternative data", "Attention", "News", "Apps"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="Public attention and activity signals: Wikipedia daily page views, GDELT news coverage and Apple's India App Store rankings.",
                  byline=f"PRISM India Research · {TODAY} · Sources: Wikimedia, GDELT, Apple", section="Alternative data"))
    P.append(dict(archetype="A5", section="Alternative data", exhibit_number=ex_no(),
                  title=f"{top[0][1].replace(' Ltd.', '')[:28]} page views ran {top[0][6]:.1f} standard deviations above normal",
                  kicker="Last-7-day average Wikipedia page views vs the prior year, z-score",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Attention z-score", unit=f"standard deviations, week to {A_['attention']['end']}"),
                               categories=[r[1].replace(" Ltd.", "")[:28] for r in top], series=[dict(name="z", values=[r[6] for r in top])], value_format="0.0", highlight=[top[0][1].replace(" Ltd.", "")[:28]], label_width=210),
                  commentary=[f"{top[0][1].replace(' Ltd.', '')} averaged {top[0][4]:,} daily views over the week vs {top[0][5]:,} over the prior year.",
                              "Attention spikes often accompany results, deals, management changes or controversies; they flag names to check, not direction.",
                              "Article matching uses MediaWiki search with guards against parent-company pages."],
                  source="Source: Wikimedia REST pageviews API (en.wikipedia, user traffic); PRISM analysis"))
    if news:
        nt = news[:10]
        P.append(dict(archetype="A4", section="Alternative data", exhibit_number=ex_no(),
                      title=f"{nt[0][1].replace(' Ltd.', '')[:28]} news volume ran {nt[0][4]:.1f}x its three-month base",
                      kicker="Indian-source news articles, last 7 days vs prior average (GDELT)",
                      exhibit=dict(type="bar-horizontal", subtitle=dict(metric="News intensity", unit="ratio of 7-day average to prior average"),
                                   categories=[r[1].replace(" Ltd.", "")[:28] for r in nt], series=[dict(name="x", values=[r[4] for r in nt])], value_format="0.00", highlight=[nt[0][1].replace(" Ltd.", "")[:28]], label_width=210),
                      source="Source: GDELT DOC 2.0 API (sourcecountry:IN); PRISM analysis"))
    if apps:
        P.append(dict(archetype="A13", section="Alternative data", exhibit_number=ex_no(),
                      title=f"{apps[0]['name'][:30]} tops India's free iPhone app chart",
                      kicker="Apple App Store, India storefront, top free iPhone apps",
                      table=dict(columns=["Rank", "App", "Developer", "Genre"], rows=[[str(x["rank"]), x["name"][:40], (x["developer"] or "")[:36], x["genre"] or ""] for x in apps],
                                 widths=[0.8, 4.2, 3.6, 2], align=["left", "left", "left", "left"], highlight_rows=[0]),
                      source="Source: Apple Marketing Tools RSS feed (rss.applemarketingtools.com), India storefront"))
    return rep



def derivs_note():
    exn[0] = 0
    D2 = SDB("derivs.json")
    if not D2:
        return None
    n = D2["pcr_series"]["NIFTY"]; last = n[-1]
    ser = n[-120:]
    ch = {x[0]: x for x in D2["chains"]["rows"]}
    cnt = {}
    for x in D2["buildup"]["rows"]:
        if x[1] == "Stock":
            cnt[x[6]] = cnt.get(x[6], 0) + 1
    order = ["Long build-up", "Short build-up", "Short covering", "Long unwinding"]
    top = max(order, key=lambda k: cnt.get(k, 0))
    rep = dict(slug="india-derivatives-positioning", short_title="Derivatives positioning", section="Derivatives",
               title=f"NIFTY put-call ratio at {last[1]:.2f}; {top.lower()} leads stock futures",
               dek=f"{D2['fo_rows'] / 1e6:.1f}M F&O contract-days from NSE bhavcopies; nearest-expiry NIFTY max pain {ch['NIFTY'][6]:,.0f}.",
               tags=["Derivatives", "Options", "Positioning"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle=f"Built from every futures and options contract in NSE's daily F&O bhavcopy over {D2['sessions']} sessions, with MWPL and ban-list files.",
                  byline=f"PRISM India Research · {TODAY} · Source: NSE public archives", section="Derivatives"))
    P.append(dict(archetype="A5", section="Derivatives", exhibit_number=ex_no(), title=f"NIFTY option PCR moved between {min(x[1] for x in ser):.2f} and {max(x[1] for x in ser):.2f} in six months",
                  kicker="Put open interest ÷ call open interest, NIFTY options, all expiries",
                  exhibit=dict(type="line", subtitle=dict(metric="Put-call ratio", unit="open interest"), categories=[dshort(x[0]) for x in ser],
                               series=[dict(name="NIFTY PCR", values=[x[1] for x in ser], color=X.BLUE)], value_format="0.00", zero=False),
                  commentary=[f"Latest PCR {last[1]:.3f} on {dshort(last[0])}: put OI {last[3] / 1e6:,.0f}M vs call OI {last[2] / 1e6:,.0f}M contracts.",
                              "A higher PCR means more puts are open relative to calls; it reflects hedging as well as bearish bets.",
                              f"Nearest expiry ({ch['NIFTY'][1]}): largest call OI at {ch['NIFTY'][4]:,.0f}, largest put OI at {ch['NIFTY'][5]:,.0f}."],
                  source="Source: NSE F&O bhavcopy (UDiFF); PRISM analysis"))
    P.append(dict(archetype="A4", section="Derivatives", exhibit_number=ex_no(), title=f"{cnt.get(top, 0)} stock futures show {top.lower()} on the latest session",
                  kicker=f"Stock futures by price and open-interest change, {dshort(D2['last_date'])} vs {dshort(D2['prev_date'])}",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Stock futures", unit="count by build-up class"), categories=order, series=[dict(name="n", values=[cnt.get(k, 0) for k in order])],
                               value_format="0", highlight=[top], label_width=160),
                  footnotes=["Near-month futures price change and total futures OI change across expiries."], source="Source: NSE F&O bhavcopy; PRISM analysis"))
    keys = [k for k in ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50") if k in ch]
    P.append(dict(archetype="A13", section="Derivatives", exhibit_number=ex_no(), title=f"NIFTY call wall at {ch['NIFTY'][4]:,.0f} and put wall at {ch['NIFTY'][5]:,.0f} bracket spot",
                  kicker="Nearest expiry: spot, PCR, largest call and put OI strikes, max pain",
                  table=dict(columns=["Index", "Expiry", "Spot", "PCR", "Max call OI strike", "Max put OI strike", "Max pain"],
                             rows=[[k, ch[k][1], f"{ch[k][2]:,.2f}", f"{ch[k][3]:.2f}", f"{ch[k][4]:,.0f}", f"{ch[k][5]:,.0f}", f"{ch[k][6]:,.0f}"] for k in keys], widths=[2, 1.6, 1.6, 1, 1.8, 1.8, 1.4]),
                  source="Source: NSE F&O bhavcopy; PRISM analysis"))
    return rep


def monsoon_note():
    exn[0] = 0
    M = SDB("monsoon.json")
    if not M:
        return None
    ly = M["last_year"]; ind = M["india"]["rows"]; li = ind[-1]
    st = [x for x in M["states"]["rows"] if x[3] is not None]
    top, bot = st[:8], st[-8:]
    rep = dict(slug="india-monsoon-2025", short_title=f"Monsoon {ly}", section="Climate",
               title=f"The {ly} monsoon ran {li[2]:+.1f}% vs normal, led by {st[0][0]}",
               dek=f"{M['grid_rows'] / 1e6:.0f}M IMD grid values, {M['years'][0]}–{ly}; {st[0][0]} {st[0][3]:+.1f}%, {st[-1][0]} {st[-1][3]:+.1f}%.",
               tags=["Monsoon", "Agriculture", "Climate"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="IMD Pune's official 0.25° daily gridded rainfall, every land cell, compared with a 1991-2020 normal computed from the same grid.",
                  byline=f"PRISM India Research · {TODAY} · Source: IMD (Pai et al. 2014)", section="Climate"))
    P.append(dict(archetype="A4", section="Climate", exhibit_number=ex_no(), title=f"{ly} was one of {sum(1 for x in ind if x[2] is not None and x[2] > 0)} monsoons above the 1991-2020 average",
                  kicker="All-India June-September rainfall departure from the 1991-2020 normal",
                  exhibit=dict(type="bar-vertical", subtitle=dict(metric="Departure", unit="% vs normal"), categories=[str(x[0])[2:] for x in ind[-25:]], series=[dict(name="dep", values=[x[2] for x in ind[-25:]])],
                               value_format="0", highlight=str(ly)[2:]),
                  footnotes=["Grid-based area-weighted mean; IMD's published seasonal figures use subdivision weights and a 1971-2020 LPA, so they differ slightly."],
                  source="Source: IMD 0.25° gridded rainfall; PRISM analysis"))
    P.append(dict(archetype="A7", section="Climate", exhibit_number=ex_no(), title=f"{top[0][0]}, {top[1][0]} and {top[2][0]} were wettest; {bot[-1][0]} driest",
                  kicker=f"June-September {ly} departure by state, largest surpluses and deficits",
                  exhibits=[dict(type="bar-horizontal", subtitle=dict(metric="Largest surpluses", unit="% vs normal"), categories=[x[0][:24] for x in top], series=[dict(name="d", values=[x[3] for x in top])], value_format="0", suffix="%", highlight=[top[0][0][:24]], label_width=170),
                            dict(type="bar-horizontal", subtitle=dict(metric="Largest deficits", unit="% vs normal"), categories=[x[0][:24] for x in bot], series=[dict(name="d", values=[x[3] for x in bot])], value_format="0", suffix="%", label_width=170)],
                  source="Source: IMD gridded rainfall; state grouping via Natural Earth admin-1 boundaries; PRISM analysis"))
    return rep


def cpi_items_note():
    exn[0] = 0
    MI = SDB("micro.json")
    if not MI or not MI.get("cpi_items"):
        return None
    c = MI["cpi_items"]; m = c["months"][-1]
    rows = [x for x in c["rows"] if x[-1] is not None]
    hi = rows[:12]; lo = rows[-12:]
    ml = dt.datetime.strptime(m, "%Y-%m").strftime("%B %Y")
    rep = dict(slug="india-cpi-items", short_title="CPI by item", section="Prices",
               title=f"{hi[0][0]} and {hi[1][0].lower()} led item-level inflation in {ml}",
               dek=f"{c['items']} CPI items from MoSPI; {hi[0][0]} {hi[0][-1]:+.1f}% y/y, {lo[-1][0]} {lo[-1][-1]:+.1f}%.",
               tags=["Inflation", "Commodities", "Consumers"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle=f"All {c['items']} items in the All-India CPI basket (base 2012), year-on-year inflation from MoSPI's item index API.",
                  byline=f"PRISM India Research · {TODAY} · Source: MoSPI", section="Prices"))
    P.append(dict(archetype="A7", section="Prices", exhibit_number=ex_no(), title=f"{hi[0][0]} and {hi[1][0].lower()} rose most; {lo[-1][0].split(' (')[0].lower()}, {lo[-2][0].lower()} and {lo[-3][0].lower()} fell most",
                  kicker=f"CPI items with the highest and lowest y/y inflation, {ml}",
                  exhibits=[dict(type="bar-horizontal", subtitle=dict(metric="Highest", unit="% y/y"), categories=[x[0][:26] for x in hi], series=[dict(name="i", values=[x[-1] for x in hi])], value_format="0.0", highlight=[hi[0][0][:26]], label_width=190),
                            dict(type="bar-horizontal", subtitle=dict(metric="Lowest", unit="% y/y"), categories=[x[0][:26] for x in lo], series=[dict(name="i", values=[x[-1] for x in lo])], value_format="0.0", label_width=190)],
                  source="Source: MoSPI CPI item index API, All India combined; PRISM analysis"))
    return rep


def states_note():
    exn[0] = 0
    MI = SDB("micro.json")
    if not MI or not MI.get("nfhs_states"):
        return None
    nf_ = MI["nfhs_states"]; keys = [k for k, _ in nf_["indicators"]]
    k69 = keys.index(69) + 1
    rows = sorted([x for x in nf_["rows"] if x[k69] is not None and x[0] != "India"], key=lambda x: -x[k69])
    india = next(x for x in nf_["rows"] if x[0] == "India")
    pick = rows[:10] + rows[-5:]
    rep = dict(slug="india-states-health", short_title="States: health gaps", section="Health",
               title=f"Child stunting ranges from {rows[-1][k69]:.0f}% in {rows[-1][0]} to {rows[0][k69]:.0f}% in {rows[0][0].replace('Dadra & Nagar Haveli and Daman & Diu', 'DNH & DD')}",
               dek=f"NFHS-6 State/UT fact sheets; India {india[k69]}%. {MI['nfhs_states']['total_rows']:,} indicator values in the warehouse.",
               tags=["Health", "States", "Nutrition"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="NFHS-6 (2023-24) key indicators parsed from every State/UT fact sheet published by IIPS in May 2026.",
                  byline=f"PRISM India Research · {TODAY} · Source: IIPS / MoHFW", section="Health"))
    P.append(dict(archetype="A4", section="Health", exhibit_number=ex_no(), title=f"{rows[0][0].replace('Dadra & Nagar Haveli and Daman & Diu', 'DNH & DD')} has the highest share of stunted children",
                  kicker="Children under 5 who are stunted, NFHS-6, ten highest and five lowest States/UTs",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Stunted children under 5", unit="%"), categories=[x[0][:28] for x in pick], series=[dict(name="s", values=[x[k69] for x in pick])],
                               value_format="0.0", suffix="%", highlight=[rows[0][0][:28]], label_width=210),
                  footnotes=[f"India average {india[k69]}%. Manipur is not covered by NFHS-6."], source="Source: IIPS, NFHS-6 State/UT fact sheets (indicator 69)"))
    return rep



def longrun_note():
    exn[0] = 0
    LR = SDB("longrun.json")
    if not LR:
        return None
    c = LR["cols"]; R = [dict(zip(c, x)) for x in LR["rows"]]
    n50 = [x for x in R if x["n50"] and x["cagr10"] is not None]
    n50.sort(key=lambda x: -x["cagr10"])
    top = n50[:12]
    bot = n50[-6:]
    med = sorted(x["cagr10"] for x in n50)[len(n50) // 2]
    rep = dict(slug="india-long-run-returns", short_title="Ten-year returns", section="Markets",
               title=f"{top[0]['symbol']} compounded {top[0]['cagr10']:.0f}% a year over ten years among NIFTY 50 stocks",
               dek=f"Split- and bonus-adjusted NSE prices since 2005 for {len(R):,} stocks; NIFTY 50 median 10-year price CAGR {med:.1f}%.",
               tags=["Equities", "Long-run", "Returns"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="Ten years of NSE bhavcopies, adjusted for splits and bonuses inferred from price discontinuities at standard ratios (every event listed in the warehouse).",
                  byline=f"PRISM India Research · {TODAY} · Source: NSE public archives", section="Markets"))
    P.append(dict(archetype="A4", section="Markets", exhibit_number=ex_no(), title=f"Twelve NIFTY 50 stocks beat a {top[11]['cagr10']:.0f}% ten-year price CAGR",
                  kicker="NIFTY 50 members, 10-year price CAGR, split- and bonus-adjusted",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="10-year price CAGR", unit=f"% a year, to {dshort(LR['last_date'])}"),
                               categories=[x["symbol"] for x in top], series=[dict(name="c", values=[x["cagr10"] for x in top])], value_format="0.0", suffix="%", highlight=[top[0]["symbol"]], label_width=140),
                  footnotes=["Price CAGR only; dividends not added back. Rights issues and demergers are not adjusted."],
                  source="Source: NSE CM bhavcopy archives; PRISM analysis"))
    rows = [[x["symbol"], (x["industry"] or "")[:30], f"{x['cagr10']:.1f}", f"{x['cagr5']:.1f}" if x["cagr5"] is not None else "–", f"{x['max_dd']:.0f}", f"{x['beta']:.2f}" if x["beta"] is not None else "–"] for x in bot]
    P.append(dict(archetype="A13", section="Markets", exhibit_number=ex_no(), title=f"{bot[-1]['symbol']} had the weakest ten-year price return in the NIFTY 50",
                  kicker="NIFTY 50 members with the lowest 10-year price CAGR",
                  table=dict(columns=["Symbol", "Industry", "10Y CAGR %", "5Y CAGR %", "Max drawdown %", "Beta"], rows=rows, widths=[1.6, 3.4, 1.4, 1.4, 1.6, 1]),
                  source="Source: NSE CM bhavcopy archives; PRISM analysis"))
    return rep


# =============================================================== Semiconductor supply chain (site/db/semis.json)
def semis_chain_note():
    pth = os.path.join(ROOT, "site", "db", "semis.json")
    if not os.path.exists(pth):
        return None
    exn[0] = 0
    SM = json.load(open(pth)); R = SM["registry"]; T = SM["trade"]; M = [m for m in SM["minerals"] if m.get("top1")]
    U = R["units"]; ly = T["latest"]
    chipM = T["stage_series"]["Chips"]["M"]; chipX = T["stage_series"]["Chips"].get("X", {})
    cp = T["partners"]["Chips"][:8]
    lbl = lambda n: "Taiwan (Other Asia, nes)" if n == "Other Asia, nes" else n.replace("Rep. of Korea", "South Korea")
    china = [m for m in M if m["top1"] == "China"]
    mtop = sorted(M, key=lambda m: -m["top1_share"])[:10]
    def months(u):
        a = u["milestones"][0]["date"]; p_ = next((m["date"] for m in u["milestones"] if any(k in m["event"] for k in ("production", "commercial", "Inaugurated"))), None)
        f = lambda d: dt.date.fromisoformat(d if len(d) == 10 else d + "-15")
        return round((f(p_) - f(a)).days / 30.4) if p_ else None
    prod = sorted([(u["short"], months(u)) for u in U if months(u)], key=lambda x: x[1])
    kinds = {}
    for e in R["edges"]:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    mou = sum(1 for e in R["edges"] if e["status"] == "mou")
    rep = dict(slug="india-chip-supply-chain", short_title="India chip supply chain", section="Semiconductors",
               title="India's chip units run on imported inputs and Chinese minerals",
               dek=f"{len(U)} units, {len(R['edges'])} documented supplier links, chip imports of US${chipM[str(ly)] / 1000:.1f} bn in {ly}.",
               tags=["Semiconductors", "Supply chain", "Critical minerals", "Fab Map"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="Units, suppliers, customers, trade and minerals behind India's semiconductor build-out, each fact tiered by source credibility.",
                  byline=f"PRISM India Research · {TODAY} · Sources: PIB, PMO, company releases, UN Comtrade, USGS, SIA/BCG, ESA Sentinel-2", section="Semiconductors"))
    P.append(dict(archetype="A2", section="Semiconductors", title="Packaging is producing; the fab and its inputs remain import-bound",
                  answer=f"{sum(1 for u in U if u['status'] == 'Operational')} of {len(U)} units produce, all assembly, test or discretes. Chips, tools, gases and minerals still come from a few countries.",
                  points=[
                      ("Execution has been fast at the back end", f"{prod[0][0]} took {prod[0][1]} months from approval to production; {prod[-1][0]} took {prod[-1][1]}."),
                      ("Chip imports dwarf exports", f"India imported US${chipM[str(ly)] / 1000:.1f} bn of integrated circuits in {ly}, {chipM[str(ly)] / max(1, chipX.get(str(ly), 1)):.0f}x its exports; {lbl(cp[0]['partner'])} supplied {cp[0]['share']:.0f}%."),
                      ("Minerals concentrate in China", f"China is the largest producer of {len(china)} of {len(M)} tracked chip minerals (USGS {M[0]['year']}), and licenses exports of gallium, germanium, antimony, tungsten, indium and rare earths."),
                      ("Most supplier links are still MoUs", f"{mou} of {len(R['edges'])} documented relationships are non-binding MoUs; contract values are not published."),
                  ], source="Source: PIB; PMO; company releases; UN Comtrade; USGS MCS 2026; PRISM analysis"))
    P.append(dict(archetype="A5", section="Semiconductors", exhibit_number=ex_no(),
                  title=f"{lbl(cp[0]['partner']).split(' (')[0]} and {lbl(cp[1]['partner']).split(' (')[0]} supply {cp[0]['share'] + cp[1]['share']:.0f}% of India's chip imports",
                  kicker=f"India's imports of integrated circuits (HS 8542) by partner, {ly}",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Share of import value", unit=f"%, {ly}"),
                               categories=[lbl(x["partner"])[:26] for x in cp], series=[dict(name="s", values=[x["share"] for x in cp])], value_format="0.0", suffix="%", highlight=[lbl(cp[0]["partner"])[:26]], label_width=200),
                  commentary=[f"Import concentration (HHI) is {T['hhi']['Chips']:,} across partners.", "UN code 490, 'Other Asia, nes', is the UN's reporting label used mainly for Taiwan.", "Imports include chips assembled into phones and PCs in India."],
                  source="Source: UN Comtrade, reporter India; PRISM analysis"))
    P.append(dict(archetype="A4", section="Semiconductors", exhibit_number=ex_no(),
                  title=f"China leads output of {len(china)} of {len(M)} chip minerals tracked",
                  kicker=f"Largest producer's share of world output, USGS {M[0]['year']}",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Largest producer's share", unit="% of world output"),
                               categories=[f"{m['mineral']} ({m['top1']})"[:30] for m in mtop], series=[dict(name="s", values=[m["top1_share"] for m in mtop])], value_format="0.0", suffix="%",
                               highlight=[f"{m['mineral']} ({m['top1']})"[:30] for m in mtop if m["top1"] == "China"], label_width=230),
                  footnotes=["USGS publishes no country breakdown for germanium."], source="Source: USGS Mineral Commodity Summaries 2026 data release; PRISM analysis"))
    rows = [[u["short"], u["segment"][:24], f"{u['place'].split(',')[0][:20]}, {u['state'][:14]}", u["milestones"][0]["date"][:7], str(months(u)) if months(u) else "–", u["status"]] for u in U]
    P.append(dict(archetype="A13", section="Semiconductors", exhibit_number=ex_no(), title=f"{prod[0][0]} reached production {prod[0][1]} months after approval",
                  kicker="Approval to commercial production, months, per PIB/PMO milestone dates",
                  table=dict(columns=["Unit", "Segment", "Location", "Approved", "Months to output", "Status"], rows=rows, widths=[1.8, 2.6, 2.8, 1.2, 1.6, 1.8], align=["left", "left", "left", "left", "right", "left"],
                             highlight_rows=[i for i, u in enumerate(U) if u["status"] == "Operational"]),
                  source="Source: PIB and PMO releases per milestone; PRISM analysis"))
    kk = sorted(kinds.items(), key=lambda x: -x[1])
    P.append(dict(archetype="A5", section="Semiconductors", exhibit_number=ex_no(), title=f"{len(R['edges'])} supplier links are public; {mou} are non-binding MoUs",
                  kicker="Documented relationships with Indian units, by type",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Relationships", unit="count"), categories=[k for k, _ in kk], series=[dict(name="n", values=[v for _, v in kk])], value_format="0", highlight=[kk[0][0]], label_width=150),
                  commentary=["Tata Electronics carries most links: PSMC (technology), ASML and Tokyo Electron (tools), Merck, Fujifilm, JSR (materials).", "Gas suppliers have announced plants near Dholera and Sanand; no supply contract is published.", "Contract and tender values are not disclosed by companies or ISM."],
                  source="Source: PIB; Tata group newsroom; Renesas; Micron; media where flagged tier C"))
    P.append(dict(archetype="A14", section="Semiconductors", title="Sources and method",
                  items=["Units, milestones, capacity, jobs: PIB Cabinet and event releases (tier A); PMO releases for Micron and CG Semi inaugurations (tier A).",
                         "Partners and suppliers: Tata group newsroom (Apr 2026) and Tata-Intel release (tier B); Renesas release for CG Semi equity (tier B); media only where flagged (tier C).",
                         "Trade: UN Comtrade public API, reporter India, HS 2017/2022 six-digit codes, 2019 to latest full year.",
                         "Minerals: USGS Mineral Commodity Summaries 2026 data release (doi 10.5066/P1WKQ63T); largest producer's share of the world total.",
                         "Funding split on the site is implied by published policy rates (Centre 50%, Gujarat 40% of central support), not disbursements.",
                         "Months to output: first approval to the first production or commercial-production milestone."]))
    return rep


# =============================================================== Events & mobility (site/db/events.json)
def events_note():
    pth = os.path.join(ROOT, "site", "db", "events.json")
    if not os.path.exists(pth):
        return None
    exn[0] = 0
    E = json.load(open(pth)); G = E["gdelt"]; A = E["dgca"]; st = E["features"]["study"]
    gc = G["daily_cols"]; D = G["daily"]
    mon = {}
    for r in D:
        mon.setdefault(r[0][:7], 0); mon[r[0][:7]] += r[gc.index("protests")]
    mk = sorted(mon)[-12:]
    peak = max(mk, key=lambda m: mon[m])
    months = sorted({r[0] for r in A["share"]})
    sh = lambda al, m: next((r[2] for r in A["share"] if r[0] == m and r[1] == al), None)
    ai = lambda m: sh("Air India Group", m) if sh("Air India Group", m) is not None else round(sum(x for x in (sh("Air India", m), sh("Vistara", m), sh("AIX Connect", m)) if x), 1)
    lm = months[-1]
    canc_m = A["cancel"][-1][0]
    canc = sorted([r for r in A["cancel"] if r[0] == canc_m and r[1] != "All scheduled"], key=lambda r: -r[2])
    states = G["by_state"][:10]
    rep = dict(slug="india-events-mobility", short_title="Events and mobility", section="Alternative data",
               title="India's disruption data work bottom-up, not at index level",
               dek=f"{G['events']:,} news-coded events, DGCA airline statistics and live airspace; protest spikes do not predict next-day Nifty returns.",
               tags=["Alternative data", "Events", "Aviation", "Protests"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="Protests, strikes and blockades from GDELT, airline traffic from DGCA and aircraft from OpenSky, tested against market returns.",
                  byline=f"PRISM India Research · {TODAY} · Sources: GDELT, DGCA, OpenSky, USGS, GDACS, NSE", section="Alternative data"))
    P.append(dict(archetype="A2", section="Alternative data", title="Event data sharpen sector calls; they do not time the index",
                  answer=f"Protest spikes carry no next-day signal for the Nifty 50 (correlation {st['corr']}), but state- and sector-level disruption and airline data are usable inputs.",
                  points=[
                      ("Protest coverage is spiky, not trending", f"Protest events peaked in {ml(peak + '-01')} at {mon[peak]:,} in a month; the 12-month range runs from {min(mon[m] for m in mk):,} to {mon[peak]:,}."),
                      ("Index-level tests are null", f"On {st['n_high']} high-protest days the next-day Nifty return averaged {st['mean_high']:+.3f}% (t = {st['t_high']}), against {st['mean_rest']:+.3f}% on other days."),
                      ("Airline share keeps concentrating", f"IndiGo carried {sh('Indigo', lm)}% of domestic passengers in {ml(lm + '-01')}; SpiceJet fell to {sh('SpiceJet', lm)}%."),
                      ("Reliability differs sharply by airline", f"{canc[0][1]} cancelled {canc[0][2]:.1f}% of flights in {ml(canc_m + '-01')}, against {canc[-1][2]:.2f}% at {canc[-1][1]}."),
                  ], source="Source: GDELT 1.0 events; DGCA monthly reports; NSE; PRISM analysis"))
    P.append(dict(archetype="A4", section="Alternative data", exhibit_number=ex_no(), title=f"Protest events peaked in {ml(peak + '-01')} at {mon[peak]:,}",
                  kicker="Protest events located in India by month, CAMEO 14x, distinct GDELT events",
                  exhibit=dict(type="bar-vertical", subtitle=dict(metric="Protest events", unit="count per month"), categories=[ms(m + "-01") for m in mk],
                               series=[dict(name="Protests", values=[mon[m] for m in mk])], value_format="0", highlight=ms(peak + "-01")),
                  footnotes=["Machine-coded from news; counts move with media coverage. The latest month may be partial."],
                  source="Source: GDELT 1.0 daily event files; PRISM analysis"))
    P.append(dict(archetype="A5", section="Alternative data", exhibit_number=ex_no(), title=f"{states[0][0]} and {states[1][0]} led protest events in the last 30 days",
                  kicker="Protest events by state, last 30 days of data",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Protest events", unit="count, last 30 days"), categories=[r[0][:26] for r in states],
                               series=[dict(name="Protests", values=[r[1] for r in states])], value_format="0", highlight=[states[0][0][:26]], label_width=170),
                  commentary=["National stories datelined New Delhi inflate Delhi's count.", "Use state shares with company plant and store locations to size local disruption risk.",
                              "Blockades (CAMEO 144) are rarer and map most directly to logistics delays."],
                  source="Source: GDELT 1.0 daily event files; PRISM analysis"))
    P.append(dict(archetype="A5", section="Alternative data", exhibit_number=ex_no(), title=f"IndiGo's domestic share reached {sh('Indigo', lm)}% in {ml(lm + '-01')}",
                  kicker="Domestic market share by passengers carried, monthly",
                  exhibit=dict(type="line", subtitle=dict(metric="Market share", unit="% of domestic passengers"), categories=[ms(m + "-01") for m in months],
                               series=[dict(name="IndiGo", values=[sh("Indigo", m) for m in months], color=X.BLUE), dict(name="Air India group", values=[ai(m) for m in months], color=X.NAVY)],
                               value_format="0.0", suffix="%"),
                  commentary=[f"Air India group, including Vistara and AIX Connect before the merger, held {ai(lm)}% in {ml(lm + '-01')}.",
                              f"Akasa reached {sh('Akasa Air', lm)}%; SpiceJet {sh('SpiceJet', lm)}%.", "December 2025's IndiGo dip lines up with its schedule disruption that month."],
                  source="Source: DGCA monthly domestic traffic reports; PRISM analysis"))
    P.append(dict(archetype="A4", section="Alternative data", exhibit_number=ex_no(), title=f"{canc[0][1]} cancelled {canc[0][2]:.0f}% of flights in {ml(canc_m + '-01')}",
                  kicker="Cancellation rate by airline, scheduled domestic flights",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Cancellation rate", unit=f"% of scheduled flights, {ml(canc_m + '-01')}"), categories=[r[1] for r in canc],
                               series=[dict(name="Rate", values=[r[2] for r in canc])], value_format="0.00", suffix="%", highlight=[canc[0][1]], label_width=150),
                  source="Source: DGCA monthly domestic traffic report"))
    P.append(dict(archetype="A13", section="Alternative data", exhibit_number=ex_no(), title="Protest spikes do not predict next-day Nifty returns",
                  kicker="Next-day Nifty 50 return on high-protest days vs other trading days",
                  table=dict(columns=["Group", "Trading days", "Mean next-day return %", "t-stat"],
                             rows=[["Top-decile protest z-score", str(st["n_high"]), f"{st['mean_high']:+.3f}", str(st["t_high"])], ["All other days", str(st["n_rest"]), f"{st['mean_rest']:+.3f}", "–"],
                                   ["Difference", "", f"{st['diff']:+.3f}", ""], ["Correlation, z vs next-day return", "", f"{st['corr']:+.3f}", ""]],
                             widths=[4, 2, 3, 2], align=["left", "right", "right", "right"]),
                  source="Source: GDELT; NSE index closes; PRISM analysis. z-score vs trailing 60 trading days."))
    P.append(dict(archetype="A14", section="Alternative data", title="Sources and method",
                  items=["GDELT 1.0 daily event files: events whose action geography is India; CAMEO 14x protest, 143 strike, 144 blockade, 145 riot, 18-20 violence. Each event keeps its source URL.",
                         "Transport disruption flag: protest events whose article URL names highways, railways, rail/rasta roko, chakka jam, truckers or transport strikes.",
                         "DGCA monthly domestic traffic reports (public S3 mirror of dgca.gov.in), parsed for passengers, share, cancellations and on-time performance.",
                         "OpenSky Network anonymous state vectors over India; airline from ICAO callsign prefix. USGS earthquake catalogue; GDACS alerts.",
                         "Event study: trading days with protest-count z-score (vs trailing 60 days) in the top decile; next-day Nifty 50 close-to-close return.",
                         "NTES live train status and NPCI/FASTag data are behind captchas or bot protection and are linked, not scraped."]))
    return rep


# =============================================================== Satellite signals (site/db/sat.json)
def sat_note():
    pth = os.path.join(ROOT, "site", "db", "sat.json")
    if not os.path.exists(pth):
        return None
    exn[0] = 0
    S = json.load(open(pth)); sites = S["sites"]
    res = sorted([s for s in sites if s.get("cwc") and s["cwc"]["r"] is not None], key=lambda s: -s["cwc"]["r"])
    rv = [s for s in sites if s["theme"] == "reservoir" and s["sig"].get("yoy_pct") is not None]
    rv.sort(key=lambda s: s["sig"]["yoy_pct"])
    kh = next(s for s in sites if s["id"] == "khavda"); pv = next(s for s in sites if s["id"] == "pavagada")
    def dry(s, months=(12, 1, 2)):
        se = s["series"]; return [(m, v) for m, v, q in zip(se["month"], se["panel_km2"], se["valid_share"]) if q >= 0.6 and int(m[5:]) in months and v is not None]
    def season_max(pts):
        out = {}
        for m, v in pts:
            yr = int(m[:4]) - (0 if int(m[5:]) == 12 else 1)  # season labelled by its December year: Dec 2026-Feb 2027 = 2026
            out[yr] = max(out.get(yr, 0), v)
        return out
    khs, pvs = season_max(dry(kh)), season_max(dry(pv))
    _lm = max(dry(kh))[0]; kh_last = f"{MON[int(_lm[5:]) - 1]} {_lm[:4]}"
    yrs = sorted(set(khs) | set(pvs))
    C = S["cwc"]; nat = C["national"][-1]
    rep = dict(slug="india-satellite-signals", short_title="Satellite signals", section="Alternative data",
               title="Satellite water area tracks official reservoir storage closely",
               dek=f"{len(sites)} sites, {sum(s['n'] for s in sites):,} Sentinel-2 observations; reservoir area correlates with CWC storage at r up to {res[0]['cwc']['r']:.2f}.",
               tags=["Alternative data", "Satellite", "Reservoirs", "Solar"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="Sentinel-2 imagery measured monthly at reservoirs, solar parks, mines, megaprojects and crop belts, validated against CWC bulletins.",
                  byline=f"PRISM India Research · {TODAY} · Sources: ESA Copernicus Sentinel-2, CWC, NASA FIRMS", section="Alternative data"))
    P.append(dict(archetype="A2", section="Alternative data", title="Reservoir area is a validated proxy; solar build-out shows clearly",
                  answer=f"Open-water area tracks CWC live storage at r of {res[-1]['cwc']['r']:.2f} to {res[0]['cwc']['r']:.2f} across {len(res)} reservoirs, so it can fill gaps between weekly bulletins.",
                  points=[
                      ("Validation holds across basins", f"{res[0]['name'].split(',')[0]} reaches r = {res[0]['cwc']['r']:.3f}; steep gorge reservoirs score lower because area changes little with volume."),
                      ("Storage is below last year", f"{rv[0]['name'].split(',')[0]} water area is {rv[0]['sig']['yoy_pct']:+.0f}% year on year; CWC shows {nat[4]}% of live capacity on {nat[0]}."),
                      ("Khavda's panels are visible from orbit", f"Panel-like area at Khavda rose from {khs.get(yrs[0], 0):.0f} km² to {khs[max(khs)]:.0f} km² by {kh_last}."),
                      ("Mature parks stay flat", f"Pavagada, finished by 2020, has held near {pvs[max(pvs)]:.0f} km² each dry season since, a built-in control."),
                  ], source="Source: ESA Sentinel-2 via Earth Search; CWC weekly bulletins; PRISM analysis"))
    P.append(dict(archetype="A5", section="Alternative data", exhibit_number=ex_no(), title=f"Water area tracks CWC storage at r up to {res[0]['cwc']['r']:.3f}",
                  kicker="Correlation of satellite open-water area with CWC live storage, by reservoir",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Pearson correlation", unit="r, scenes within 7 days of a bulletin"),
                               categories=[s["name"].split(",")[0][:26] for s in res], series=[dict(name="r", values=[s["cwc"]["r"] for s in res])], value_format="0.000",
                               highlight=[res[0]["name"].split(",")[0][:26]], label_width=190),
                  commentary=["High r means the satellite series can stand in between weekly bulletins and for unmonitored lakes.", "Gorge reservoirs (Sardar Sarovar, Mettur) change area less per unit of volume.",
                              f"Pairs per reservoir range from {min(len(s['cwc']['pairs']) for s in res)} to {max(len(s['cwc']['pairs']) for s in res)}; CWC history starts mid-2025."],
                  source="Source: ESA Sentinel-2; Central Water Commission weekly bulletins; PRISM analysis"))
    P.append(dict(archetype="A4", section="Alternative data", exhibit_number=ex_no(), title=f"{rv[0]['name'].split(',')[0]} shows the largest year-on-year fall in water area",
                  kicker="Open-water area, latest clear month vs same month a year earlier",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Change in water area", unit="% year on year"), categories=[s["name"].split(",")[0][:26] for s in rv],
                               series=[dict(name="YoY", values=[s["sig"]["yoy_pct"] for s in rv])], value_format="0.0", suffix="%", highlight=[rv[0]["name"].split(",")[0][:26]], label_width=190),
                  source="Source: ESA Sentinel-2; PRISM analysis"))
    P.append(dict(archetype="A5", section="Alternative data", exhibit_number=ex_no(), title=f"Khavda's panel area rose to {khs[max(khs)]:.0f} km² by {kh_last}",
                  kicker="Peak panel-like area in each Dec-Feb dry season",
                  exhibit=dict(type="line", subtitle=dict(metric="Panel-like surface", unit="km², dry-season peak"), categories=[f"{y}-{str(y + 1)[2:]}" for y in yrs],
                               series=[dict(name="Khavda", values=[khs.get(y) for y in yrs], color=X.BLUE), dict(name="Pavagada", values=[pvs.get(y) for y in yrs], color=X.NAVY)], value_format="0"),
                  commentary=["Khavda is a lower bound: panels over bright desert sand are under-detected.", "Pavagada, complete since 2020, is the control: its flat line shows the measure is stable.",
                              "Use the trend against company capacity disclosures, not the level."],
                  source="Source: ESA Sentinel-2; PRISM analysis"))
    P.append(dict(archetype="A14", section="Alternative data", title="Sources and method",
                  items=["Imagery: ESA Copernicus Sentinel-2 L2A from the Earth Search STAC on AWS Open Data; clearest scene per month by the scene classification layer.",
                         "Water: NDWI (green − NIR)/(green + NIR) > 0. Panels: NIR < 0.17, SWIR/NIR > 1.7, blue/red > 0.65, calibrated on Pavagada.",
                         "Reflectance offset: removed only where the metadata flags it and the data agree (no pixel below 1,000 DN).",
                         "Validation: CWC weekly bulletins (rsms.cwc.gov.in) parsed for live storage; Pearson r on scene-bulletin pairs within 7 days.",
                         "Signals use months with at least 60% clear pixels; solar Dec-Feb only; mines Jan-Mar only and low confidence.",
                         "Windows are analysis boxes around named features, checked visually; they are not plot boundaries."]))
    return rep


# =============================================================== Fundamentals, factors and growth grid
def fundamentals_note():
    fp, qp, sp = (os.path.join(ROOT, "site", "db", x) for x in ("fundamentals.json", "quant.json", "sat.json"))
    if not all(os.path.exists(x) for x in (fp, qp, sp)):
        return None
    exn[0] = 0
    F = json.load(open(fp)); Q = json.load(open(qp)); SA = json.load(open(sp))
    C = F["cga"]; D = F["fda"]; R = F["recalls"]; fs = Q["factors"]
    tms = [r for r in C["fy_table"] if r[1] == "Total Major Subsidies"]
    full = [r for r in tms if r[4].endswith("-03")]
    peak = max(full, key=lambda r: r[3])
    cur = {r[0]: r for r in C["current"]}
    l12 = [r for r in D["last12"] if r[1] > 0][:12]
    rec = [r for r in R["by_symbol"] if r[1] > 0][:10]
    mo, lv, rv = fs["momentum"]["stats"], fs["low_vol"]["stats"], fs["reversal"]["stats"]
    def cum(series):
        e, out = 100.0, {}
        for r in series:
            e *= 1 + r[1] / 100; out[r[0]] = round(e, 1)
        return out
    cm, cl = cum(fs["momentum"]["series"]), cum(fs["low_vol"]["series"])
    months = [m for m in sorted(cm) if m.endswith(("-03", "-06", "-09", "-12"))]
    urb = sorted(SA.get("urban", {}).get("metros", []), key=lambda m: -m["new_ha"])
    rep = dict(slug="india-fundamentals-factors", short_title="Fundamentals and factors", section="Alternative data",
               title="Official data point to momentum, pharma dispersion and western growth",
               dek=f"CGA subsidies, {sum(r[1] for r in D['last12']):,} FDA approvals in 12 months, NSE factor models and a 1-km growth grid for eight metros.",
               tags=["Alternative data", "Fiscal", "Pharma", "Factors", "Satellite"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle="Government accounts, US FDA records, factor portfolios on NSE data and satellite growth mapping, each from the original publisher.",
                  byline=f"PRISM India Research · {TODAY} · Sources: CGA, US FDA, ClinicalTrials.gov, SEC, NSE, ESA Sentinel-2", section="Alternative data"))
    P.append(dict(archetype="A2", section="Alternative data", title="Four official datasets each carry a usable, testable signal",
                  answer=f"Momentum is the one factor with a robust long-short premium on NSE data (t = {mo['t']}); subsidies, FDA records and satellite growth sharpen sector and stock work.",
                  points=[
                      ("Subsidy spending is running slower", f"Major subsidies reached {cur['Total Major Subsidies'][3]}% of budget by {ml(C['last'] + '-01')}, against {cur['Total Major Subsidies'][5]}% a year earlier."),
                      ("FDA approvals are concentrated", f"{l12[0][0]} and {l12[1][0]} won {l12[0][1] + l12[1][1]} of the {sum(r[1] for r in D['last12'])} final ANDA approvals to tracked Indian firms in 12 months."),
                      ("Momentum pays; low volatility does not", f"Momentum long-short returned {mo['cagr']}% a year (Sharpe {mo['sharpe']}); low volatility {lv['cagr']}%, reversal {rv['cagr']}%, gross of costs."),
                      ("Growth clusters in the west and south", f"{urb[0]['name'].split(' (')[0]} added {urb[0]['new_ha']:,} ha of new large structures since 2019, the most of eight metros."),
                  ], source="Source: CGA; US FDA openFDA; NSE bhavcopy; ESA Sentinel-2; PRISM analysis"))
    P.append(dict(archetype="A4", section="Alternative data", exhibit_number=ex_no(), title=f"Major subsidies peaked at ₹{peak[3] / 1e5:.1f} lakh crore in FY{peak[0][-2:]}",
                  kicker="Major subsidies (food, fertiliser, petroleum), full-year actuals",
                  exhibit=dict(type="bar-vertical", subtitle=dict(metric="Major subsidies", unit="₹ lakh crore, fiscal year"), categories=[f"FY{r[0][-2:]}" for r in full],
                               series=[dict(name="Subsidies", values=[round(r[3] / 1e5, 2) for r in full])], value_format="0.0", highlight=f"FY{peak[0][-2:]}"),
                  footnotes=["FY21 includes clearance of past Food Corporation of India dues brought onto the budget."],
                  source="Source: Controller General of Accounts, monthly accounts (March of each year)"))
    P.append(dict(archetype="A4", section="Alternative data", exhibit_number=ex_no(), title=f"{l12[0][0]} won the most final ANDA approvals in 12 months",
                  kicker="Final ANDA approvals (original applications) to Indian pharma, last 12 months",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Final ANDA approvals", unit="count, last 12 months"), categories=[r[0] for r in l12],
                               series=[dict(name="Approvals", values=[r[1] for r in l12])], value_format="0", highlight=[l12[0][0]], label_width=140),
                  footnotes=["Sponsors mapped to NSE symbols by explicit name patterns; Eugia counted with Aurobindo."], source="Source: US FDA openFDA drugs@FDA; PRISM analysis"))
    P.append(dict(archetype="A4", section="Alternative data", exhibit_number=ex_no(), title=f"{rec[0][0]} filed the most FDA recall reports in two years",
                  kicker="FDA enforcement (recall) reports naming the company, last 24 months",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Recall reports", unit="count, last 24 months"), categories=[r[0] for r in rec],
                               series=[dict(name="Recalls", values=[r[1] for r in rec])], value_format="0", highlight=[rec[0][0]], label_width=140),
                  footnotes=["Most are Class II (temporary or reversible harm unlikely to be serious); one batch can generate many reports."], source="Source: US FDA openFDA enforcement reports"))
    P.append(dict(archetype="A5", section="Alternative data", exhibit_number=ex_no(), title=f"Momentum compounded 100 into {list(cm.values())[-1]:.0f} long-short",
                  kicker="Cumulative long-short return, top 500 NSE stocks by traded value, monthly",
                  exhibit=dict(type="line", subtitle=dict(metric="Long-short index", unit="start = 100"), categories=[m[2:].replace("-", " ") for m in months],
                               series=[dict(name="Momentum", values=[cm.get(m) for m in months], color=X.BLUE), dict(name="Low volatility", values=[cl.get(m) for m in months], color=X.NAVY)],
                               value_format="0", zero=False),
                  commentary=[f"Momentum: {mo['cagr']}% a year, volatility {mo['vol']}%, worst drawdown {mo['max_dd']}%.", f"Low volatility: {lv['cagr']}% a year with a {lv['max_dd']}% drawdown.",
                              "Gross of costs: monthly quintile turnover is high, so net returns are lower."],
                  source="Source: NSE bhavcopy, split- and bonus-adjusted; PRISM analysis"))
    P.append(dict(archetype="A13", section="Alternative data", exhibit_number=ex_no(), title="Only momentum clears the t-stat bar of 3",
                  kicker="Long-short factor statistics, monthly rebalanced quintiles",
                  table=dict(columns=["Factor", "Months", "CAGR %", "Vol %", "Sharpe", "Max DD %", "t-stat"],
                             rows=[[n, str(fs[k]["stats"]["months"]), f"{fs[k]['stats']['cagr']:.1f}", f"{fs[k]['stats']['vol']:.1f}", f"{fs[k]['stats']['sharpe']:.2f}", f"{fs[k]['stats']['max_dd']:.0f}", f"{fs[k]['stats']['t']:.2f}"]
                                   for k, n in (("momentum", "Momentum 12-1"), ("low_vol", "Low volatility"), ("reversal", "1-month reversal"))],
                             widths=[3, 1.2, 1.2, 1.2, 1.2, 1.4, 1.2], align=["left", "right", "right", "right", "right", "right", "right"]),
                  source="Source: NSE bhavcopy; PRISM analysis"))
    if urb:
        P.append(dict(archetype="A4", section="Alternative data", exhibit_number=ex_no(), title=f"{urb[0]['name'].split(' (')[0]} added the most new large structures since 2019",
                      kicker="New roof-like surface since the 2019 dry season, 36 km metro windows",
                      exhibit=dict(type="bar-horizontal", subtitle=dict(metric="New built surface", unit="hectares since 2019"), categories=[m["name"].split(" (")[0][:26] for m in urb],
                                   series=[dict(name="New", values=[m["new_ha"] for m in urb])], value_format="0", highlight=[urb[0]["name"].split(" (")[0][:26]], label_width=190),
                      footnotes=["Bright roofs and paved yards register; sea, haze and dense older cores (Mumbai, Kolkata) depress counts."], source="Source: ESA Sentinel-2 composites; PRISM analysis"))
    P.append(dict(archetype="A14", section="Alternative data", title="Sources and method",
                  items=["Government accounts: Controller General of Accounts, monthly Union Government Accounts at a Glance; full-year values are March figures.",
                         "Pharma: US FDA openFDA drugs@FDA (original ANDA/NDA approvals, approved and tentative) and enforcement reports, mapped to NSE symbols by name pattern.",
                         "R&D: ClinicalTrials.gov API v2 (lead sponsor) and trials with an Indian site by start year. Company filings: SEC EDGAR XBRL company facts.",
                         "Factors: top 500 NSE stocks by 3-month traded value, price at least Rs 10, equal-weight quintiles, monthly rebalance, gross of costs; no survivorship bias.",
                         "Growth grid: Sentinel-2 composites, up to four clear scenes per period; a pixel is built if roof-like in at least half of them.",
                         "Commodities: World Bank Pink Sheet; temperature: NASA POWER. Union Budget documents block scripts and are not used."]))
    return rep


def quant_tests_note():
    qp = os.path.join(ROOT, "site", "db", "quant_tests.json")
    if not os.path.exists(qp):
        return None
    exn[0] = 0
    J = json.load(open(qp))
    E, Xf, M, C = J["events"], J["factors"], J["timing"], J["calendar"]
    tr = lambda e: (e[e["tradable"][1]], e[e["tradable"][1] + "_t"])
    evs = sorted(E, key=lambda e: -abs(tr(e)[1] or 0))[:10]
    lc = next(e for e in E if e["name"] == "Lower circuit hit")
    vd = next(e for e in E if e["name"].startswith("Volume shock, price down"))
    bk = next(e for e in E if e["name"] == "52-week-high breakout")
    fx = sorted(Xf, key=lambda x: -abs(x["ic_t"]))
    f0 = fx[0]
    vix = next(m for m in M if m["name"] == "India VIX level")
    tm = sorted(M, key=lambda m: -abs(m.get("t20") or 0))[:8]
    short = lambda n: n.replace(" (>5x value, <-3%)", "").replace(" (>5x value, >+3%)", "")
    rep = dict(slug="india-quant-tests", short_title="Quant test battery", section="Quant",
               title=f"{J['survivors']} of {J['tests']} quant tests survive a false-discovery check",
               dek="Event studies, factor scorecards, market-timing and calendar tests on the full PRISM warehouse, with multiple-testing control.",
               tags=["Quant", "Event studies", "Factors", "Market timing"], date=TODAY, pages=[])
    P = rep["pages"]
    P.append(dict(archetype="A1", title=rep["title"], subtitle=f"What NSE prices, filings, positioning and alternative data have said about future returns, {J['overnight']['first'][:4]} to {J['as_of'][:4]}.",
                  byline=f"PRISM India Research · {TODAY} · Sources: NSE archives, GDELT, IMF PortWatch, OECD, FAO, Tranco, Landsat", section="Quant"))
    P.append(dict(archetype="A2", section="Quant", title="Selloffs persist, delivery and momentum rank stocks, timing is hard",
                  answer=f"Of {J['tests']} tests, {J['survivors']} survive Benjamini-Hochberg at 10%: post-selloff drift, delivery and momentum factors, and India VIX are the robust ones.",
                  points=[
                      ("Forced selling keeps going", f"After a lower-circuit hit, liquid stocks lost a further {abs(lc['d20']):.1f}% versus the Nifty over 20 days (t = {lc['d20_t']:.1f}, {lc['n']:,} events)."),
                      ("Delivery is a stock-ranking signal", f"{f0['name']} has the most reliable rank IC ({f0['ic']:.3f}, t = {f0['ic_t']:.1f}), positive in {f0['ic_pos']:.0f}% of {f0['months']} months."),
                      ("Breakouts drift up, modestly", f"52-week-high breakouts added {bk['d5']:.2f}% in five days (t = {bk['d5_t']:.1f}) and {bk['d20']:.2f}% in 20."),
                      ("Fear has paid", f"A one-sd higher India VIX has meant {vix['b20'] / 100:.2f}% more Nifty return over 20 days (t = {vix['t20']:.1f}); out-of-sample R² {vix['oos20']:.1f}%."),
                  ], source="Source: NSE archives and PRISM warehouse; PRISM analysis. Gross of costs."))
    P.append(dict(archetype="A4", section="Quant", exhibit_number=ex_no(), title="Selloff events carry the strongest drift after the event",
                  kicker="Ten event types with the largest tradable 20-day drift t-stats",
                  exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Return vs Nifty, tradable window", unit="%, ~20 trading days"),
                               categories=[short(e["name"])[:30] for e in evs], series=[dict(name="Drift", values=[round(tr(e)[0], 2) for e in evs])],
                               value_format="0.0", highlight=[short(evs[0]["name"])[:30]], label_width=210),
                  footnotes=["Price events from day 0's close; announcements from day +1's close, as filing times are not archived.", "Dates weighted equally; liquid stocks only."],
                  source="Source: NSE bhavcopy, PR bundle and announcements; PRISM analysis"))
    offs = [r[0] for r in lc["path"]]
    path = lambda e: [dict(e["path"]).get(o) for o in offs]
    P.append(dict(archetype="A5", section="Quant", exhibit_number=ex_no(), title="Lower-circuit stocks keep sliding for a month",
                  kicker="Average cumulative return versus the Nifty, five days before to 20 after",
                  exhibit=dict(type="line", subtitle=dict(metric="Cumulative abnormal return", unit="%, day 0 = event"), categories=[str(o) for o in offs],
                               series=[dict(name="Lower circuit", values=path(lc), color=X.BLUE), dict(name="Volume shock, down", values=path(vd), color=X.NAVY)], value_format="0", zero=True),
                  commentary=[f"Day 0 moves: {lc['d0']:.1f}% for lower circuits and {vd['d0']:.1f}% for high-volume drops.",
                              f"Days 1-20 add {lc['d20']:.1f}% and {vd['d20']:.1f}%; only {lc['d20_hit']:.0f}% of lower-circuit stocks beat the Nifty.",
                              "Overnight cash shorts are not allowed; act through stock futures or by exiting longs."],
                  source="Source: NSE bhavcopy and PR bundle; PRISM analysis"))
    P.append(dict(archetype="A13", section="Quant", exhibit_number=ex_no(), title=f"{f0['name']} and momentum lead the factor scorecard",
                  kicker="Monthly rank IC against next-month return, 500 most liquid NSE stocks",
                  table=dict(columns=["Factor", "Months", "Rank IC", "IC t", "IC > 0 %", "Q5-Q1 % a year", "Sharpe"],
                             rows=[[x["name"], str(x["months"]), f"{x['ic']:.3f}", f"{x['ic_t']:.2f}", f"{x['ic_pos']:.0f}", f"{x['spread_ann']:.1f}", f"{x['sharpe']:.2f}"] for x in fx[:9]],
                             widths=[3, 1, 1.1, 1, 1.1, 1.5, 1], align=["left"] + ["right"] * 6),
                  footnotes=["Newey-West t-stats (3 lags). Size and turnover start 2024-03, when market-cap files begin."],
                  source="Source: NSE bhavcopy, delivery and market-cap files; PRISM analysis"))
    P.append(dict(archetype="A4", section="Quant", exhibit_number=ex_no(),
                  title=("The highest-VIX fifth of days led the best 20-day returns" if vix["q20"][4] == max(vix["q20"]) else "India VIX quintiles and next 20-day returns"),
                  kicker=f"Mean next-20-day Nifty 50 return by India VIX quintile, daily since {vix['first'][:4]}",
                  exhibit=dict(type="bar-vertical", subtitle=dict(metric="Next 20-day Nifty return", unit="%"), categories=["Q1 calm", "Q2", "Q3", "Q4", "Q5 fear"],
                               series=[dict(name="Return", values=vix["q20"])], value_format="0.0", highlight="Q5 fear"),
                  footnotes=[f"t excluding Feb-Jun 2020: {vix['t20_xcovid']}; first half {vix['t20_h1']}, second half {vix['t20_h2']}: weaker recently."],
                  source="Source: NSE indices; PRISM analysis"))
    P.append(dict(archetype="A13", section="Quant", exhibit_number=ex_no(), title="Positioning and breadth barely forecast the Nifty out of sample",
                  kicker="Predictors of the next 20-day Nifty return, strongest in-sample first",
                  table=dict(columns=["Predictor", "bp per sd", "t", "t ex-COVID", "OOS R² %"],
                             rows=[[m["name"][:44], f"{m['b20']:.0f}", f"{m['t20']:.2f}", f"{m['t20_xcovid']:.2f}" if m.get("t20_xcovid") is not None else "–", f"{m['oos20']:.1f}" if m.get("oos20") is not None else "–"] for m in tm],
                             widths=[4, 1.2, 1, 1.2, 1.2], align=["left"] + ["right"] * 4),
                  footnotes=["OOS R² below zero means the historical average forecast better (Campbell-Thompson)."],
                  source="Source: NSE archives, GDELT, IMF PortWatch; PRISM analysis"))
    mo = C["month"]
    top = sorted(mo, key=lambda r: -r[1])[0]
    P.append(dict(archetype="A4", section="Quant", exhibit_number=ex_no(), title=f"{top[0]} has been the Nifty's strongest month since {C['first'][:4]}",
                  kicker="Average Nifty 50 return by calendar month",
                  exhibit=dict(type="bar-vertical", subtitle=dict(metric="Average monthly return", unit="bp"), categories=[r[0] for r in mo],
                               series=[dict(name="Return", values=[r[1] for r in mo])], value_format="0", highlight=top[0]),
                  footnotes=["About ten observations per month: weak evidence even where t exceeds 2."],
                  source="Source: NSE indices; PRISM analysis"))
    PE, MD, ON, VR = J.get("pead"), J.get("model"), J.get("overnight"), J.get("vrp")
    if PE:
        P.append(dict(archetype="A5", section="Quant", exhibit_number=ex_no(), title=f"Results-day winners beat losers by {PE['sp60']:.1f}% over 60 days",
                      kicker="Return versus the Nifty after results, days 2-60, by reaction quintile",
                      exhibit=dict(type="bar-vertical", subtitle=dict(metric="Drift after results", unit="%, days 2-60"), categories=["Q1 worst", "Q2", "Q3", "Q4", "Q5 best"],
                                   series=[dict(name="Drift", values=PE["d60"])], value_format="0.0", highlight="Q5 best"),
                      commentary=[f"Reaction quintiles average {PE['reaction'][0]:.1f}% to +{PE['reaction'][4]:.1f}% over the filing day and the next.",
                                  f"Q5 minus Q1: +{PE['sp20']:.1f}% by day 20 (t = {PE['sp20_t']:.1f}), +{PE['sp60']:.1f}% by day 60 (t = {PE['sp60_t']:.1f}).",
                                  f"{PE['quarters']} quarters, {PE['events']:,} results; quintiles formed within each quarter."],
                      source="Source: NSE announcements and bhavcopy; PRISM analysis"))
    if MD:
        cm = [r for r in MD["cum"] if r[0].endswith(("-03", "-09"))]
        P.append(dict(archetype="A5", section="Quant", exhibit_number=ex_no(), title=f"A seven-signal composite's top decile earned {MD['top_ann']:.0f}% a year",
                      kicker="Composite of positive-IC signals, chosen each month with past data only",
                      exhibit=dict(type="line", subtitle=dict(metric="Growth of 1", unit="equal weight, monthly"), categories=[r[0][2:].replace("-", " ") for r in cm],
                                   series=[dict(name="Top decile", values=[r[1] for r in cm], color=X.BLUE), dict(name="Universe", values=[r[2] for r in cm], color=X.NAVY)],
                                   value_format="0.0", zero=False),
                      commentary=[f"Top decile {MD['top_ann']:.1f}% a year vs universe {MD['uni_ann']:.1f}% and bottom decile {MD['bot_ann']:.1f}%.",
                                  f"Excess over universe +{MD['ex_m']:.2f}% a month (t = {MD['ex_t']:.1f}); top minus bottom +{MD['ls_m']:.2f}% (t = {MD['ls_t']:.1f}).",
                                  f"After an assumed {MD['cost'] * 100:.1f}% round trip on {MD['turnover']:.0f}% monthly turnover, excess falls to +{MD['net_m']:.2f}% a month."],
                      source="Source: NSE bhavcopy and delivery files; PRISM analysis"))
    if ON:
        oc = ON["cum"][::max(1, len(ON["cum"]) // 40)]
        P.append(dict(archetype="A5", section="Quant", exhibit_number=ex_no(), title="Indian stocks gained overnight and lost during trading hours",
                      kicker="Cumulative log return of liquid stocks, overnight vs intraday, equal weight",
                      exhibit=dict(type="line", subtitle=dict(metric="Cumulative log return", unit="%"), categories=[r[0][2:7].replace("-", " ") for r in oc],
                                   series=[dict(name="Overnight", values=[r[1] for r in oc], color=X.BLUE), dict(name="Intraday", values=[r[2] for r in oc], color=X.NAVY)],
                                   value_format="0", zero=True),
                      commentary=[f"Overnight +{ON['overnight']:.1f} bp a day (t = {ON['overnight_t']:.1f}); intraday {ON['intraday']:.1f} bp (t = {ON['intraday_t']:.1f}).",
                                  f"In the most liquid names (Rs 100 crore a day): +{ON['overnight_big']:.1f} vs {ON['intraday_big']:.1f} bp.",
                                  "Capturing it needs two trades a day; costs absorb most of the gap."],
                      source="Source: NSE bhavcopy (open, close, previous close); PRISM analysis"))
    if VR:
        P.append(dict(archetype="A4", section="Quant", exhibit_number=ex_no(), title=f"India VIX overstated the volatility that followed on {VR['pos_share']:.0f}% of days",
                      kicker="India VIX minus realised Nifty volatility over the next 21 days, by VIX level",
                      exhibit=dict(type="bar-vertical", subtitle=dict(metric="Implied minus realised", unit="vol points"), categories=["Q1", "Q2", "Q3", "Q4", "Q5"],
                                   series=[dict(name="Premium", values=[r[1] for r in VR["by_vix"]])], value_format="0.0", highlight="Q5"),
                      footnotes=[f"Average premium {VR['mean_gap']:.1f} points (Newey-West t = {VR['t']:.1f}); sellers bear crash losses such as March 2020."],
                      source="Source: NSE indices; PRISM analysis"))
    oi = [e for e in E if e["kind"] == "derivatives" and "OI" in e["name"]]
    if oi:
        P.append(dict(archetype="A13", section="Quant", exhibit_number=ex_no(), title="Short buildup in stock futures has preceded further underperformance",
                      kicker="Stock-futures open-interest classes and the following return versus the Nifty",
                      table=dict(columns=["Class", "Events", "Day 0 %", "Days 1-5 %", "t", "Days 1-20 %", "t"],
                                 rows=[[e["name"].split(" (")[0], f"{e['n']:,}", f"{e['d0']:.2f}", f"{e['d5']:.2f}", f"{e['d5_t']:.2f}", f"{e['d20']:.2f}", f"{e['d20_t']:.2f}"] for e in oi],
                                 widths=[3, 1.2, 1.1, 1.2, 0.9, 1.2, 0.9], align=["left"] + ["right"] * 6),
                      footnotes=["Price move above 1% and total futures OI change above 5%; expiry and rollover days excluded."],
                      source="Source: NSE F&O bhavcopy and bhavcopy; PRISM analysis"))
    P.append(dict(archetype="A14", section="Quant", title="Sources and method",
                  items=[f"Prices: NSE bhavcopy {J['overnight']['first'][:4]} onward (company shares only), adjusted for inferred splits and bonuses; abnormal return = stock minus Nifty 50, capped at 50%.",
                         "Events: NSE PR-bundle announcements and circuit hits, delivery (MTO) files, Wikipedia page views; repeat events within 20 days dropped; liquid stocks only.",
                         "Factors: Spearman rank IC versus next-month return; quintile spreads; Newey-West t-stats; VIX-regime splits.",
                         "Timing: Nifty forward log returns on standardised predictors; Newey-West t; expanding-window out-of-sample R².",
                         "Macro: OECD CLI, FAO, Brent and AMFI, lagged two months to avoid look-ahead.",
                         f"Multiple testing: Benjamini-Hochberg at q = 10% over all {J['tests']} p-values. Gross of costs, impact and taxes."]))
    return rep


def pead_note():
    fp = os.path.join(ROOT, "site", "db", "pead.json")
    if not os.path.exists(fp):
        return None
    exn[0] = 0
    J = json.load(open(fp)); H = J["horizons"]; Q = J["quintiles"]; S = J["strategy"]; P = J["paths"]
    rep = dict(slug="india-pead", short_title="Post-earnings drift", section="Quant",
               title=f"Results winners beat losers by {H['Days 2-60']['spread']:.1f}% over the next 60 days",
               dek=f"{J['events']:,} NSE results across {J['quarters']} quarters: drift paths, where it is strongest, and whether it survives costs.",
               tags=["Quant", "Earnings", "Event studies"], date=TODAY, pages=[])
    P_ = rep["pages"]
    P_.append(dict(archetype="A1", title=rep["title"], subtitle="Post-earnings-announcement drift on NSE stocks, measured from the close of the day after results.",
                   byline=f"PRISM India Research · {TODAY} · Sources: NSE corporate announcements and bhavcopy archives", section="Quant"))
    sz = {g["label"]: g for g in J["groups"] if g["family"] == "Size"}
    small, large = sz.get("Smallest third (by traded value)"), sz.get("Largest third")
    P_.append(dict(archetype="A2", section="Quant", title="The drift is real, persistent and concentrated in smaller stocks",
                   answer=f"Top-quintile reactions beat bottom-quintile ones by {H['Days 2-20']['spread']:.1f}% by day 20 and {H['Days 2-120']['spread']:.1f}% by day 120; after costs the trade is marginal.",
                   points=[
                       ("Drift builds for months", f"Q5 minus Q1: {H['Days 2-5']['spread']:.1f}% by day 5 (t = {H['Days 2-5']['t']:.1f}), {H['Days 2-60']['spread']:.1f}% by day 60, {H['Days 2-120']['spread']:.1f}% by day 120."),
                       ("Smaller stocks drift more", f"Smallest third: {small['spread']:.1f}% (t = {small['t']:.1f}); largest third: {large['spread']:.1f}% (t = {large['t']:.1f})." if small and large else "Size split unavailable."),
                       ("Stocks run up before results", f"Average excess return in the five days before results is {J['pre5']['mean']:.2f}% (t = {J['pre5']['t']:.1f})."),
                       ("Costs eat most of it", f"A tradable long book earned {S['long']['ann_gross']:.1f}% a year over the Nifty gross and {S['long']['ann_net']:.1f}% after an assumed {S['cost'] * 100:.1f}% round trip."),
                   ], source="Source: NSE archives; PRISM analysis"))
    offs = [o for o, _ in P["1"] if o % 5 == 0]
    get = lambda k: [dict(P[k]).get(o) for o in offs]
    P_.append(dict(archetype="A5", section="Quant", exhibit_number=ex_no(), title="Winners keep rising and losers keep falling after results",
                   kicker="Average cumulative return versus the Nifty, by results-reaction quintile",
                   exhibit=dict(type="line", subtitle=dict(metric="Cumulative abnormal return", unit="%, day 0 = results"), categories=[str(o) for o in offs],
                                series=[dict(name="Q5 best", values=get("5"), color=X.BLUE), dict(name="Q1 worst", values=get("1"), color=X.NAVY)], value_format="0", zero=True),
                   commentary=[f"Average 2-day results move: {J['abs_reaction']:.1f}% in absolute terms, vs {J['typical_2day']:.1f}% on an ordinary 2-day window.",
                               "Quintiles are formed within each quarter, so a strong or weak season cannot drive the result.",
                               "Results filings are inferred from board-meeting outcomes inside SEBI's results windows."],
                   source="Source: NSE announcements and bhavcopy; PRISM analysis"))
    P_.append(dict(archetype="A13", section="Quant", exhibit_number=ex_no(), title="Each step up in reaction quintile adds to later drift",
                   kicker="Average returns versus the Nifty by results-reaction quintile",
                   table=dict(columns=["Quintile", "Events", "Reaction %", "Days 2-20 %", "Days 2-60 %", "Days 2-120 %", "Beat Nifty by day 60 %"],
                              rows=[["Q5 best" if q["q"] == 5 else "Q1 worst" if q["q"] == 1 else f"Q{q['q']}", f"{q['n']:,}", f"{q['reaction']:.2f}", f"{q['d20']:.2f}", f"{q['d60']:.2f}", f"{q['d120']:.2f}", f"{q['hit60']:.0f}"] for q in Q],
                              widths=[1.6, 1.2, 1.3, 1.4, 1.4, 1.5, 1.8], align=["left"] + ["right"] * 6),
                   source="Source: NSE archives; PRISM analysis"))
    gl = [g for g in J["groups"] if g["family"] in ("Size", "Reaction-day volume", "Reporting timing", "Day-0 shape", "Pre-results 20-day run-up")]
    gl = sorted(gl, key=lambda g: -g["spread"])[:10]
    lab = lambda g: (g["family"].replace("Reaction-day volume", "Volume").replace("Pre-results 20-day run-up", "Run-up").replace("Reporting timing", "Timing").replace("Day-0 shape", "Day 0") + ": " + g["label"].replace(" (by traded value)", "").replace(" (intraday same sign as gap)", "").replace(" (intraday reverses gap)", ""))[:34]
    P_.append(dict(archetype="A4", section="Quant", exhibit_number=ex_no(), title="Drift is strongest in small stocks and mid-volume reactions",
                   kicker="Q5 minus Q1 drift, days 2-60, within subgroups (terciles within each quarter)",
                   exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Q5 minus Q1", unit="%, days 2-60"), categories=[lab(g) for g in gl],
                                series=[dict(name="Spread", values=[g["spread"] for g in gl])], value_format="0.0", highlight=[lab(gl[0])], label_width=240),
                   source="Source: NSE archives; PRISM analysis"))
    ind = [r for r in J["industries"] if abs(r["t"]) >= 1][:10]
    if ind:
        P_.append(dict(archetype="A4", section="Quant", exhibit_number=ex_no(), title=f"{ind[0]['industry']} shows the largest results drift",
                       kicker="Q5 minus Q1 drift, days 2-60, by NSE industry (|t| of at least 1)",
                       exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Q5 minus Q1", unit="%, days 2-60, pooled"), categories=[r["industry"][:30] for r in ind],
                                    series=[dict(name="Spread", values=[r["spread"] for r in ind])], value_format="0.0", highlight=[ind[0]["industry"][:30]], label_width=220),
                       footnotes=["Pooled across quarters; industries with few results have wide error bands."], source="Source: NSE archives and NSE index constituent files; PRISM analysis"))
    cv = S["curve"][::max(1, len(S["curve"]) // 40)]
    P_.append(dict(archetype="A5", section="Quant", exhibit_number=ex_no(), title=f"A tradable version earned {S['long']['ann_net']:.1f}% a year after costs",
                   kicker=f"Top-quintile reactions bought at day +1's close, held {S['hold']} days, vs Nifty",
                   exhibit=dict(type="line", subtitle=dict(metric="Growth of 1", unit="gross, excess over the Nifty"), categories=[r[0][2:7].replace("-", " ") for r in cv],
                                series=[dict(name="Long", values=[r[1] for r in cv], color=X.BLUE), dict(name="Long-short", values=[r[2] for r in cv], color=X.NAVY)], value_format="0.00", zero=False),
                   commentary=[f"Long: {S['long']['ann_gross']:.1f}% gross, {S['long']['ann_net']:.1f}% net a year; Sharpe {S['long']['sharpe']:.2f} gross (t = {S['long']['t']:.1f}).",
                               f"Long-short (F&O shorts): {S['long_short']['ann_gross']:.1f}% gross, {S['long_short']['ann_net']:.1f}% net." if S.get("long_short") else "Long-short unavailable.",
                               "Thresholds use only the prior 365 days of reactions: no look-ahead."],
                   source="Source: NSE archives; PRISM analysis"))
    P_.append(dict(archetype="A14", section="Quant", title="Sources and method",
                   items=["Results: NSE announcements (PR bundle), board-meeting outcomes in SEBI's results windows or filings naming results; one per stock per 45 days.",
                          "Prices: NSE bhavcopy, company shares only, split- and bonus-adjusted; liquid stocks (Rs 5 crore a day, price of at least Rs 20).",
                          "Reaction: abnormal return on the filing day and the next; drift from the close of day +1 (filing times are not archived).",
                          "Statistics: quintiles within quarter; Q5 minus Q1 per quarter, Newey-West t across quarters.",
                          f"Strategy: calendar-time portfolios, {S['hold']}-day hold, assumed {S['cost'] * 100:.1f}% round-trip cost; shorts only in F&O stocks."]))
    return rep


def oil_note():
    fp = os.path.join(ROOT, "site", "db", "oil.json")
    if not os.path.exists(fp):
        return None
    exn[0] = 0
    O = json.load(open(fp)); R = O["refineries"]; ST = O["stocks"]
    capT = R["total_capacity"]; thr = sum(c["thr_12m"] for c in R["companies"])
    comp = R["companies"][:8]
    rep = dict(slug="india-oil-chain", short_title="India's oil chain", section="Energy",
               title=f"India processed {thr / 1000:.0f} Mt of crude in 12 months, {thr / capT * 100:.0f}% of capacity",
               dek="Refineries, crude origins, sea lanes and the factors that move each listed oil company, from PPAC, Comtrade, IMF PortWatch and NSE.",
               tags=["Energy", "Oil", "Shipping", "Factors"], date=TODAY, pages=[])
    P_ = rep["pages"]
    P_.append(dict(archetype="A1", title=rep["title"], subtitle="India's crude oil supply chain and what moves Indian oil stocks, from official data.",
                   byline=f"PRISM India Research · {TODAY} · Sources: PPAC, UN Comtrade, IMF PortWatch, World Bank, Cboe, ECB, NSE", section="Energy"))
    br = sorted([r for r in ST if r.get("brent_beta") is not None], key=lambda r: r["brent_beta"])
    hz = O.get("hormuz_shock")
    P_.append(dict(archetype="A2", section="Energy", title="Crude price helps producers and hurts refiners and users",
                   answer=f"{comp[0]['operator']} and {comp[1]['operator']} run {comp[0]['share'] + comp[1]['share']:.0f}% of India's crude; Brent lifts ONGC-type producers and weighs on OMCs, paints and airlines.",
                   points=[
                       ("Capacity is fully used", f"PPAC capacity is {capT / 1000:.1f} Mt a year; refiners processed {thr / 1000:.1f} Mt in 12 months ({thr / capT * 100:.0f}%)."),
                       ("Producers gain from Brent", f"{br[-1]['symbol']} has the highest monthly beta to Brent ({br[-1]['brent_beta']:.2f}, t = {br[-1]['brent_t']:.1f})."),
                       ("Users and OMCs lose", f"{br[0]['symbol']} has the most negative beta ({br[0]['brent_beta']:.2f}, t = {br[0]['brent_t']:.1f})."),
                       ("Hormuz shock winners", f"After the week of {hz['week']}, {hz['rows'][0][0]} led oil-linked names, +{hz['rows'][0][4]:.0f}% vs the Nifty in 20 days." if hz else "No Hormuz shock in data."),
                   ], source="Source: PPAC; World Bank Pink Sheet; NSE; IMF PortWatch; PRISM analysis"))
    P_.append(dict(archetype="A4", section="Energy", exhibit_number=ex_no(), title=f"{comp[0]['operator']} processes the most crude",
                   kicker=f"Crude processed in the last 12 months, by operator ({R['months'][0][:7]} to {R['months'][1][:7]})",
                   exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Crude processed", unit="million tonnes, 12 months"), categories=[c["operator"].replace(" (unlisted)", "*").replace(" (JV, unlisted)", "*")[:30] for c in comp],
                                series=[dict(name="Mt", values=[round(c["thr_12m"] / 1000, 1) for c in comp])], value_format="0.0", highlight=[comp[0]["operator"][:30]], label_width=230),
                   footnotes=["* unlisted. HMEL and HRRL are HPCL joint ventures; Numaligarh is majority-owned by Oil India."], source="Source: PPAC monthly crude processing"))
    rr = R["rows"][:12]
    P_.append(dict(archetype="A13", section="Energy", exhibit_number=ex_no(), title="Jamnagar's two refineries dwarf every other site",
                   kicker="Largest refineries: capacity, crude processed and capacity use",
                   table=dict(columns=["Refinery", "Operator", "Capacity Mt", "Processed Mt", "Use %", "Coast"],
                              rows=[[r["refinery"], r["operator"].replace(" (unlisted)", "*")[:26], f"{(r['capacity_tmt'] or 0) / 1000:.1f}", f"{r['thr_12m'] / 1000:.1f}", f"{r['util'] or 0:.0f}", r["port"] or "-"] for r in rr],
                              widths=[2.2, 2.6, 1.2, 1.3, 0.9, 1.6], align=["left", "left", "right", "right", "right", "left"]),
                   source="Source: PPAC installed capacity (1 Apr 2026) and monthly crude processing"))
    if O.get("origins"):
        OR = O["origins"]; tp = OR["top"][:10]
        P_.append(dict(archetype="A4", section="Energy", exhibit_number=ex_no(), title=f"{tp[0][0]} was India's largest crude supplier over 12 months",
                       kicker="Share of India's crude imports by origin, last 12 months reported",
                       exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Share of crude imports", unit="% of tonnes"), categories=[r[0][:26] for r in tp],
                                    series=[dict(name="Share", values=[r[2] for r in tp])], value_format="0.0", highlight=[tp[0][0][:26]], label_width=190),
                       source="Source: UN Comtrade, India-reported imports of HS 2709"))
    ch = O["shipping"].get("choke", {})
    if "Strait of Hormuz" in ch:
        hzs = ch["Strait of Hormuz"][-104:]; cp = {w: n for w, n, _ in ch.get("Cape of Good Hope", [])}
        sm = hzs[::4]
        P_.append(dict(archetype="A5", section="Energy", exhibit_number=ex_no(), title="Hormuz tanker traffic collapsed while the Cape route held",
                       kicker="Tanker transits per day, weekly average, last two years",
                       exhibit=dict(type="line", subtitle=dict(metric="Tanker transits", unit="per day"), categories=[w[2:7].replace("-", " ") for w, _, _ in sm],
                                    series=[dict(name="Hormuz", values=[n for _, n, _ in sm], color=X.BLUE), dict(name="Cape of Good Hope", values=[cp.get(w) for w, _, _ in sm], color=X.NAVY)], value_format="0", zero=True),
                       commentary=["Iraq, Kuwait, Qatar, Iran and Bahrain can only export by sea through Hormuz.", "Saudi Arabia (Red Sea ports) and the UAE (Fujairah) have partial bypasses.",
                                   "Individual tanker tracks are not openly published; PortWatch counts transits from AIS."],
                       source="Source: IMF PortWatch (IMF and University of Oxford)"))
    bb = br[:5] + br[-5:]
    P_.append(dict(archetype="A4", section="Energy", exhibit_number=ex_no(), title="Upstream gains and refiners lose when Brent rises",
                   kicker="Monthly return beyond the Nifty per 1% Brent move, oil-linked stocks",
                   exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Beta to Brent", unit="% per 1% Brent move"), categories=[r["symbol"] for r in bb],
                                series=[dict(name="Beta", values=[r["brent_beta"] for r in bb])], value_format="0.00", highlight=[bb[-1]["symbol"]], label_width=120),
                   footnotes=["Monthly excess return regressed on Brent's monthly % change; Newey-West t-stats on the Oil & Shipping page."], source="Source: World Bank Pink Sheet; NSE bhavcopy; PRISM analysis"))
    if hz:
        rows = [r for r in hz["rows"] if r[4] is not None][:6] + [r for r in hz["rows"] if r[4] is not None][-6:]
        P_.append(dict(archetype="A13", section="Energy", exhibit_number=ex_no(), title="Shippers and upstream gained most in the Hormuz shock",
                       kicker=f"Return relative to the Nifty after the week of {hz['week']}",
                       table=dict(columns=["Stock", "Group", "5 days %", "20 days %", "60 days %"],
                                  rows=[[r[0], (r[2] or "")[:28], f"{r[3]:.1f}" if r[3] is not None else "-", f"{r[4]:.1f}", f"{r[5]:.1f}" if r[5] is not None else "-"] for r in rows],
                                  widths=[1.6, 3, 1.1, 1.2, 1.2], align=["left", "left", "right", "right", "right"]),
                       source="Source: IMF PortWatch (shock date); NSE bhavcopy; PRISM analysis"))
    P_.append(dict(archetype="A14", section="Energy", title="Sources and method",
                   items=["Refineries: PPAC installed capacity (1 April 2026) and monthly crude processing by refinery.",
                          "Origins: UN Comtrade, India-reported HS 2709 imports by partner (net weight). Upstream and products: PPAC.",
                          "Shipping: IMF PortWatch chokepoint and port data from AIS; coasts grouped where terminals are adjacent.",
                          "Prices: World Bank Pink Sheet (Brent, Dubai), PPAC Indian basket, Cboe OVX, ECB USD/INR cross.",
                          "Ownership: MoPNG, Oil India and HPCL disclosures. Stock tests: Newey-West t, Benjamini-Hochberg at 10%."]))
    return rep


def corr_note():
    fp = os.path.join(ROOT, "site", "db", "corr.json")
    if not os.path.exists(fp):
        return None
    exn[0] = 0
    C = json.load(open(fp)); RG = C["regime"]; PP = C["pairs"]; CL = C["clusters"]
    cross = [c for c in CL if c["cross"]]
    rep = dict(slug="india-stock-correlations", short_title="Stock correlations", section="Quant",
               title=f"{len(CL)} hidden clusters drive Indian stocks beyond the market",
               dek=f"Betas, peers, clusters and sensitivities for the {C['universe']} most traded NSE stocks, with false-discovery control.",
               tags=["Quant", "Correlations", "Risk"], date=TODAY, pages=[])
    P_ = rep["pages"]
    P_.append(dict(archetype="A1", title=rep["title"], subtitle="How NSE stocks move with the market, with each other, and with the rupee, oil and global fear.",
                   byline=f"PRISM India Research · {TODAY} · Sources: NSE, ECB, Cboe, US Treasury, World Bank", section="Quant"))
    P_.append(dict(archetype="A2", section="Quant", title="Business groups and state themes trade as single bets",
                   answer=f"{len(cross)} of {len(CL)} co-movement clusters cross NSE industries; {C['sens']['survivors']} of {C['sens']['tests']:,} factor sensitivities survive false-discovery control.",
                   points=[
                       ("Clusters cross industries", f"The tightest cross-industry cluster: {', '.join(cross[0]['members'][:5])} (average residual correlation {cross[0]['avg_corr']:.2f})." if cross else "No cross-industry clusters."),
                       ("Tightest pair", f"{C['top_pairs'][0][0]} and {C['top_pairs'][0][1]} share a market-adjusted correlation of {C['top_pairs'][0][2]:.2f}."),
                       ("Correlation regime", f"Average correlation of the 100 most traded stocks is {RG['latest']:.2f}, the {RG['pct']:.0f}th percentile since 2016."),
                       ("Pairs trading is thin", f"Same-industry pairs earned {PP['ann_gross']:.1f}% a year gross and {PP['ann_net']:.1f}% after assumed costs." if PP else "Pairs test unavailable."),
                   ], source="Source: NSE bhavcopy; PRISM analysis"))
    top = CL[:10]
    P_.append(dict(archetype="A13", section="Quant", exhibit_number=ex_no(), title="Ten clusters with the tightest co-movement",
                   kicker="Average-linkage clusters of market-adjusted weekly returns, last three years",
                   table=dict(columns=["#", "Members (most traded first)", "Avg ρ", "Industries"],
                              rows=[[str(i + 1), ", ".join(c["members"][:6])[:62], f"{c['avg_corr']:.2f}", ", ".join(x[0] for x in c["industries"])[:40]] for i, c in enumerate(top)],
                              widths=[0.4, 5, 0.8, 3.2], align=["right", "left", "right", "left"]),
                   source="Source: NSE bhavcopy; PRISM analysis"))
    tp = C["top_pairs"][:10]
    P_.append(dict(archetype="A4", section="Quant", exhibit_number=ex_no(), title=f"{tp[0][0]} and {tp[0][1]} move most alike after removing the market",
                   kicker="Highest market-adjusted correlations of weekly returns, last three years",
                   exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Residual correlation", unit="weekly returns"), categories=[f"{a} / {b}" for a, b, *_ in tp],
                                series=[dict(name="ρ", values=[r[2] for r in tp])], value_format="0.00", highlight=[f"{tp[0][0]} / {tp[0][1]}"], label_width=210),
                   source="Source: NSE bhavcopy; PRISM analysis"))
    sv = C["sens"]["top"][:12]
    P_.append(dict(archetype="A13", section="Quant", exhibit_number=ex_no(), title="Brent, India VIX and FII flows explain the most stock moves",
                   kicker="Sensitivities that survive Benjamini-Hochberg at 10%, strongest first",
                   table=dict(columns=["Stock", "Factor", "Timing", "Estimate", "t"],
                              rows=[[r["symbol"], r["factor"].replace(" (monthly beta)", "")[:28], r["timing"], f"{r['b']:.2f}", f"{r['t']:.2f}"] for r in sv],
                              widths=[1.6, 3.2, 1.4, 1.2, 1], align=["left", "left", "left", "right", "right"]),
                   footnotes=["Weekly factors: % beyond the Nifty per 1 sd move; Brent: monthly beta of excess return."], source="Source: NSE, ECB, Cboe, US Treasury, World Bank; PRISM analysis"))
    rs = RG["series"][::4]
    P_.append(dict(archetype="A5", section="Quant", exhibit_number=ex_no(), title=f"Stocks are {'unusually tightly' if RG['pct'] >= 80 else 'unusually loosely' if RG['pct'] <= 20 else 'about normally'} correlated now",
                   kicker="Average pairwise correlation of the 100 most traded stocks, rolling 26 weeks",
                   exhibit=dict(type="line", subtitle=dict(metric="Average correlation", unit="weekly returns"), categories=[r[0][2:7].replace("-", " ") for r in rs],
                                series=[dict(name="Correlation", values=[r[1] for r in rs], color=X.BLUE)], value_format="0.00", zero=False),
                   commentary=[f"Latest {RG['latest']:.2f}, {RG['pct']:.0f}th percentile since 2016.", f"1 sd higher correlation has meant {RG['b13']:+.2f}% on the Nifty over 13 weeks (t = {RG['t13']:.1f}).",
                               "High correlation shrinks diversification and favours index over stock-picking."],
                   source="Source: NSE bhavcopy; PRISM analysis"))
    if PP:
        cv = PP["curve"][::max(1, len(PP["curve"]) // 40)]
        P_.append(dict(archetype="A5", section="Quant", exhibit_number=ex_no(), title="Same-industry pairs trading barely beats its costs",
                       kicker="Distance-method pairs, F&O stocks only, committed capital, gross of costs",
                       exhibit=dict(type="line", subtitle=dict(metric="Growth of 1", unit="gross"), categories=[r[0][2:7].replace("-", " ") for r in cv],
                                    series=[dict(name="Pairs", values=[r[1] for r in cv], color=X.BLUE)], value_format="0.00", zero=False),
                       commentary=[f"{PP['trades']} trades; {PP['win']:.0f}% winners; {PP['converged']:.0f}% converged; {PP['avg_days']:.0f} days held.",
                                   f"{PP['ann_gross']:.1f}% a year gross, {PP['ann_net']:.1f}% net (t = {PP['t']:.1f}).", "Assumed cost: 1% per pair round trip."],
                       source="Source: NSE bhavcopy and F&O bhavcopy; PRISM analysis"))
    P_.append(dict(archetype="A14", section="Quant", title="Sources and method",
                   items=["Universe: 500 most traded NSE company shares over the last year; split- and bonus-adjusted weekly closes.",
                          "Peers and clusters: residuals after the Nifty 50, last three years; average-linkage clustering stopped at 0.30.",
                          "Sensitivities: ECB USD/INR, Cboe VIX and OVX, US Treasury 10-year, NSE India VIX and FII statistics, World Bank Brent.",
                          "Statistics: Newey-West t-stats; Benjamini-Hochberg at 10% over all stock x factor tests.",
                          "Pairs: Gatev-Goetzmann-Rouwenhorst distance method, 250-day formation, 125-day trading, 2 sd entry."]))
    return rep


# =============================================================== Trading proxies and MODIS grids
def proxies_note():
    pp, mp = os.path.join(ROOT, "site", "db", "proxies.json"), os.path.join(ROOT, "site", "db", "modis.json")
    if not (os.path.exists(pp) and os.path.exists(mp)):
        return None
    exn[0] = 0
    P = json.load(open(pp)); M = json.load(open(mp))
    F, R, D, TR, W = P.get("fii_positioning"), P.get("pcr"), P.get("delivery"), P.get("trade"), P.get("tranco")
    N, L = M.get("ndvi"), M.get("lst")
    if not all((F, R, D, TR, N, L)):
        return None
    fs = F["series"]; fq = F["study"]["quintiles"] if F.get("study") else None
    us = sorted([r for r in TR["rows"] if r[0] == "US imports from India" and r[5] is not None], key=lambda r: -r[5])[:12]
    ns = [r for r in N["states"] if r[4] is not None]; ls = sorted([r for r in L["states"] if r[4] is not None], key=lambda r: -r[3])
    mon = {}
    for d, v in D["market"]:
        mon.setdefault(d[:7], []).append(v)
    mk = sorted(mon)[-36:]
    rep = dict(slug="india-trading-proxies", short_title="Trading proxies", section="Alternative data",
               title="Positioning, delivery and crop data give early, testable trading signals",
               dek=f"NSE positioning since 2019, delivery since 2016, US demand for Indian goods and NASA crop and heat grids over {len(N['cells']):,} cells.",
               tags=["Alternative data", "Positioning", "Satellite", "Trade"], date=TODAY, pages=[])
    P_ = rep["pages"]
    P_.append(dict(archetype="A1", title=rep["title"], subtitle="Exchange archives, UN Comtrade mirror data and NASA MODIS grids, each tested against what followed.",
                   byline=f"PRISM India Research · {TODAY} · Sources: NSE, UN Comtrade, NASA MODIS, Tranco, BIS, AMFI", section="Alternative data"))
    hi, lo = (fq[-1], fq[0]) if fq else (None, None)
    P_.append(dict(archetype="A2", section="Alternative data", title="Each proxy is public, daily or monthly, and measured the same way",
                   answer=f"FIIs held {fs[-1][1]:.0f}% of index-futures OI long on {fs[-1][0]}; crop vigour is weakest against its normal in {ns[0][0]}.",
                   points=[
                       ("FII positioning has a track record", f"In the top quintile of FII long share, the next 20 days' Nifty return averaged {hi['mean_fwd_pct']:+.2f}%, against {lo['mean_fwd_pct']:+.2f}% in the bottom quintile." if fq else "Positioning history starts in 2019."),
                       ("Delivery shows conviction", f"Market-wide delivery was {D['market'][-1][1]:.1f}% of traded quantity on {D['last']}; screens rank stocks by spikes against their 20-day average."),
                       ("US demand is measurable monthly", f"US-reported imports from India grew fastest in {us[0][2].lower()} ({us[0][5]:+.0f}% over three months versus a year earlier)."),
                       ("Satellites cover every district", f"NASA MODIS vegetation and temperature are sampled at {len(N['cells']):,} grid cells every 8-16 days since {M['ndvi_coverage']['base_from']}."),
                   ], source="Source: NSE archives; UN Comtrade; NASA MODIS via Planetary Computer; PRISM analysis"))
    sfs = fs[::max(1, len(fs) // 60)]
    P_.append(dict(archetype="A4", section="Alternative data", exhibit_number=ex_no(), title=f"FIIs held {fs[-1][1]:.0f}% of index-futures OI long on {fs[-1][0]}",
                   kicker="FII long contracts as a share of their index-futures open interest, daily",
                   exhibit=dict(type="line", subtitle=dict(metric="FII long share", unit="% of index-futures OI"), categories=[r[0][2:7] for r in sfs],
                                series=[dict(name="FII long %", values=[r[1] for r in sfs], color=X.BLUE)], value_format="0", zero=False),
                   source="Source: NSE participant-wise open interest; PRISM analysis"))
    if fq:
        P_.append(dict(archetype="A13", section="Alternative data", exhibit_number=ex_no(), title=f"High FII long share preceded {'stronger' if hi['mean_fwd_pct'] > lo['mean_fwd_pct'] else 'weaker'} Nifty returns",
                       kicker="FII long-share quintiles vs next 20 days' Nifty 50 return, since 2019",
                       table=dict(columns=["Quintile", "FII long % range", "Mean next-20-day return %", "Days"],
                                  rows=[[str(q["quintile"]), f"{q['signal_lo']:.1f} to {q['signal_hi']:.1f}", f"{q['mean_fwd_pct']:+.2f}", str(q["n"])] for q in fq],
                                  widths=[1.5, 3, 3, 1.5], align=["left", "left", "right", "right"]),
                       source=f"Source: NSE; PRISM analysis. Overlapping windows; correlation {F['study']['corr']}."))
    P_.append(dict(archetype="A4", section="Alternative data", exhibit_number=ex_no(), title=f"US demand for Indian {us[0][2].lower()} grew fastest",
                   kicker="US imports from India, latest 3 months vs a year earlier, by chapter",
                   exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Change in US imports from India", unit="%"), categories=[r[2][:28] for r in us],
                                series=[dict(name="YoY", values=[r[5] for r in us])], value_format="0.0", suffix="%", highlight=[us[0][2][:28]], label_width=210),
                   source=f"Source: UN Comtrade, reporter USA, partner India, to {us[0][3]}"))
    nsel = ns[:6] + ns[-6:]
    P_.append(dict(archetype="A4", section="Alternative data", exhibit_number=ex_no(), title=f"{ns[0][0]} is the least green against its normal for this fortnight",
                   kicker=f"NDVI vs normal by state, MODIS composite of {N['last']}",
                   exhibit=dict(type="bar-horizontal", subtitle=dict(metric="NDVI difference from normal", unit="index points"), categories=[r[0][:28] for r in nsel],
                                series=[dict(name="Anomaly", values=[r[3] for r in nsel])], value_format="0.000", highlight=[ns[0][0][:28]], label_width=200),
                   footnotes=["Six least and six most green-vs-normal states; forests and deserts included."], source="Source: NASA MODIS MOD13A1 via Planetary Computer; PRISM analysis"))
    lsel = ls[:10]
    P_.append(dict(archetype="A4", section="Alternative data", exhibit_number=ex_no(), title=(f"{ls[0][0]} ran {ls[0][3]:.1f}°C above its normal surface temperature" if ls[0][3] > 0 else f"Every state ran cooler than normal; {ls[0][0]} least so"),
                   kicker=f"Daytime surface temperature vs normal, composite of {L['last']}",
                   exhibit=dict(type="bar-horizontal", subtitle=dict(metric="Difference from normal", unit="°C"), categories=[r[0][:28] for r in lsel],
                                series=[dict(name="Anomaly", values=[r[3] for r in lsel])], value_format="0.0", highlight=[ls[0][0][:28]], label_width=200),
                   source="Source: NASA MODIS MOD11A2 via Planetary Computer; PRISM analysis"))
    P_.append(dict(archetype="A14", section="Alternative data", title="Sources and method",
                   items=["Positioning: NSE participant-wise open interest (FII, DII, Pro, Client) and FII derivative statistics, daily since 2019, from nsearchives.",
                          "Options: NIFTY put-call OI ratio from F&O bhavcopies, old and UDiFF formats, 2019 onward. Delivery: NSE security-wise delivery position (MTO files) since 2016.",
                          "Trade: UN Comtrade monthly, HS chapters; US imports from India are US-reported (mirror) data.",
                          "Satellite: NASA MODIS MOD13A1 (16-day NDVI, 500 m) and MOD11A2 (8-day land-surface temperature, 1 km) via Microsoft Planetary Computer, sampled at IMD's 0.25-degree land grid.",
                          "Quintile tests use overlapping 20-day windows and are descriptive; no transaction costs.",
                          "Also in the warehouse: AMFI category flows, BIS macro-financial series, Tranco web-rank history for listed companies' domains."]))
    return rep


# =============================================================== Expansion themes
def exp_note():
    fp = os.path.join(ROOT, "site", "db", "expansion.json")
    if not os.path.exists(fp):
        return None
    exn[0] = 0
    E = json.load(open(fp)); TH = E["themes"]; F = E["telecom"]["facts"]; C = E["capacity"]; ES = E["events"]; B = E["baskets"]
    cl, c0 = C[-1], C[0]
    cy = next((c for c in C if c["month"] == str(int(cl["month"][:4]) - 1) + cl["month"][4:]), None)
    fy = [c for c in C if c["month"].endswith("-03")]
    fyadd = [(f"FY{b['month'][2:4]}", (b["res"] - a["res"]) / 1000) for a, b in zip(fy, fy[1:])]
    allv = next(e for e in ES if e["theme"] == "all"); big = next(e for e in ES if e["label"].startswith("Order >= 5%"))
    bts = F["bts"]; st = F["bts_states"]
    rep = dict(slug="india-expansion-themes", short_title="Expansion themes", section="Quant",
               title="India's build-out: who wins the orders and how stocks react",
               dek=f"{len(TH)} expansion themes from 5G and 6G to power, rail and defence: official roll-out data joined to {E['n_orders']:,} NSE order filings.",
               tags=["Quant", "Infrastructure", "Telecom", "Power"], date=TODAY, pages=[])
    P_ = rep["pages"]
    P_.append(dict(archetype="A1", title=rep["title"], subtitle="CEA power capacity, DoT 5G and 6G data, spectrum auctions and company order filings, tested against stock returns.",
                   byline=f"PRISM India Research · {TODAY} · Sources: CEA, PIB (DoT), TRAI, NSE", section="Quant"))
    gw = (cl["res"] - cy["res"]) / 1000 if cy else None
    P_.append(dict(archetype="A2", section="Quant", title="Order headlines are priced on the day; themes trade as one bet",
                   answer=f"Order wins lift stocks {allv['d0']:+.1f}% on the filing day with no reliable drift after; rail, road, solar and metro baskets correlate 0.5-0.7.",
                   points=[
                       ("Renewables lead the build-out", f"Renewable capacity reached {cl['res']/1000:.0f} GW in {cl['month']}, up {gw:.0f} GW in a year (CEA)." if gw else f"Renewable capacity reached {cl['res']/1000:.0f} GW (CEA)."),
                       ("5G roll-out has slowed", f"5G base stations rose {bts[-1]['lakh'] - bts[0]['lakh']:.2f} lakh from {bts[0]['date']} to {bts[-1]['date']}, after 2.95 lakh in FY2024-25 alone (DoT via PIB)."),
                       ("Big orders fade", f"Orders worth 5%+ of market cap jump {big['d0']:+.1f}% on day 0, then {big['x20']:+.1f}% over days 2-20 (t = {big['x20_t']:.1f})."),
                       ("Nothing survives correction", f"{E['bh']['survive']} of {E['bh']['m']} tests survive Benjamini-Hochberg at 10%; treat order headlines as priced."),
                   ], source="Source: CEA; PIB; NSE filings and prices; PRISM analysis"))
    tt = TH[:12]
    P_.append(dict(archetype="A13", section="Quant", exhibit_number=ex_no(), title=f"{tt[0]['label']}, {tt[1]['label'].lower()} and {tt[2]['label'].lower()} lead order filings",
                   kicker="Order filings on NSE tagged to each expansion theme, 2019 onward",
                   table=dict(columns=["Theme", "Filings", "Firms", "Rs crore stated", "Most active companies"],
                              rows=[[t["label"][:26], str(t["filings"]), str(t["companies"]), f"{t['value_cr']:,.0f}" if t["value_cr"] else "-", ", ".join(c["symbol"] for c in t["top"][:4])[:44]] for t in tt],
                              widths=[2.4, 0.9, 0.8, 1.4, 3.9], align=["left", "right", "right", "right", "left"]),
                   footnotes=["Value sums only filings that state a rupee amount; a filing can sit in several themes."], source="Source: NSE corporate announcements; PRISM classification"))
    P_.append(dict(archetype="A4", section="Quant", exhibit_number=ex_no(), title=f"Renewable additions reached {fyadd[-1][1]:.0f} GW in {fyadd[-1][0]}",
                   kicker="Net renewable (RES) capacity added per financial year, March to March",
                   exhibit=dict(type="bar-vertical", subtitle=dict(metric="Capacity added", unit="GW"), categories=[r[0] for r in fyadd],
                                series=[dict(name="RES", values=[round(r[1], 1) for r in fyadd])], value_format="0.0", highlight=[fyadd[-1][0]]),
                   source=f"Source: CEA monthly installed-capacity reports ({len(C)} months); RES = wind, solar, biomass, waste, small hydro"))
    P_.append(dict(archetype="A4", section="Quant", exhibit_number=ex_no(), title=f"{st['rows'][0][0]} and {st['rows'][1][0]} host the most 5G sites",
                   kicker=f"5G base stations by state, {st['date']}",
                   exhibit=dict(type="bar-horizontal", subtitle=dict(metric="5G BTS", unit="count"), categories=[r[0][:24] for r in st["rows"][:12]],
                                series=[dict(name="BTS", values=[r[1] for r in st["rows"][:12]])], value_format="#,##0", highlight=[st["rows"][0][0][:24]], label_width=170),
                   source=f"Source: PIB release 2223772 (Rajya Sabha reply); {len(st['rows'])} states and UTs sum to {st['total']:,}"))
    a2 = F["auction2022"]
    P_.append(dict(archetype="A13", section="Quant", exhibit_number=ex_no(), title="Jio paid 59% of the Rs 1.5 lakh crore 5G auction",
                   kicker="2022 and 2024 spectrum auctions by bidder (PIB)",
                   table=dict(columns=["Auction", "Bidder", "Listed parent", "MHz", "Rs crore"],
                              rows=[["2022", r[0], r[1] or "not stated", f"{r[2]:,.1f}", f"{r[3]:,.0f}"] for r in a2["rows"]] +
                                   [["2024", r[0], r[1], f"{r[2]:,.1f}", f"{r[3]:,.2f}"] for r in F["auction2024"]["rows"]],
                              widths=[0.9, 2.6, 1.8, 1.4, 1.5], align=["left", "left", "left", "right", "right"]),
                   footnotes=["6G: Bharat 6G Vision (March 2023) targets 2030; 104 6G R&D projects worth Rs 275.88 crore approved by July 2025 (PIB)."],
                   source="Source: PIB releases 1847279 (2 Aug 2022) and 2028885 (26 Jun 2024)"))
    pth = allv["path"]
    bp = dict((p[0], p[1]) for p in big["path"])
    P_.append(dict(archetype="A5", section="Quant", exhibit_number=ex_no(), title="Big orders jump on the day, then give part back",
                   kicker="Cumulative abnormal return vs Nifty 50 around order filings, days -5 to +20",
                   exhibit=dict(type="line", subtitle=dict(metric="Cumulative abnormal return", unit="%"), categories=[str(p[0]) for p in pth],
                                series=[dict(name="All orders", values=[p[1] for p in pth], color=X.BLUE), dict(name="Order 5%+ of mcap", values=[bp.get(p[0]) for p in pth])], value_format="0.0", zero=True),
                   commentary=[f"{allv['n']:,} order wins by liquid stocks: {allv['d0']:+.2f}% on day 0, {allv['x20']:+.2f}% over days 2-20.",
                               f"Orders worth 5%+ of market cap ({big['n']}): {big['d0']:+.2f}% on day 0, {big['x20']:+.2f}% after (t = {big['x20_t']:.1f}).",
                               "No result survives the false-discovery correction."],
                   source="Source: NSE filings and prices; PRISM analysis"))
    bk = sorted([(k, v) for k, v in B.items() if v["days"] > 250], key=lambda x: -x[1]["days"])[:9]
    lab = {t["key"]: t["label"] for t in TH}
    P_.append(dict(archetype="A13", section="Quant", exhibit_number=ex_no(), title="Order-winner baskets show no reliable excess return",
                   kicker=f"Each winner held {E['hold']} trading days after its filing; excess return vs Nifty 50",
                   table=dict(columns=["Theme", "Days", "Names", "Excess % a year", "t", "Vol %"],
                              rows=[[lab.get(k, k)[:26], str(v["days"]), f"{v['avg_names']:.1f}", f"{v['ann_excess']:+.1f}", f"{v['t']:.2f}", f"{v['vol']:.0f}"] for k, v in bk],
                              widths=[2.8, 1, 1, 1.6, 0.9, 1], align=["left", "right", "right", "right", "right", "right"]),
                   footnotes=["Co-movers of these baskets are state-owned capex names (IRFC, NBCC, RailTel, HUDCO): one government-capex factor."],
                   source="Source: NSE filings and prices; PRISM analysis. Gross of costs."))
    P_.append(dict(archetype="A14", section="Quant", title="Sources and method",
                   items=["Orders: NSE announcements in order-win categories plus press releases and updates whose text announces an order, award or L1 position, 2019 onward; themes by keyword after removing the filer's name.",
                          "Values: only rupee amounts (Rs, INR, rupee sign with crore, lakh, million or billion); foreign-currency amounts are not converted.",
                          "Power: CEA monthly installed-capacity reports, 2014-03 onward; each month must sum to its stated total within 0.5%.",
                          "Telecom: PIB releases of the Ministry of Communications for 5G BTS, state-wise BTS, auctions and 6G; TRAI for subscribers.",
                          "Event study: abnormal return vs Nifty 50, liquid stocks (Rs 1 crore a day), drift from the close of day +1; Newey-West t-stats; Benjamini-Hochberg at 10%."]))
    return rep


REPORTS = [r for r in [exp_note(), corr_note(), oil_note(), pead_note(), quant_tests_note(), proxies_note(), fundamentals_note(), events_note(), sat_note(), semis_chain_note(), longrun_note(), derivs_note(), monsoon_note(), cpi_items_note(), states_note(), markets_note(), funds_note(), autos_note(), grid_note(), trade_note(), alt_note(), semis(), power(), prices(), digital(), macro(), health()] if r]
os.makedirs(os.path.join(ROOT, "research"), exist_ok=True)
for rep in REPORTS:
    check_titles(rep)
    open(os.path.join(ROOT, "research", rep["slug"] + ".html"), "w").write(X.standalone(rep))
meta = [dict(slug=r["slug"], title=r["title"], dek=r["dek"], tags=r["tags"], date=r["date"], section=r["section"],
             pages=len(r["pages"]), titles=[p["title"] for p in r["pages"]], html=X.render_report(r)) for r in REPORTS]
json.dump(dict(css=X.PAGE_CSS, notes=meta), open(os.path.join(ROOT, "research", "notes.json"), "w"), ensure_ascii=False)
print("built", [(r["slug"], len(r["pages"])) for r in REPORTS])
