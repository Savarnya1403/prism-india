"""India data-asset catalog.

Structure mirrors the public Carbon Arc data library
(https://api.carbonarc.co/v2/public-library/data-library, the endpoint behind
https://www.carbonarc.ai/explore-data): 8 sector categories, each asset with
publisher, frequency, history, geography, access and key metrics.
`mirrors` names the Carbon Arc (US-focused) asset this Indian source stands in for.

Metadata policy: only facts stated by the publisher. Where a start date or lag
is not clearly published, the field says "See source" instead of a guess.
`live` links an asset to a series fetched by fetch_live.py.
"""

O_API, O_DL, O_DASH, REG, PAID = "Open · API", "Open · download", "Open · dashboard", "Free registration", "Commercial / report"

C = []


def a(cat, name, publisher, url, desc, freq, history, geo, access, metrics, mirrors, kind="Government", live=None, api=None, db=None):
    C.append(dict(category=cat, name=name, publisher=publisher, url=url, description=desc, frequency=freq,
                  history=history, geography=geo, access=access, metrics=metrics, mirrors=mirrors,
                  publisher_type=kind, live=live, api=api, db=db))


CS, MO, CJ, FE, HC, IA, SC, PP = ("Consumer Spending", "Media & Online Activity", "Companies & Jobs",
                                  "Financials & Economy", "Healthcare", "Industrial Activity",
                                  "Supply Chain & Trade", "People & Places")

# ---------------- Consumer Spending ----------------
a(CS, "UPI Product Statistics", "National Payments Corporation of India (NPCI)",
  "https://www.npci.org.in/what-we-do/upi/product-statistics",
  "Monthly volume (crore transactions) and value (₹ crore) of Unified Payments Interface transactions, plus number of live banks. The single best public read on Indian consumer digital spending.",
  "Monthly", "2016 – present", "All India", O_DASH,
  ["Transaction volume", "Transaction value (₹)", "Banks live on UPI"], "Credit Card – US Complete Panel", kind="Payments network")
a(CS, "UPI Ecosystem Statistics (apps & banks)", "National Payments Corporation of India (NPCI)",
  "https://www.npci.org.in/what-we-do/upi/upi-ecosystem-statistics",
  "Monthly UPI volume and value broken out by third-party app (e.g. PhonePe, Google Pay, Paytm) and by remitter/beneficiary bank, giving market share of each payments brand.",
  "Monthly", "See source", "All India", O_DASH,
  ["App-wise volume & value", "Bank-wise remitter/beneficiary stats", "Approval / decline rates"], "Credit Card – US Neo", kind="Payments network")
a(CS, "Bank-wise ATM / POS / Card Statistics", "Reserve Bank of India",
  "https://www.rbi.org.in/Scripts/ATMView.aspx",
  "Monthly, bank-by-bank counts of ATMs, PoS terminals, credit and debit cards outstanding, and card transaction volume and value at PoS and e-commerce.",
  "Monthly", "See source", "All India, by bank", O_DL,
  ["Credit cards outstanding", "Card spend at PoS & e-com", "ATM / PoS terminals"], "Credit Card – US Private Label")
a(CS, "Payment System Indicators", "Reserve Bank of India",
  "https://www.rbi.org.in/Scripts/PSIUserView.aspx",
  "Monthly volumes and values across RTGS, NEFT, IMPS, UPI, cards, prepaid instruments and other payment systems as compiled by the RBI.",
  "Monthly", "See source", "All India", O_DL,
  ["NEFT / RTGS / IMPS", "Card & PPI usage", "Digital payment totals"], "Credit Card – US Detailed Panel")
a(CS, "Consumer Price Index – item level", "National Statistics Office, MoSPI",
  "https://esankhyiki.mospi.gov.in/macroindicators?product=cpi",
  "Monthly CPI indices and y/y inflation for All India and each state, split rural / urban / combined, down to group, sub-group and item level. Available through MoSPI's public REST API.",
  "Monthly", "2011 – present (2012 base)", "All India, State, Rural/Urban", O_API,
  ["Headline & food inflation", "Item-level price indices", "State-wise inflation"], "POS – Supermarket", live="cpi",
  api="https://api.mospi.gov.in/api/cpi/getCPIIndex")
a(CS, "Household Consumption Expenditure Survey (HCES)", "National Statistics Office, MoSPI",
  "https://microdata.gov.in/NADA/index.php/catalog/CEXP",
  "Nationally representative survey of household spending on food and non-food items; unit-level microdata for 2022-23 and 2023-24 rounds with monthly per-capita consumption expenditure (MPCE).",
  "Periodic survey", "2022-23, 2023-24 rounds (earlier NSS rounds archived)", "State, Rural/Urban, Household", O_DL,
  ["MPCE by decile", "Food vs non-food share", "Item-level consumption"], "Receipt")
a(CS, "Retail & Wholesale Prices of Essential Commodities", "Department of Consumer Affairs – Price Monitoring Division",
  "https://fcainfoweb.nic.in/reports/report_menu_web.aspx",
  "Daily retail and wholesale prices of essential food items (rice, wheat, atta, pulses, edible oils, vegetables, milk, sugar, salt, tea) reported from price-reporting centres across India.",
  "Daily", "See source", "Centre (city), Zone", O_DASH,
  ["Daily retail price by centre", "Wholesale price", "All-India average"], "POS – Independent Convenience")
