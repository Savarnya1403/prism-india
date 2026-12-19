#!/usr/bin/env python3
"""Hand-curated, source-linked registry of India's semiconductor build-out.

Every fact carries a source URL and a credibility tier:
  A  Government primary (PIB, PMO, MeitY, state government) or official statistical agency
  B  Company primary (press release, company newsroom, exchange filing)
  C  Reputable media reporting a company or government statement; used only where no A/B source was found
Nothing here is estimated by PRISM except the funding split, which applies published policy rates to approved
project cost and is labelled "implied by policy", not "disbursed".
Output: data/semis_registry.json
"""
import json, os

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")

S = {  # sources
    "pib_micron": ("https://www.pib.gov.in/PressReleasePage.aspx?PRID=1983128", "A", "PIB, 6 Dec 2023: Micron project on fast track"),
    "pib_feb24": ("https://pib.gov.in/PressReleasePage.aspx?PRID=2010132", "A", "PIB, 29 Feb 2024: Cabinet approves three units"),
    "pib_found": ("https://pib.gov.in/PressReleasePage.aspx?PRID=2014078", "A", "PIB, 13 Mar 2024: PM lays foundation stones"),
    "pib_kaynes": ("https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2050859", "A", "PIB, 2 Sep 2024: Cabinet approves Kaynes unit"),
    "pib_hcl": ("https://pib.gov.in/PressReleasePage.aspx?PRID=2128604", "A", "PIB, 14 May 2025: Cabinet approves HCL-Foxconn unit"),
    "pib_aug25": ("https://pib.gov.in/PressReleasePage.aspx?PRID=2155456", "A", "PIB, 12 Aug 2025: Cabinet approves four units"),
    "pib_cgpilot": ("https://pib.gov.in/PressReleasePage.aspx?PRID=2161666", "A", "PIB, 28 Aug 2025: CG Semi OSAT pilot line inaugurated"),
    "pmo_micron": ("https://www.pmindia.gov.in/en/news_updates/pm-inaugurates-micron-technologys-semiconductor-assembly-test-and-packaging-atmp-facility-in-sanandgujarat/", "A", "PMO, 28 Feb 2026: PM inaugurates Micron ATMP"),
    "pib_kaynesop": ("https://www.pib.gov.in/PressReleasePage.aspx?PRID=2247278", "A", "PIB, 31 Mar 2026: PM inaugurates Kaynes plant"),
    "pib_may26": ("https://www.pib.gov.in/PressReleasePage.aspx?PRID=2258119", "A", "PIB, 5 May 2026: Cabinet approves two units"),
    "pmo_cg": ("https://www.pmindia.gov.in/en/news_updates/pm-inaugurates-the-cg-semi-outsourced-semiconductor-assembly-and-test-osat-facility-in-sanand-gujarat/", "A", "PMO, 4 Jul 2026: PM inaugurates CG Semi OSAT"),
    "pmo_ism2": ("https://www.pmindia.gov.in/?p=16882929", "A", "PMO, 15 Jul 2026: Cabinet approves Semicon 2.0 (Rs 1,27,500 crore)"),
    "pib_sep26": ("https://pib.gov.in/PressReleasePage.aspx?PRID=2311726", "A", "PIB, 17 Sep 2026: SEMICON India 2026"),
    "gj_policy": ("https://gsem.gujarat.gov.in/Home/GujaratSemiconductorPolicy", "A", "Gujarat Semiconductor Policy 2022-27 (Govt of Gujarat)"),
    "tata_partners": ("https://www.tata.com/newsroom/business/tata-electronics-business-partners", "B", "Tata group newsroom, Apr 2026: Tata Electronics partnerships"),
    "tata_intel": ("https://tata.com/newsroom/business/tata-intel-alliance-silicon-compute-ecosystem", "B", "Tata group newsroom, Dec 2025: Tata-Intel alliance"),
    "renesas_cg": ("https://www.renesas.com/en/about/newsroom/cg-power-and-industrial-solutions-limited-renesas-and-stars-microelectronics-jointly-build", "B", "Renesas press release, 29 Feb 2024: CG Semi JV"),
    "micron_open": ("https://www.techpowerup.com/346914/micron-celebrates-opening-of-indias-first-semiconductor-assembly-and-test-facility", "B", "Micron press release (republished), 28 Feb 2026"),
    "c_tataprojects": ("https://www.autocarpro.in/news/tata-projects-to-construct-microns-advanced-semiconductor-facility-in-gujarat-116917", "C", "Autocar Pro, Sep 2023: Tata Projects to construct Micron facility"),
    "c_aos": ("https://www.outlookbusiness.com/deeptech/kaynes-semicon-ships-indias-first-commercially-packaged-multi-chip-module-to-us-firm-aos", "C", "Outlook Business, Oct 2025: Kaynes ships modules to AOS"),
    "c_linde_dholera": ("https://communicationstoday.co.in/linde-india-secures-8-acre-sanand-land-parcel-for-semiconductor-gas-facility", "C", "Communications Today, Sep 2026: Linde India Sanand land; Dholera ASU"),
    "c_inox": ("https://deshgujarat.com/2025/10/06/inox-air-products-to-set-up-electronic-specialty-gas-hub-in-dholera-announces-₹500-cr-outlay/", "C", "DeshGujarat, 6 Oct 2025: INOXAP Dholera gas hub"),
    "c_sez": ("https://www.tribuneindia.com/news/business/centre-nod-to-indias-1st-chip-fabrication-plant-at-dholera-sez/", "C", "Tribune, Apr 2026: Dholera SEZ notified (66.166 ha)"),
}

