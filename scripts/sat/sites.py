"""Satellite site catalogue. Windows are analysis boxes (km x km) around a named feature; coordinates were checked
visually against Sentinel-2 imagery (contact sheet in data/sources/sat/). `metric` is the headline series for the theme."""
THEMES = {
    "reservoir": dict(label="Reservoirs", metric="water_km2", unit="km² of open water", why="Hydropower output, irrigation and rabi sowing; NDWI water mask."),
    "solar": dict(label="Solar parks", metric="panel_km2", unit="km² of panel-like surface (lower bound on desert sand)", why="Installed-capacity build-out ahead of commissioning reports. Dec-Feb only: monsoon vegetation and pre-monsoon dust break the panel signature.", months=[12, 1, 2]),
    "mine": dict(label="Mines & coalfields", metric="bare_km2", unit="km² of non-vegetated ground (pits, dumps, roads); low confidence", why="Mine footprint, Jan-Mar only. Low confidence: haze and soil moisture move single scenes a lot, so read multi-year direction, not monthly change.", months=[1, 2, 3]),
    "build": dict(label="Megaprojects", metric="roof_km2", unit="km² of roof-like surface", why="Construction progress at airports, refineries and industrial parks."),
    "plant": dict(label="Company plants & infrastructure", metric="roof_km2", unit="km² of roof-like surface", why="Construction and expansion at named company plants."),
    "crop": dict(label="Crop belts", metric="ndvi_mean", unit="mean NDVI of clear land pixels", why="Crop vigour by season and year, ahead of official estimates."),
}
SITES = [
    # reservoirs
    ("bhakra", "reservoir", "Gobind Sagar (Bhakra), HP", 31.40, 76.48, 30),
    ("sardar_sarovar", "reservoir", "Sardar Sarovar, Gujarat/MP", 21.90, 73.95, 24),
    ("indira_sagar", "reservoir", "Indira Sagar, MP", 22.33, 76.70, 30),
    ("nagarjuna_sagar", "reservoir", "Nagarjuna Sagar, Telangana/AP", 16.47, 79.075, 30),
    ("srisailam", "reservoir", "Srisailam, AP/Telangana", 16.12, 78.70, 30),
    ("hirakud", "reservoir", "Hirakud, Odisha", 21.548, 83.72, 30),
    ("tehri", "reservoir", "Tehri, Uttarakhand", 30.43, 78.45, 14),
    ("koyna", "reservoir", "Koyna (Shivsagar), Maharashtra", 17.55, 73.72, 20),
    ("ukai", "reservoir", "Ukai, Gujarat", 21.25, 73.82, 24),
    ("mettur", "reservoir", "Mettur (Stanley), Tamil Nadu", 11.85, 77.762, 18),
    # solar parks
    ("khavda", "solar", "Khavda RE Park, Gujarat (Rann of Kutch)", 24.12, 69.50, 26),
    ("pavagada", "solar", "Pavagada Solar Park, Karnataka", 14.25, 77.43, 16),
    ("rewa", "solar", "Rewa Ultra Mega Solar, MP", 24.50, 81.53, 12),
    ("np_kunta", "solar", "NP Kunta Solar Park, AP", 14.03, 78.43, 14),
    # mines
    ("gevra", "mine", "Gevra-Kusmunda coal mines (SECL), Chhattisgarh", 22.33, 82.62, 14),
    ("singrauli", "mine", "Singrauli coalfield (NCL), MP/UP", 24.12, 82.65, 20),
    ("jharia", "mine", "Jharia coalfield (BCCL), Jharkhand", 23.75, 86.40, 16),
    ("talcher", "mine", "Talcher coalfield (MCL), Odisha", 20.95, 85.17, 18),
    ("bailadila", "mine", "Bailadila iron ore (NMDC), Chhattisgarh", 18.65, 81.25, 16),
    # megaprojects
    ("navi_mumbai_airport", "build", "Navi Mumbai International Airport", 18.99, 73.07, 8),
    ("jamnagar", "build", "Jamnagar refinery & giga complex (RIL)", 22.34, 69.90, 16),
    ("gift_city", "build", "GIFT City, Gandhinagar", 23.16, 72.68, 5),
    ("mundra", "build", "Mundra port & SEZ, Gujarat", 22.76, 69.70, 14),
    # company plants (windows on the plant, checked against imagery). Steel plants (Kalinganagar, Dolvi), Vizhinjam port and
    # Amaravati were tested and dropped: dark industrial roofs, sea glare and small noisy signals make the roof measure unreliable there.
    ("maruti_kharkhoda", "plant", "Maruti Suzuki Kharkhoda plant (IMT Kharkhoda, Haryana)", 28.842, 76.940, 6),
    ("ola_krishnagiri", "plant", "Industrial complex at Pochampalli, Krishnagiri (reported Ola Electric Futurefactory site; location-matched)", 12.300, 78.409, 5),
    # crop belts
    ("ludhiana", "crop", "Punjab wheat-rice belt (Ludhiana)", 30.85, 75.85, 20),
    ("karnal", "crop", "Haryana wheat-rice belt (Karnal)", 29.69, 76.98, 20),
    ("muzaffarnagar", "crop", "Western UP sugarcane (Muzaffarnagar)", 29.47, 77.70, 20),
    ("yavatmal", "crop", "Vidarbha cotton (Yavatmal)", 20.39, 78.13, 20),
    ("latur", "crop", "Marathwada soybean (Latur)", 18.40, 76.57, 20),
    ("bardhaman", "crop", "Bengal rice bowl (Bardhaman)", 23.23, 87.86, 20),
    ("nalgonda", "crop", "Telangana paddy (Miryalaguda)", 16.87, 79.56, 20),
]