a(CS, "Agmarknet – Mandi Arrivals & Prices", "Directorate of Marketing & Inspection, Ministry of Agriculture",
  "https://agmarknet.gov.in/",
  "Daily arrivals and min / max / modal prices for agricultural commodities at regulated wholesale markets (mandis) across states. A daily feed is also published on data.gov.in.",
  "Daily", "See source", "Market (mandi), District, State", O_API,
  ["Modal price by commodity", "Arrivals (tonnes)", "Market-level spreads"], "POS – Premium Culinary Retail",
  api="https://www.data.gov.in/resource/current-daily-price-various-commodities-various-markets-mandi")
a(CS, "GST Statistics", "Goods and Services Tax Network (GSTN)",
  "https://www.gst.gov.in/download/gststatistics",
  "Statistics on GST registrations, return filing and settlement published by GSTN; monthly gross GST collections are announced by the Ministry of Finance.",
  "Monthly", "July 2017 – present", "All India, State", O_DL,
  ["Taxpayer registrations", "Return filing", "Collections by state"], "POS - Instore and Online")
a(CS, "India E-Receipts (commercial panel)", "Data Burning (via Carbon Arc)",
  "https://www.carbonarc.ai/explore-data",
  "The one India-specific consumer panel in Carbon Arc's own library: e-receipt data for India, January 2020 – present, weekly delivery of daily files. Listed here for completeness; access is commercial.",
  "Weekly delivery of daily files", "January 2020 – present", "India", PAID,
  ["Receipt-level spend", "Merchant / category"], "India E-Receipts", kind="Commercial")

# ---------------- Media & Online Activity ----------------
a(MO, "Telecom Subscription Data", "Telecom Regulatory Authority of India (TRAI)",
  "https://www.trai.gov.in/release-publication/reports/telecom-subscriptions-reports",
  "Monthly press release of wireless, wireline and broadband subscribers by operator and licensed service area (telecom circle), including 5G FWA and active (VLR) subscribers.",
  "Monthly", "See source", "Telecom circle, Operator", O_DL,
  ["Wireless subscribers", "Broadband subscribers", "Operator market share"], "Mobile App")
a(MO, "Indian Telecom Services Performance Indicators", "Telecom Regulatory Authority of India (TRAI)",
  "https://www.trai.gov.in/release-publication/reports/performance-indicators-reports",
  "Quarterly report on telecom, internet and broadcasting: internet subscribers, data usage per subscriber, ARPU, minutes of usage, DTH and cable subscribers.",
  "Quarterly", "See source", "All India, Telecom circle", O_DL,
  ["Data usage per sub", "ARPU", "Internet subscribers"], "App Intelligence")
a(MO, "BARC Weekly TV Viewership", "Broadcast Audience Research Council (BARC) India",
  "https://www.barcindia.co.in/data-insights",
  "Weekly top programmes and channels by genre and language, measured by India's industry-owned TV audience measurement body.",
  "Weekly", "See source", "All India, Language, Genre", O_DASH,
  ["Impressions by programme", "Top channels by genre"], "OTT Entertainment Streaming", kind="Industry body")
a(MO, "Google Trends – India", "Google",
  "https://trends.google.com/trends/explore?geo=IN",
  "Relative search interest for any term in India, by state and metro, from 2004 onward. Useful as a free clickstream proxy for brand and category demand.",
  "Daily / weekly", "2004 – present", "All India, State, Metro", O_DASH,
  ["Search interest index", "Rising queries", "Regional interest"], "Clickstream", kind="Platform")
a(MO, "Internet in India Report", "IAMAI & Kantar",
  "https://www.iamai.in/",
  "Annual survey-based estimate of active internet users in India, split urban/rural, gender and activity (OTT, social, payments, e-commerce).",
  "Annual", "See source", "All India, Urban/Rural, State", PAID,
  ["Active internet users", "Activity penetration"], "Clickstream & App Usage - US Panel", kind="Industry body")
a(MO, "Ormax Box Office Report", "Ormax Media",
  "https://www.ormaxmedia.com/insights/",
  "Monthly and annual gross domestic box office collections across Hindi, South-Indian languages and Hollywood releases in India.",
  "Monthly", "See source", "All India, Language", PAID,
  ["Gross box office (₹)", "Collections by language", "Top films"], "Movie Box Office", kind="Research firm")
a(MO, "Wikimedia Pageviews – Indian languages", "Wikimedia Foundation",
  "https://pageviews.wmcloud.org/?project=hi.wikipedia.org",
  "Open daily page-view counts for every article on Hindi, Tamil, Bengali, Telugu, Marathi and other Indic Wikipedias, available via REST API from July 2015.",
  "Daily", "July 2015 – present", "Article / project", O_API,
  ["Daily article views", "Top articles per language"], "YouTube Analytics", kind="Non-profit",
  api="https://wikimedia.org/api/rest_v1/")

# ---------------- Companies & Jobs ----------------
a(CJ, "EPFO Payroll Data", "Employees' Provident Fund Organisation, Ministry of Labour",
  "https://labour.gov.in/en/payroll-data-epfo",
  "Monthly provisional net payroll additions to EPFO (formal-sector employment) by age band, gender, state and industry, published by the Ministry of Labour around the 20th of each month and revised in later releases.",
  "Monthly", "September 2017 – present", "All India, State, Industry", O_DL,
  ["Net payroll additions", "New members by age", "First-time joiners"], "SMB Workforce")
a(CJ, "Periodic Labour Force Survey (PLFS)", "National Statistics Office, MoSPI",
  "https://esankhyiki.mospi.gov.in/macroindicators?product=plfs",
  "Labour-force participation, worker-population ratio and unemployment rate. Monthly (CWS) estimates since 2025, plus quarterly urban and annual reports. Public REST API.",
  "Monthly / Quarterly / Annual", "2017-18 – present", "All India, State, Gender, Age, Rural/Urban", O_API,
  ["Unemployment rate", "LFPR", "Worker-population ratio"], "Job Movements", live="plfs",
  api="https://api.mospi.gov.in/api/plfs/getData")