# ownership model: who owns the operating company; funding model: who co-funds capex under published policy
UNITS = [
    dict(id="micron", name="Micron Technology", short="Micron", segment="ATMP", product="DRAM and NAND assembly & test", state="Gujarat", place="Sanand",
         cost=22516, capacity="–", jobs_direct=5000, jobs_indirect=15000, jobs_src="pib_micron",
         owner="Private, foreign (100% Micron, US)", model="Private + Centre 50% + State", partners=[], status="Operational",
         lat=22.99, lon=72.38, precision="town (Sanand); plant is in Sanand GIDC-II, plot not published by Government",
         milestones=[("2023-06", "Cabinet approval", "pib_micron"), ("2023-09", "Groundbreaking", "pib_micron"), ("2026-02-28", "Inaugurated; commercial production", "pmo_micron")]),
    dict(id="tata_fab", name="Tata Electronics – PSMC", short="Tata fab", segment="Fab (300 mm)", product="28 nm+ logic, power management, display driver, MCU", state="Gujarat", place="Dholera",
         cost=91000, capacity="50,000 wafer starts / month", jobs_direct=None, jobs_indirect=None, jobs_src="pib_feb24",
         jobs_note="20,000 direct + ~60,000 indirect jobs for the three Feb-2024 units combined (PIB); not split by unit",
         owner="Private, domestic (Tata Electronics)", model="Private + Centre 50% + State", partners=["PSMC (Taiwan): Build-License-Transfer technology partner"], status="Under construction",
         lat=22.25, lon=72.19, precision="Dholera SIR; SEZ of 66.166 ha notified Apr 2026 (media), plot coordinates not published",
         milestones=[("2024-02-29", "Cabinet approval", "pib_feb24"), ("2024-03-13", "Foundation stone", "pib_found"), ("2024-09", "PSMC Build-License-Transfer agreement", "tata_partners"),
                     ("2026-04-09", "SEZ notified (66.166 ha)", "c_sez"), ("2026-05", "ASML lithography MoU", "tata_partners"), ("2026-09-17", "Construction 'on track' (Tata Electronics CEO)", "pib_sep26")]),
    dict(id="tsat", name="Tata Semiconductor Assembly & Test (TSAT)", short="Tata OSAT", segment="ATMP", product="Wire bond, flip chip, ISIP packaging", state="Assam", place="Jagiroad, Morigaon",
         cost=27000, capacity="48 million chips / day", jobs_direct=None, jobs_indirect=None, jobs_src="pib_feb24",
         owner="Private, domestic (Tata Electronics)", model="Private + Centre 50% + State", partners=[], status="Under construction",
         lat=26.12, lon=92.21, precision="town (Jagiroad)",
         milestones=[("2024-02-29", "Cabinet approval", "pib_feb24"), ("2024-03-13", "Foundation stone", "pib_found"), ("2026-09-17", "Construction 'on track' (Tata Electronics CEO)", "pib_sep26")]),
    dict(id="cg", name="CG Power – Renesas – Stars (CG Semi)", short="CG Semi", segment="ATMP", product="Legacy and advanced packages for consumer, industrial, auto, power", state="Gujarat", place="Sanand",
         cost=7600, capacity="15 million chips / day", jobs_direct=None, jobs_indirect=None, jobs_src="pib_feb24",
         owner="Private JV: CG Power 92.3%, Renesas (Japan) ~6.8%, Stars Microelectronics (Thailand) ~0.9%", model="Private + Centre 50% + State",
         partners=["Renesas (Japan): technology", "Stars Microelectronics (Thailand): legacy packages, training"], status="Operational", listed=["CGPOWER"],
         lat=22.99, lon=72.38, precision="town (Sanand)",
         milestones=[("2024-02-29", "Cabinet approval", "pib_feb24"), ("2024-03-13", "Foundation stone", "pib_found"), ("2025-08-28", "Pilot line inaugurated", "pib_cgpilot"), ("2026-07-04", "Commercial production inaugurated", "pmo_cg")]),
    dict(id="kaynes", name="Kaynes Semicon", short="Kaynes", segment="OSAT", product="Intelligent power modules, wire-bond packages", state="Gujarat", place="Sanand",
         cost=3300, capacity="60 lakh chips / day", jobs_direct=None, jobs_indirect=None, jobs_src="pib_kaynes",
         owner="Private, domestic (subsidiary of Kaynes Technology)", model="Private + Centre 50% + State", partners=[], status="Operational", listed=["KAYNES"],
         lat=22.99, lon=72.38, precision="town (Sanand); PIB says Sanand GIDC",
         milestones=[("2024-09-02", "Cabinet approval", "pib_kaynes"), ("2025-10", "First pilot shipment to Alpha & Omega Semiconductor (US)", "c_aos"), ("2026-03-31", "Inaugurated; commercial production", "pib_kaynesop")]),
    dict(id="hcl", name="HCL – Foxconn", short="HCL-Foxconn", segment="Display-driver chips", product="Display driver chips", state="Uttar Pradesh", place="Jewar (YEIDA)",
         cost=3700, capacity="20,000 wafers / month; 36 million units / month", jobs_direct=None, jobs_indirect=None, jobs_src="pib_hcl",
         owner="Private JV (HCL group, India + Foxconn, Taiwan)", model="Private + Centre 50% + State", partners=["Foxconn (Taiwan): JV partner"], status="Approved",
         lat=28.13, lon=77.55, precision="near Jewar airport, YEIDA (PIB)",
         milestones=[("2025-05-14", "Cabinet approval", "pib_hcl")]),
    dict(id="sicsem", name="SiCSem", short="SiCSem", segment="Compound fab (SiC)", product="Silicon carbide devices", state="Odisha", place="Info Valley, Bhubaneswar",
         cost=None, capacity="60,000 wafers / year; 96 million packaged units / year", jobs_direct=None, jobs_indirect=None, jobs_src="pib_aug25",
         jobs_note="2,034 jobs for the four Aug-2025 units combined (PIB)",
         owner="Private, domestic", model="Private + Centre 50% + State", partners=["Clas-SiC Wafer Fab (UK): technology collaboration"], status="Approved",
         lat=20.30, lon=85.82, precision="city (Bhubaneswar)", milestones=[("2025-08-12", "Cabinet approval", "pib_aug25")]),
    dict(id="3dgs", name="3D Glass Solutions", short="3DGS", segment="Advanced packaging", product="Glass interposers, glass substrates, 3DHI modules", state="Odisha", place="Info Valley, Bhubaneswar",
         cost=None, capacity="69,600 glass panels; 50 million units; 13,200 3DHI modules / year", jobs_direct=None, jobs_indirect=None, jobs_src="pib_aug25",
         owner="Private, foreign (3D Glass Solutions Inc., US)", model="Private + Centre 50% + State", partners=[], status="Approved",
         lat=20.30, lon=85.82, precision="city (Bhubaneswar)", milestones=[("2025-08-12", "Cabinet approval", "pib_aug25")]),
    dict(id="asip", name="ASIP Technologies", short="ASIP", segment="OSAT", product="System-in-package for phones, set-top boxes, auto", state="Andhra Pradesh", place="Andhra Pradesh (site not specified by PIB)",
         cost=None, capacity="96 million units / year", jobs_direct=None, jobs_indirect=None, jobs_src="pib_aug25",
         owner="Private, domestic", model="Private + Centre 50% + State", partners=["APACT (South Korea): technology tie-up"], status="Approved",
         lat=None, lon=None, precision="state only", milestones=[("2025-08-12", "Cabinet approval", "pib_aug25")]),
    dict(id="cdil", name="Continental Device India (CDIL)", short="CDIL", segment="Discretes (brownfield)", product="MOSFETs, IGBTs, Schottky diodes, transistors (Si and SiC)", state="Punjab", place="Mohali",
         cost=None, capacity="158.38 million units / year", jobs_direct=None, jobs_indirect=None, jobs_src="pib_aug25",
         owner="Private, domestic", model="Private + Centre 50% + State", partners=[], status="Operational",
         lat=30.70, lon=76.72, precision="city (Mohali)", milestones=[("2025-08-12", "Cabinet approval", "pib_aug25"), ("2026-09-17", "Commercial line inaugurated", "pib_sep26")]),
    dict(id="crystal", name="Crystal Matrix", short="Crystal Matrix", segment="Compound fab (GaN) + ATMP", product="Mini/Micro-LED display modules; GaN epitaxy on 6-inch wafers", state="Gujarat", place="Dholera",
         cost=None, capacity="72,000 m² panels; 24,000 RGB epi-wafer sets / year", jobs_direct=None, jobs_indirect=None, jobs_src="pib_may26",
         jobs_note="2,230 jobs for the two May-2026 units combined (PIB)",
         owner="Private, domestic", model="Private + Centre 50% + State", partners=[], status="Approved",
         lat=22.25, lon=72.19, precision="Dholera SIR", milestones=[("2026-05-05", "Cabinet approval", "pib_may26")]),
    dict(id="suchi", name="Suchi Semicon", short="Suchi", segment="OSAT", product="Discrete semiconductors; QFN packages", state="Gujarat", place="Surat",
         cost=None, capacity="1,033.2 million chips / year", jobs_direct=None, jobs_indirect=None, jobs_src="pib_may26",
         owner="Private, domestic", model="Private + Centre 50% + State", partners=["eInfochips: first commercial QFN chip"], status="Operational",
         lat=21.17, lon=72.83, precision="city (Surat)", milestones=[("2026-05-05", "Cabinet approval", "pib_may26"), ("2026-09-17", "Commercial line inaugurated", "pib_sep26")]),
]
TRANCHES = [  # combined costs published only per tranche
    dict(label="Aug 2025 tranche (SiCSem, 3DGS, ASIP, CDIL)", units=["sicsem", "3dgs", "asip", "cdil"], cost=4600, jobs=2034, src="pib_aug25"),
    dict(label="May 2026 tranche (Crystal Matrix, Suchi)", units=["crystal", "suchi"], cost=3936, jobs=2230, src="pib_may26"),
    dict(label="Feb 2024 tranche (Tata fab, TSAT, CG Semi)", units=["tata_fab", "tsat", "cg"], cost=125600, jobs=20000, jobs_indirect=60000, src="pib_feb24"),
]
PROGRAMME = [
    ("2021-12-21", "Semicon India programme notified, Rs 76,000 crore", "pib_feb24"),
    ("2026-07-15", "Semicon 2.0 approved, Rs 1,27,500 crore", "pmo_ism2"),
    ("2026-09-17", "Semicon 1.0 funds committed in four of six years (MeitY Secretary)", "pib_sep26"),
]
POLICY = dict(
    centre="Centre: 50% of project cost, pari-passu (fabs and ATMP/OSAT under the Semicon India programme)", centre_src="pib_micron",
    gujarat="Gujarat: additional capital assistance of 40% of the central assistance (= 20% of project cost), 75% land subsidy for the first 200 acres, electricity duty exemption, Rs 2/unit power tariff subsidy",
    gujarat_src="gj_policy",
    note="Funding split shown is implied by published policy rates applied to approved project cost; it is not a disbursement figure. "
         "No unit is a PPP in the infrastructure-concession sense: all are privately owned and operated, co-funded by Centre and State capital grants. "
         "The only government-owned fab is SCL Mohali (MeitY), which fabricated 20 student-designed chips (PIB, 28 Aug 2025).",
)