a(CJ, "Naukri JobSpeak Index", "Info Edge (Naukri.com)",
  "https://www.naukri.com/blog/naukri-jobspeak-it-hiring-shows-meaningful-recovery-and-ai-momentum-continues-white-collar-market-posts-12-yoy-growth-in-february-2026/",
  "Monthly index of white-collar hiring built from new job listings and recruiter searches on Naukri.com (base July 2008 = 1,000), broken out by industry, city and experience band. Published as a monthly blog release.",
  "Monthly", "July 2008 base – present", "All India, City, Industry", O_DASH,
  ["Job-posting index", "Hiring by sector", "Hiring by metro"], "U.S. Job Postings", kind="Platform")
a(CJ, "National Career Service Portal", "Ministry of Labour & Employment",
  "https://www.ncs.gov.in/",
  "Government job-matching portal with counts of active vacancies, registered job seekers and employers, plus job fairs.",
  "Continuous", "2015 – present", "All India, State", O_DASH,
  ["Active vacancies", "Registered job seekers"], "Job Openings")
a(CJ, "e-Shram – Unorganised Workers Registry", "Ministry of Labour & Employment",
  "https://eshram.gov.in/",
  "National database of unorganised-sector workers with dashboard breakdowns by state, occupation, age and gender.",
  "Continuous", "August 2021 – present", "All India, State, Occupation", O_DASH,
  ["Registered workers", "Occupation mix"], "U.S. Professional Profiles")
a(CJ, "MCA Company & LLP Master Data", "Ministry of Corporate Affairs",
  "https://www.mca.gov.in/content/mca/global/en/data-and-reports/company-llp-info.html",
  "Registry data on every Indian company and LLP: CIN, incorporation date, status, authorised and paid-up capital, industrial activity, plus monthly lists of incorporations and closures.",
  "Monthly", "See source", "Company, State (ROC)", O_DL,
  ["New incorporations", "Paid-up capital", "Active / struck-off status"], "Firmographics")
a(CJ, "Startup India – DPIIT Recognised Startups", "DPIIT, Ministry of Commerce & Industry",
  "https://www.startupindia.gov.in/",
  "Registry of DPIIT-recognised startups with sector, state and stage; the official count of India's startups.",
  "Continuous", "January 2016 – present", "All India, State, Sector", O_DASH,
  ["Recognised startups", "Startups by sector / state"], "Private Company Profiles")
a(CJ, "Udyam Registration (MSME)", "Ministry of Micro, Small & Medium Enterprises",
  "https://udyamregistration.gov.in/Default.aspx",
  "Live registration count of micro, small and medium enterprises with breakdown by enterprise size, state and social category.",
  "Continuous", "July 2020 – present", "All India, State, District", O_DASH,
  ["Registered MSMEs", "Employment reported", "Micro / small / medium mix"], "Firmographics")
a(CJ, "Government e-Marketplace (GeM)", "GeM SPV, Ministry of Commerce & Industry",
  "https://gem.gov.in/",
  "National public procurement marketplace: gross merchandise value, orders, buyers and sellers for central and state government purchases.",
  "Continuous", "August 2016 – present", "All India, Buyer organisation", O_DASH,
  ["Gross merchandise value", "Orders", "Sellers / MSEs"], "Global Government Contracts")
a(CJ, "Central Public Procurement Portal (CPPP)", "Department of Expenditure / NIC",
  "https://eprocure.gov.in/cppp/",
  "Tenders published by central ministries, departments and CPSEs, with live and archived tender notices and award of contract details.",
  "Daily", "See source", "Organisation, State", O_DASH,
  ["Live tenders", "Awards of contract"], "Global Government Contracts")
a(CJ, "IBBI Insolvency Statistics", "Insolvency and Bankruptcy Board of India",
  "https://ibbi.gov.in/",
  "Quarterly newsletter data on corporate insolvency resolution processes (CIRPs) admitted, resolved, liquidated, and realisations to creditors.",
  "Quarterly", "December 2016 – present", "All India, Sector", O_DL,
  ["CIRPs admitted", "Resolutions & liquidations", "Recovery rate"], "Layoffs & Business Expansion Data")
a(CJ, "Indian Patent Office Records", "Office of the Controller General of Patents, Designs & Trade Marks",
  "https://ipindia.gov.in/",
  "Patent, design and trademark applications, grants and e-register search for India, with annual reports of filing trends.",
  "Continuous", "See source", "Applicant, Field", O_DASH,
  ["Patent applications", "Grants", "Trademark filings"], "Product Launches")
a(CJ, "GitHub Innovation Graph – India", "GitHub",
  "https://innovationgraph.github.com/economies/in",
  "Quarterly open data on developers, organisations, repositories, git pushes and top programming languages for India, released under CC0.",
  "Quarterly", "2020 – present", "Economy (country)", O_DL,
  ["Developers", "Git pushes", "Top languages"], "Open-Source Development Activity", kind="Platform")
a(CJ, "Annual Survey of Unincorporated Sector Enterprises (ASUSE)", "National Statistics Office, MoSPI",
  "https://esankhyiki.mospi.gov.in/",
  "Survey of unincorporated non-agricultural enterprises (the informal sector): number of establishments, workers, GVA per worker. API access via eSankhyiki.",
  "Annual", "2021-22 – present", "All India, State, Activity", O_API,
  ["Establishments", "Workers", "GVA per worker"], "SMB Workforce")

# ---------------- Financials & Economy ----------------
a(FE, "National Accounts Statistics (GDP)", "National Statistics Office, MoSPI",
  "https://esankhyiki.mospi.gov.in/macroindicators?product=nas",
  "Quarterly and annual GDP, GVA by industry, consumption, investment, exports and imports at current and constant prices (new 2022-23 base). Public REST API.",
  "Quarterly / Annual", "See source (2022-23 & 2011-12 bases)", "All India, Industry", O_API,
  ["Real GDP growth", "GVA by sector", "PFCE / GFCF"], "Macroeconomic Data - St. Louis Fed", live="gdp",
  api="https://api.mospi.gov.in/api/nas/getNASData")
a(FE, "Database on Indian Economy (DBIE)", "Reserve Bank of India",
  "https://data.rbi.org.in/DBIE/",
  "RBI's statistical warehouse: money and banking, interest rates, credit by sector, forex reserves, exchange rates, BoP, external debt, state finances — thousands of time series.",
  "Daily – Annual", "Varies by series", "All India, State, Bank group", O_DL,
  ["Bank credit & deposits", "Forex reserves", "Policy & market rates"], "FFIEC Bank Reporting")
a(FE, "Handbook of Statistics on Indian Economy", "Reserve Bank of India",
  "https://www.rbi.org.in/Scripts/AnnualPublications.aspx?head=Handbook%20of%20Statistics%20on%20Indian%20Economy",
  "Annual compendium of long-run macro, monetary, fiscal, financial-market and external-sector time series.",
  "Annual", "See source", "All India", O_DL,
  ["Long-run macro series"], "Macroeconomic Data - St. Louis Fed")
a(FE, "Wholesale Price Index", "Office of the Economic Adviser, DPIIT",
  "https://eaindustry.nic.in/",
  "Monthly WPI for all commodities, primary articles, fuel & power and manufactured products down to item level. The press release now uses base 2022-23; MoSPI's API still serves the 2011-12 series.",
  "Monthly", "See source (base 2022-23 from 2026)", "All India, Commodity", O_API,
  ["WPI headline", "Item-level indices", "WPI inflation"], "Financial Reporting",
  api="https://api.mospi.gov.in/api/wpi/getWpiRecords")
a(FE, "BSE Corporate Announcements & Filings", "BSE Ltd.",
  "https://www.bseindia.com/corporates/ann.html",
  "Every listed company's regulatory filings — results, shareholding patterns, board meetings, corporate actions — as disclosed to the exchange.",
  "Real-time", "See source", "Listed company", O_DASH,
  ["Quarterly results", "Shareholding pattern", "Corporate actions"], "Financial Filing Forms", kind="Exchange")
a(FE, "NSE Reports & Bhavcopy", "National Stock Exchange of India",
  "https://www.nseindia.com/all-reports",
  "Daily end-of-day price files (bhavcopy), delivery data, indices and derivatives reports for all NSE-traded securities.",
  "Daily", "See source", "Security", O_DL,
  ["OHLC prices", "Delivery %", "F&O open interest"], "Stock Prices", kind="Exchange")
a(FE, "SEBI Bulletin & Statistics", "Securities and Exchange Board of India",
  "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=4&ssid=0&smid=0",
  "Monthly SEBI Bulletin and statistical reports on the securities market: primary issuance, secondary-market turnover, mutual funds, FPI flows, depositories and investor accounts.",
  "Monthly", "See source", "All India", O_DL,
  ["Capital raised", "Market turnover", "Demat accounts"], "Securities Ratings", kind="Regulator")
a(FE, "AMFI Mutual Fund NAVs & AUM", "Association of Mutual Funds in India",
  "https://www.amfiindia.com/net-asset-value",
  "Daily NAV of every Indian mutual fund scheme (also as a plain-text file) and monthly industry AUM, flows and SIP data.",
  "Daily / Monthly", "See source", "Scheme, AMC", O_DL,
  ["Scheme NAV", "Industry AUM", "Monthly SIP flows"], "Financial News & Data", kind="Industry body",
  api="https://www.amfiindia.com/spages/NAVAll.txt")
a(FE, "NSDL FPI Investment Data", "NSDL",
  "https://www.fpi.nsdl.co.in/",
  "Daily and monthly net investment by foreign portfolio investors in Indian equity, debt and hybrid instruments.",
  "Daily", "See source", "All India, Asset class", O_DASH,
  ["Net FPI equity flows", "Net FPI debt flows"], "Financial News & Data", kind="Depository")
a(FE, "FBIL Reference Rates", "Financial Benchmarks India Ltd.",
  "https://www.fbil.org.in/",
  "Official daily INR reference rates (USD, EUR, GBP, JPY), overnight MIBOR and G-sec valuation benchmarks.",
  "Daily", "See source", "Market", O_DASH,
  ["USD/INR reference rate", "MIBOR", "G-sec valuations"], "Stock Prices", kind="Benchmark administrator")
a(FE, "Controller General of Accounts – Monthly Accounts", "CGA, Ministry of Finance",
  "https://cga.nic.in/",
  "Monthly receipts, expenditure and fiscal deficit of the Union Government against budget estimates.",
  "Monthly", "See source", "Union Government", O_DL,
  ["Fiscal deficit", "Tax receipts", "Capex"], "Financial Reporting")
a(FE, "Union Budget Documents", "Ministry of Finance",
  "https://www.indiabudget.gov.in/",
  "Annual Union Budget, Economic Survey, demands for grants and receipts budget with multi-year actuals.",
  "Annual", "See source", "Union Government, Ministry", O_DL,
  ["Budget estimates", "Revised estimates", "Actuals"], "Financial Reporting")