# Supply relationships. kind: technology | equity | equipment | materials | gases | design | customer | construction | ecosystem
# status: agreement (definitive/operational) | mou (non-binding) | investment (announced) | statement
EDGES = [
    ("PSMC", "Taiwan", "tata_fab", "technology", "agreement", "Build-License-Transfer: fab design & construction support, technology licences, training", "tata_partners"),
    ("ASML", "Netherlands", "tata_fab", "equipment", "mou", "Lithography tools and solutions for the Dholera fab", "tata_partners"),
    ("ASML", "Netherlands", "tata_fab", "equipment", "statement", "ASML EVP reiterated partnership for lithography at Dholera", "pib_sep26"),
    ("Tokyo Electron", "Japan", "tata_fab", "equipment", "mou", "Equipment infrastructure, training, R&D (fab and OSAT)", "tata_partners"),
    ("Tokyo Electron", "Japan", "tsat", "equipment", "mou", "Equipment infrastructure, training, R&D (fab and OSAT)", "tata_partners"),
    ("ASMPT", "Singapore", "tsat", "equipment", "mou", "Assembly equipment, automation, training", "tata_partners"),
    ("BESI", "Netherlands", "tsat", "equipment", "mou", "Advanced packaging (MoU announced at SEMICON India 2026)", "pib_sep26"),
    ("Synopsys", "US", "tata_fab", "design", "mou", "Process bring-up, PDKs, foundry design platform", "tata_partners"),
    ("Merck", "Germany", "tata_fab", "materials", "mou", "Materials, specialty chemical and gas distribution, sub-fab systems", "tata_partners"),
    ("Fujifilm", "Japan", "tata_fab", "materials", "mou", "Photoresists and advanced chemicals (MoU announced)", "pib_sep26"),
    ("JSR", "Japan", "tata_fab", "materials", "mou", "Photoresists and advanced chemicals (MoU announced)", "pib_sep26"),
    ("Linde", "Germany/US", "tata_fab", "gases", "investment", "Air separation unit at Dholera to serve the fab, expected H2 2027 (media)", "c_linde_dholera"),
    ("INOX Air Products", "India", "tata_fab", "gases", "investment", "Electronic specialty gas hub at Dholera, under Rs 500 crore; no chip customer named", "c_inox"),
    ("Linde India", "India", "micron", "gases", "investment", "8-acre Sanand parcel for packaging-gas facility; no supply contract published", "c_linde_dholera"),
    ("Nexperia", "Netherlands", "tsat", "customer", "mou", "MoU announced at SEMICON India 2026", "pib_sep26"),
    ("Intel", "US", "tata_fab", "customer", "mou", "Explore manufacturing and packaging of Intel products for local markets", "tata_intel"),
    ("Intel", "US", "tsat", "customer", "mou", "Explore manufacturing and packaging of Intel products for local markets", "tata_intel"),
    ("Analog Devices", "US", "tata_fab", "customer", "mou", "Explore manufacturing in India (with Tata Motors, Tejas Networks)", "tata_partners"),
    ("Himax", "Taiwan", "tata_fab", "customer", "mou", "Display and AI-sensing chips with PSMC and Tata", "tata_partners"),
    ("Bosch", "Germany", "tsat", "customer", "mou", "Chip packaging and manufacturing at Assam OSAT and Gujarat fab", "tata_partners"),
    ("ROHM", "Japan", "tsat", "customer", "mou", "Power semiconductors with Tata assembly & test", "tata_partners"),
    ("Qualcomm", "US", "tsat", "customer", "agreement", "Manufacture automotive modules on Tata's ISP platform", "tata_partners"),
    ("Bharat Electronics", "India", "tata_fab", "customer", "mou", "Explore indigenous chips for defence", "tata_partners"),
    ("Renesas", "Japan", "cg", "equity", "agreement", "~6.8% equity; advanced semiconductor technology", "renesas_cg"),
    ("Stars Microelectronics", "Thailand", "cg", "equity", "agreement", "~0.9% equity; legacy package technology, training", "renesas_cg"),
    ("CG Power", "India", "cg", "equity", "agreement", "92.3% equity", "renesas_cg"),
    ("Foxconn", "Taiwan", "hcl", "equity", "agreement", "Joint venture partner", "pib_hcl"),
    ("Clas-SiC Wafer Fab", "UK", "sicsem", "technology", "agreement", "SiC technology collaboration", "pib_aug25"),
    ("APACT", "South Korea", "asip", "technology", "agreement", "Packaging technology tie-up", "pib_aug25"),
    ("eInfochips", "India", "suchi", "design", "statement", "India's first commercial QFN chip with Suchi", "pib_sep26"),
    ("Tata Projects", "India", "micron", "construction", "agreement", "Construction of the Sanand ATMP facility (media)", "c_tataprojects"),
    ("Dell Technologies", "US", "micron", "customer", "statement", "First made-in-India memory modules shipped to Dell", "micron_open"),
    ("Alpha & Omega Semiconductor", "US", "kaynes", "customer", "agreement", "Intelligent power modules; first shipment Oct 2025 (media); PIB names a California-based customer", "c_aos"),
    ("Applied Materials", "US", "ecosystem", "equipment", "investment", "'India Vision 2035': US$5 bn over ten years, 10x India supply-chain capacity", "pib_sep26"),
    ("Lam Research", "US", "ecosystem", "equipment", "investment", "~Rs 10,000 crore silicon-component and ingot-processing plant", "pib_sep26"),
    ("Tokyo Electron", "Japan", "ecosystem", "equipment", "investment", "Semiconductor training centre in Gujarat (2027) with Govt of Japan", "pib_sep26"),
    ("Merck, Linde, Air Liquide, Inox", "–", "ecosystem", "gases", "statement", "Gas and chemical suppliers 'gearing up' (Government statement)", "pib_hcl"),
]