a(FE, "RBI Notifications & Circulars", "Reserve Bank of India",
  "https://www.rbi.org.in/Scripts/NotificationUser.aspx",
  "All RBI notifications, master directions and circulars to banks and NBFCs, searchable by date and department.",
  "Daily", "See source", "All India", O_DASH,
  ["Circulars", "Master directions"], "Regulatory Updates")
a(FE, "e-Gazette of India", "Department of Publication / Ministry of Housing & Urban Affairs",
  "https://egazette.gov.in/",
  "Official Gazette notifications of laws, rules and government orders, searchable full-text archive.",
  "Daily", "See source", "All India", O_DASH,
  ["Gazette notifications"], "Regulatory Updates")

# ---------------- Healthcare ----------------
a(HC, "National Family Health Survey (NFHS)", "International Institute for Population Sciences / MoHFW",
  "https://www.nfhsiips.in/",
  "Large-scale household survey on fertility, child and maternal health, nutrition, anaemia and NCD risk factors with state and district fact sheets. Unit-level data for NFHS-5 is distributed by The DHS Program (dhsprogram.com).",
  "Survey rounds", "NFHS-1 (1992-93) – NFHS-5 (2019-21)", "All India, State, District", O_DL,
  ["Stunting / wasting", "Immunisation", "Anaemia", "Institutional births"], "Population Health Measures - US")
a(HC, "Health Management Information System (HMIS)", "Ministry of Health & Family Welfare",
  "https://hmis.mohfw.gov.in/",
  "Monthly facility-reported public-health service data: deliveries, immunisation, outpatient / inpatient visits and lab tests from health facilities across India.",
  "Monthly", "See source", "State, District, Facility", O_DASH,
  ["Institutional deliveries", "OPD / IPD", "Immunisations"], "Healthcare Closed Claims")
a(HC, "Ayushman Bharat PM-JAY", "National Health Authority",
  "https://nha.gov.in/PM-JAY",
  "India's public health-insurance scheme: Ayushman cards issued, hospital admissions authorised, empanelled hospitals and claims.",
  "Continuous", "September 2018 – present", "All India, State", O_DASH,
  ["Hospital admissions", "Ayushman cards", "Empanelled hospitals"], "Medical & Pharmacy Open Claims")
a(HC, "NPPA Drug Price Notifications", "National Pharmaceutical Pricing Authority",
  "https://www.nppa.gov.in/",
  "Ceiling prices of scheduled formulations under the Drugs (Prices Control) Order, retail prices of new drugs, and price monitoring.",
  "As notified", "See source", "Formulation", O_DL,
  ["Ceiling price", "Retail price notifications"], "Healthcare Pricing", kind="Regulator")
a(HC, "Sample Registration System (SRS)", "Office of the Registrar General & Census Commissioner",
  "https://censusindia.gov.in/census.website/data/SRSSTAT",
  "Annual vital statistics: birth rate, death rate, infant mortality, maternal mortality and total fertility rate by state.",
  "Annual", "See source", "All India, State, Rural/Urban", O_DL,
  ["IMR", "MMR", "TFR", "Crude birth / death rate"], "Population Health Measures - US")
a(HC, "Clinical Trials Registry – India (CTRI)", "ICMR – National Institute of Medical Statistics",
  "https://ctri.nic.in/",
  "Mandatory public registry of clinical trials conducted in India: sponsor, phase, condition, sites and status.",
  "Continuous", "July 2007 – present", "Trial, Site", O_DASH,
  ["Registered trials", "Trial phase & sponsor"], "Medicare Claims & Commercial Price Transparency")
a(HC, "CDSCO Approvals", "Central Drugs Standard Control Organisation",
  "https://cdsco.gov.in/",
  "New drug approvals, medical-device licences, clinical-trial permissions and drug alerts from India's drug regulator.",
  "As published", "See source", "Product", O_DL,
  ["New drug approvals", "Drug alerts", "Device licences"], "Medical & Pharmacy Open Claims", kind="Regulator")

# ---------------- Industrial Activity ----------------
a(IA, "Index of Industrial Production (IIP)", "National Statistics Office, MoSPI",
  "https://esankhyiki.mospi.gov.in/macroindicators?product=iip",
  "Monthly index of industrial output for mining, manufacturing (23 industry groups) and electricity, plus use-based classification. Public REST API.",
  "Monthly", "See source (2011-12 base)", "All India, Industry", O_API,
  ["IIP growth", "Manufacturing", "Capital / consumer goods"], "Distributor Flooring", live="iip",
  api="https://api.mospi.gov.in/api/iip/getIIPMonthly")
a(IA, "India Semiconductor Mission – Approved Units", "Ministry of Electronics & IT (via PIB)",
  "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2258119",
  "Cabinet-approved fabs, compound-semiconductor and assembly/test (ATMP/OSAT) units under the India Semiconductor Mission, with investment, capacity, location and production status from PIB releases.",
  "As approved", "June 2023 – present", "Unit, State", O_DL,
  ["Approved investment", "Capacity", "Operational status"], "Facility-Level Risk Intelligence", live="fabmap")
a(IA, "Index of Eight Core Industries", "Office of the Economic Adviser, DPIIT",
  "https://eaindustry.nic.in/",
  "Monthly output index of coal, crude oil, natural gas, refinery products, fertilisers, steel, cement and electricity (≈40% weight of IIP).",
  "Monthly", "See source", "All India", O_DL,
  ["Core index growth", "Steel / cement / power output"], "Distributor Flooring")
a(IA, "Annual Survey of Industries (ASI)", "National Statistics Office, MoSPI",
  "https://esankhyiki.mospi.gov.in/macroindicators?product=asi",
  "Factory-sector census/sample: number of factories, workers, fixed capital, output, GVA and wages by industry and state. API and unit-level data.",
  "Annual", "See source", "All India, State, NIC industry", O_API,
  ["Factories", "Employment", "GVA", "Wages"], "Facility-Level Risk Intelligence",
  api="https://api.mospi.gov.in/api/asi/getASIData")
a(IA, "Vahan Dashboard – Vehicle Registrations", "Ministry of Road Transport & Highways",
  "https://vahan.parivahan.gov.in/vahan4dashboard/",
  "Vehicle registrations by state, RTO, vehicle class, fuel type (incl. EV) and manufacturer, updated daily — the go-to source for auto and EV sales tracking.",
  "Daily", "See source", "State, RTO, Maker, Fuel", O_DASH,
  ["Registrations by maker", "EV share", "Registrations by fuel"], "Vehicle Registration")
a(IA, "SIAM Auto Industry Statistics", "Society of Indian Automobile Manufacturers",
  "https://www.siam.in/statistics.aspx",
  "Monthly domestic sales (factory dispatches), production and exports of passenger vehicles, two-wheelers, three-wheelers and commercial vehicles.",
  "Monthly", "See source", "All India, Segment", REG,
  ["PV / 2W dispatches", "Production", "Exports"], "Vehicle Registration", kind="Industry body")
a(IA, "Grid-India Daily Power Supply Report", "Grid Controller of India",
  "https://grid-india.in/",
  "Daily all-India and regional peak demand met, energy met, shortages and generation by source.",
  "Daily", "See source", "All India, Region, State", O_DL,
  ["Peak demand met", "Energy met", "Generation by source"], "Industrials Foot Traffic")
a(IA, "Central Electricity Authority Reports", "Central Electricity Authority",
  "https://cea.nic.in/",
  "Monthly installed generating capacity by state and source, peak demand met, energy supplied, plant load factor and capacity additions; the CEA dashboard exposes these as public JSON.",
  "Monthly", "See source", "All India, State, Plant", O_API,
  ["Installed capacity", "PLF", "Generation"], "Facility-Level Risk Intelligence")
a(IA, "PPAC Petroleum Statistics", "Petroleum Planning & Analysis Cell",
  "https://ppac.gov.in/",
  "Monthly consumption of petroleum products (diesel, petrol, LPG, ATF), crude production, imports and refinery throughput.",
  "Monthly", "See source", "All India, Product", O_DL,
  ["Diesel / petrol consumption", "Crude imports", "Refinery output"], "Locations - US Transportation")
a(IA, "Indian Bureau of Mines – Mineral Production", "Indian Bureau of Mines, Ministry of Mines",
  "https://ibm.gov.in/",
  "Monthly and annual statistics of mineral production by mineral and state, plus Indian Minerals Yearbook.",
  "Monthly", "See source", "State, Mineral", O_DL,
  ["Mineral production", "Value of production"], "Mine Hours - MSHA")
a(IA, "Ministry of Coal Production Data", "Ministry of Coal",
  "https://coal.gov.in/",
  "Monthly coal production, offtake and despatch by company (Coal India subsidiaries, SCCL, captive).",
  "Monthly", "See source", "Company", O_DL,
  ["Coal production", "Offtake"], "Mine Hours - MSHA")
a(IA, "NHB RESIDEX", "National Housing Bank",
  "https://residex.nhbonline.org.in/",
  "Quarterly housing price indices for Indian cities, based on valuation and market prices.",
  "Quarterly", "See source", "City", O_DASH,
  ["House price index", "City-level price change"], "Housing Permits")
a(IA, "MNRE Physical Progress", "Ministry of New & Renewable Energy",
  "https://mnre.gov.in/",
  "Installed renewable energy capacity by source (solar, wind, bio, small hydro) and state, updated monthly.",
  "Monthly", "See source", "All India, State, Source", O_DL,
  ["Solar capacity", "Wind capacity"], "Facility-Level Risk Intelligence")

# ---------------- Supply Chain & Trade ----------------
a(SC, "Foreign Trade Data (TradeStat)", "Department of Commerce / DGCI&S",
  "https://tradestat.commerce.gov.in/",
  "Commodity × country export and import data for India at HS 2/4/6/8-digit level, monthly and annual.",
  "Monthly", "See source", "Country, HS commodity", O_DASH,
  ["Exports by HS code", "Imports by country", "Trade balance"], "Import/Export - US")
a(SC, "UN Comtrade – India", "United Nations Statistics Division",
  "https://comtradeplus.un.org/",
  "India's reported merchandise trade with every partner at HS detail, with a free public preview API.",
  "Annual / Monthly", "See source", "Partner country, HS commodity", O_API,
  ["Exports by partner", "Imports by partner"], "Global Trade Flows", kind="Multilateral", live="comtrade",
  api="https://comtradeapi.un.org/public/v1/preview/C/A/HS")
a(SC, "Basic Port Statistics & Port Sector Updates", "Ministry of Ports, Shipping & Waterways",
  "https://shipmin.gov.in/",
  "Annual Basic Port Statistics of India (port-wise and commodity-wise cargo, time series from 2001-02) and periodic 'Update on Indian Ports Sector' reports covering major and non-major ports.",
  "Annual / Half-yearly", "2001-02 – present (time series)", "Port, Commodity", O_DL,
  ["Cargo tonnage", "Container TEUs"], "Maritime Data")