# Listed equities with a documented role (A/B source above). NSE symbols only where the listed entity itself is the party.
LISTED = [
    dict(symbol="CGPOWER", company="CG Power & Industrial Solutions", role="92.3% owner of CG Semi (operational OSAT, Sanand)", src="renesas_cg"),
    dict(symbol="KAYNES", company="Kaynes Technology India", role="Parent of Kaynes Semicon (operational OSAT, Sanand)", src="pib_kaynesop"),
    dict(symbol="LINDEINDIA", company="Linde India", role="Sanand packaging-gas facility land (media); parent Linde building Dholera ASU", src="c_linde_dholera"),
    dict(symbol="TEJASNET", company="Tejas Networks", role="Party to Tata-Analog Devices manufacturing MoU", src="tata_partners"),
    dict(symbol="BEL", company="Bharat Electronics", role="MoU with Tata Electronics for defence chips", src="tata_partners"),
]

# China export-control regime on chip-relevant minerals (MOFCOM). Core licensing measures are well documented;
# suspension details come from secondary trackers and are flagged tier C.
CONTROLS = [
    dict(item="Gallium, germanium (metals and compounds incl. GaN, GeO2)", measure="Export licence required", since="2023-08-01", ref="MOFCOM/GAC Announcement No. 23 of 2023", tier="A",
         url="http://english.mofcom.gov.cn/"),
    dict(item="Antimony", measure="Export licence required", since="2024-09-15", ref="MOFCOM/GAC Announcement No. 33 of 2024", tier="A", url="http://english.mofcom.gov.cn/"),
    dict(item="Gallium, germanium, antimony, superhard materials to the US", measure="Ban in principle", since="2024-12-03", ref="MOFCOM Announcement No. 46 of 2024", tier="A", url="http://english.mofcom.gov.cn/",
         note="US clause reported suspended to 27 Jan 2027 (secondary trackers, tier C)"),
    dict(item="Tungsten, tellurium, bismuth, molybdenum, indium", measure="Export licence required", since="2025-02-04", ref="MOFCOM/GAC Announcement No. 10 of 2025", tier="A", url="http://english.mofcom.gov.cn/"),
    dict(item="Seven medium/heavy rare earths (Sm, Gd, Tb, Dy, Lu, Sc, Y)", measure="Export licence required", since="2025-04-04", ref="MOFCOM/GAC Announcement No. 18 of 2025", tier="A", url="http://english.mofcom.gov.cn/"),
    dict(item="Expanded rare-earth package (Oct 2025, Nos. 55-62)", measure="Suspended", since="2025-11", ref="Reported suspension to ~10 Jan 2027", tier="C",
         url="https://casrai.org/news/china-mofcom-extends-gallium-germanium-antimony-us-export-suspension-jan-2027"),
]