a(SC, "e-NAM Trade Data", "Small Farmers' Agribusiness Consortium, Ministry of Agriculture",
  "https://enam.gov.in/web/dashboard/trade-data",
  "Daily commodity-wise arrivals, traded quantity and prices across mandis integrated with the National Agriculture Market.",
  "Daily", "See source", "Mandi, State, Commodity", O_DASH,
  ["Traded quantity", "Min / max / modal price"], "Commodity Metrics")
a(SC, "Food Corporation of India – Stock Position", "Food Corporation of India",
  "https://fci.gov.in/",
  "Central pool stock of rice and wheat, procurement and offtake.",
  "Monthly", "See source", "All India, State", O_DL,
  ["Rice & wheat stocks", "Procurement"], "Commodity Metrics")
a(SC, "DGCA Air Traffic Data", "Directorate General of Civil Aviation",
  "https://www.dgca.gov.in/",
  "Monthly domestic passenger traffic by airline, market share, load factor and on-time performance.",
  "Monthly", "See source", "Airline", O_DL,
  ["Domestic passengers", "Airline market share", "Load factor"], "Locations - US Transportation", kind="Regulator")
a(SC, "AAI Traffic News", "Airports Authority of India",
  "https://www.aai.aero/en/business-opportunities/aai-traffic-news",
  "Monthly aircraft movements, passengers and freight (tonnes) at Indian airports.",
  "Monthly", "See source", "Airport", O_DL,
  ["Passengers", "Air freight", "Aircraft movements"], "Trade Claims")

# ---------------- People & Places ----------------
a(PP, "Census of India 2011", "Office of the Registrar General & Census Commissioner",
  "https://censusindia.gov.in/",
  "Population, households, amenities, literacy, workers and migration down to village and ward level. 2011 is the latest completed census.",
  "Decennial", "1872 – 2011", "State, District, Sub-district, Village/Town", O_DL,
  ["Population", "Literacy", "Household amenities"], "Census - US")
a(PP, "Real-time Air Quality – CPCB", "Central Pollution Control Board via data.gov.in",
  "https://www.data.gov.in/resource/real-time-air-quality-index-various-locations",
  "Hourly pollutant readings (PM2.5, PM10, NO₂, SO₂, CO, O₃, NH₃) from continuous ambient air-quality monitoring stations across India, via open API.",
  "Hourly", "Rolling (current readings)", "Station, City, State", O_API,
  ["PM2.5 / PM10", "NO₂ / SO₂ / O₃"], "Environmental Data", live="aqi",
  api="https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69")
a(PP, "India Meteorological Department", "IMD, Ministry of Earth Sciences",
  "https://mausam.imd.gov.in/",
  "Daily observations, district-wise rainfall, monsoon progress, forecasts and gridded historical rainfall/temperature data.",
  "Daily", "Gridded rainfall from 1901", "Station, District, Grid", O_DL,
  ["District rainfall", "Temperature", "Monsoon departure"], "Weather Data")
a(PP, "SHRUG – Socioeconomic High-resolution Rural-Urban Geographic data", "Development Data Lab",
  "https://www.devdatalab.org/shrug",
  "Open research platform linking Census, Economic Census, elections, night lights, forest cover and more at the village/town level across India.",
  "Periodic", "1990s – 2020s (by module)", "Village / Town", O_DL,
  ["Night lights", "Economic Census firms", "Election outcomes"], "Cohort Attributes", kind="Research")
a(PP, "Bhuvan Geoportal", "National Remote Sensing Centre, ISRO",
  "https://bhuvan.nrsc.gov.in/",
  "Satellite imagery and thematic layers (land use, water bodies, disasters) with open data downloads.",
  "Varies", "See source", "Grid / polygon", O_DL,
  ["Land use / land cover", "Imagery"], "Extreme Weather Data")
a(PP, "Open Government Data Platform", "National Informatics Centre, MeitY",
  "https://www.data.gov.in/",
  "India's central open-data portal: hundreds of thousands of resources from central and state bodies, many with JSON/XML APIs (incl. pincode directory, mandi prices, AQI).",
  "Varies", "2012 – present", "Varies", O_API,
  ["Catalogs across ministries", "REST APIs"], "Point of Interest", api="https://api.data.gov.in/")
a(PP, "UDISE+ School Education", "Department of School Education & Literacy",
  "https://udiseplus.gov.in/",
  "Annual school-level data: enrolment, teachers, infrastructure for every recognised school.",
  "Annual", "See source", "School, District, State", O_DASH,
  ["Enrolment", "Teachers", "School infrastructure"], "Cohort Attributes")
a(PP, "AISHE – Higher Education Survey", "Ministry of Education",
  "https://aishe.gov.in/",
  "Annual survey of universities, colleges and standalone institutions: enrolment, GER, faculty.",
  "Annual", "2010-11 – present", "Institution, State", O_DL,
  ["Enrolment", "GER", "Faculty"], "Cohort Attributes")
a(PP, "Election Commission Statistical Reports", "Election Commission of India",
  "https://www.eci.gov.in/statistical-reports",
  "Constituency-level results, turnout and electors for Lok Sabha and Assembly elections.",
  "Per election", "1951 – present", "Constituency, State", O_DL,
  ["Turnout", "Vote share", "Electors"], "Cohort Attributes")
a(PP, "Ministry of Tourism Statistics", "Ministry of Tourism",
  "https://tourism.gov.in/",
  "Foreign tourist arrivals, foreign exchange earnings from tourism and domestic tourist visits by state.",
  "Monthly / Annual", "See source", "All India, State", O_DL,
  ["Foreign tourist arrivals", "FEE from tourism"], "Foot Traffic")
a(PP, "Time Use Survey", "National Statistics Office, MoSPI",
  "https://esankhyiki.mospi.gov.in/",
  "How people aged 6+ spend 24 hours: paid work, unpaid domestic and care work, learning, leisure — by gender and region.",
  "Periodic", "2019, 2024", "All India, State, Gender", O_API,
  ["Minutes in paid work", "Unpaid care work", "Leisure"], "Cohort Attributes")
a(PP, "World Development Indicators – India", "World Bank",
  "https://data.worldbank.org/country/india",
  "Harmonised international indicators for India (population, urbanisation, internet use, FDI, remittances, health spending) compiled from national and international sources.",
  "Annual", "1960 – present", "Country", O_API,
  ["Population", "GDP per capita", "Internet users"], "Census - US", kind="Multilateral", live="worldbank",
  api="https://api.worldbank.org/v2/country/IND/indicator/")


# ---------------- databases added for the markets / alt-data build
a(FE, "NSE Participant-wise Open Interest", "National Stock Exchange of India",
  "https://www.nseindia.com/all-reports-derivatives",
  "Daily open interest in index and stock futures and options split by FII, DII, Pro and Client, published as a CSV in NSE's archives. The standard read on institutional positioning.",
  "Daily", "See source", "Market, participant type", O_DL,
  ["FII index futures long/short", "Client positioning", "Options OI by participant"], "Financial News & Data", kind="Exchange",
  api="https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_DDMMYYYY.csv", db="markets")
a(FE, "NSE Security-wise Delivery Data", "National Stock Exchange of India",
  "https://www.nseindia.com/all-reports",
  "Daily file with traded quantity, delivery quantity and delivery percentage for every security; delivery shifts are a classic accumulation signal.",
  "Daily", "See source", "Security", O_DL,
  ["Delivery %", "Traded quantity", "Average price"], "Stock Prices", kind="Exchange",
  api="https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_DDMMYYYY.csv", db="markets")
a(FE, "NIFTY Index Constituents", "NSE Indices Ltd.",
  "https://www.niftyindices.com/",
  "Constituent lists with industry classification for NIFTY 50, NIFTY 100, NIFTY 500 and other indices, as downloadable CSVs.",
  "Semi-annual rebalance", "See source", "Index, company", O_DL,
  ["Constituents", "Industry", "ISIN"], "Firmographics", kind="Exchange", api="https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv", db="markets")
a(IA, "CEA MERIT India – 2-minute grid data", "Central Electricity Authority",
  "https://cea.nic.in/",
  "All-India demand met and generation by source (thermal, solar, wind, hydro, nuclear, gas) every 2 minutes, from CEA's public MERIT feed.",
  "2-minute", "Recent months (rolling)", "All India", O_API,
  ["Demand met", "Solar generation", "Thermal generation"], "Industrials Foot Traffic", api="https://cea.nic.in/api/merit-india/generation?date=YYYY-MM-DD", db="sectors")
a(CS, "FADA Vehicle Retail Data", "Federation of Automobile Dealers Associations",
  "https://fada.in/press-release-list.php",
  "Monthly vehicle retail registrations compiled with MoRTH from 1,400+ RTOs: category-wise units, urban/rural split, fuel mix and OEM-wise market share annexures.",
  "Monthly", "See source", "All India, Category, OEM", O_DL,
  ["Retail units by category", "OEM market share", "EV share"], "Vehicle Registration", kind="Industry body", db="sectors")
a(MO, "Wikimedia Pageviews – Indian companies", "Wikimedia Foundation",
  "https://wikimedia.org/api/rest_v1/",
  "Daily English-Wikipedia page views for NIFTY 100 companies, used as a free investor-attention signal.",
  "Daily", "July 2015 – present", "Article", O_API,
  ["Daily views", "Attention z-score"], "Clickstream", kind="Non-profit", api="https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/", db="alt")
a(MO, "GDELT News – Indian companies", "The GDELT Project",
  "https://www.gdeltproject.org/",
  "Daily counts and average tone of Indian-source online news coverage for NIFTY 50 companies, from the GDELT DOC 2.0 API.",
  "Daily", "Rolling 3 months (API)", "Company", O_API,
  ["Article volume", "Average tone"], "Financial News & Data", kind="Research", api="https://api.gdeltproject.org/api/v2/doc/doc", db="alt")
a(MO, "App Store India Charts", "Apple",
  "https://rss.applemarketingtools.com/",
  "Apple's official top-free and top-paid iPhone app rankings for the India storefront, as a JSON feed.",
  "Daily", "Current chart", "India storefront", O_API,
  ["App rank", "Developer", "Genre"], "App Intelligence", kind="Platform", api="https://rss.applemarketingtools.com/api/v2/in/apps/top-free/100/apps.json", db="alt")

DBMAP = {"NSE Reports & Bhavcopy": "markets", "AMFI Mutual Fund NAVs & AUM": "funds", "Central Electricity Authority Reports": "sectors",
         "UN Comtrade – India": "macro", "World Development Indicators – India": "macro", "Consumer Price Index – item level": "macro",
         "Index of Industrial Production (IIP)": "macro", "National Accounts Statistics (GDP)": "macro", "Telecom Subscription Data": "sectors",
         "PPAC Petroleum Statistics": "sectors", "Database on Indian Economy (DBIE)": "sectors", "FBIL Reference Rates": "sectors",
         "SIAM Auto Industry Statistics": "sectors", "Vahan Dashboard – Vehicle Registrations": "sectors", "Google Trends – India": "alt"}
for x in C:
    x["db"] = x.get("db") or DBMAP.get(x["name"])

for i, x in enumerate(C, 1):
    x["id"] = f"IN{i:04d}"