GAPS = [
    ("Plot-level coordinates", "No Government source publishes plot boundaries; satellite imagery cannot attribute buildings to a company. Pins are town/estate level, precision stated per unit."),
    ("Tender and contract values", "Supplier contract values (EPC, tools, gases) are not disclosed by companies or ISM. Only approved project cost is official."),
    ("Incentive disbursed per unit", "ISM releases incentives on milestones; per-unit disbursement is not published. Funding shown is implied by policy, not disbursed."),
    ("Real-estate prices near sites", "No credible public price series exists at Dholera/Sanand/Jagiroad micro-market level (RBI HPI and NHB RESIDEX are city-level, and RBI's site blocks scripts). Not shown rather than use listing-portal data."),
    ("Component-level market shares by company", "Vendor shares (e.g. by tool type) come from paid analyst databases (Gartner, TechInsights, Yole). We show SIA/BCG regional shares, which are public."),
    ("Employment actually hired", "Only announced job targets are public (PIB). EPFO payroll data is not plant-level."),
    ("Germanium world production", "USGS withholds a country breakdown for germanium."),
]


def main():
    out = dict(sources={k: dict(url=v[0], tier=v[1], title=v[2]) for k, v in S.items()},
               units=UNITS, tranches=TRANCHES, programme=[dict(date=d, event=e, src=s) for d, e, s in PROGRAMME], policy=POLICY,
               edges=[dict(supplier=a, country=c, unit=u, kind=k, status=st, what=w, src=s) for a, c, u, k, st, w, s in EDGES],
               listed=LISTED, controls=CONTROLS, gaps=[dict(item=a, why=b) for a, b in GAPS])
    for u in out["units"]:
        u["milestones"] = [dict(date=d, event=e, src=s) for d, e, s in u["milestones"]]
        for m in u["milestones"]:
            assert m["src"] in S, m
    for e in out["edges"]:
        assert e["src"] in S, e
    json.dump(out, open(os.path.join(ROOT, "data", "semis_registry.json"), "w"), indent=1, ensure_ascii=False)
    print("units", len(UNITS), "edges", len(EDGES), "sources", len(S))


if __name__ == "__main__":
    main()
