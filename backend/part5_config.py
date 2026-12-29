"""Part 5: free mosaic triangulation add-on (2026) on the shared spine.

All external sources are stubs, manual-only slots, or rule watches. No Part 5
source is polled. EOG VNF/VBD, Google Popular Times, and Strava Global Heatmap
are excluded from automated polling and are never scraped or mocked.
"""

from __future__ import annotations

PART5_VERSION = "v0.5"
PART5_STANDARD = "Pt 5 / free mosaic triangulation (2026)"

# Sources kept out of automated polling. Stub only; do not scrape, buy, or mock.
PAID_OR_MANUAL_ONLY = ["eog_vnf_vbd", "google_popular_times", "strava_heatmap"]

# Part 5 source register. `automated_polling` is False for every row in v0.5.
# `eligible_for_automation` marks free slots that may be wired later.
PART5_SOURCES: list[dict[str, object]] = [
    # A. Hidden tech / test programs (TECHINT proxy)
    {
        "id": "fcc_els_eas", "module": "Hidden Tech / Test Programs", "name": "FCC ELS / EAS", "status": "manual",
        "plane": "bureaucracy", "automation": "manual_web_form",
        "eligible_for_automation": False, "automated_polling": False,
        "access": "Free web forms; no official REST API. Avoid paid wrappers. ELS/EAS reports: Form 442 / STA <= 6 months; FCC IDs, grants, exhibits, TCBs and test firms.",
        "license": "US government public data; FCC terms",
        "note": "Manual web form only. No scraper, no paid wrapper, no automated poll. Stub returns no records.",
        "join_keys": "geo_radius, date_window",
        "required_env": "",
    },
    {
        "id": "faa_aircraft_registry", "module": "Hidden Tech / Test Programs", "name": "FAA Aircraft Registry", "status": "stub",
        "plane": "movement", "automation": "free_download_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Free downloadable database at registry.faa.gov",
        "license": "US government public data; FAA terms",
        "note": "Maps N-number / Mode S hex to owner and model. Stub: no download in v0.5.",
        "join_keys": "mode_s_hex, n_number",
        "required_env": "",
    },
    {
        "id": "sam_gov", "module": "Hidden Tech / Test Programs", "name": "SAM.gov Contract Awards API", "status": "stub",
        "plane": "bureaucracy", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Free Login.gov account for full access; replaces FPDS.gov (moved into SAM.gov 2026-02-24). FPDS ATOM feed is retiring for SAM.gov Contract Awards API. USAspending.gov is the no-key fallback.",
        "license": "US government public data; SAM.gov terms",
        "note": "Primary US federal procurement award slot. Stub: no API key or Login.gov session and no request. Fallback: USAspending.gov.",
        "join_keys": "geo_radius, date_window, h3_cell",
        "required_env": "SAM_GOV_API_KEY",
    },
    {
        "id": "usaspending", "module": "Hidden Tech / Test Programs", "name": "USAspending.gov (no-key fallback)", "status": "stub",
        "plane": "bureaucracy", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Keyless fallback API when SAM.gov Login.gov or key access is unavailable",
        "license": "US government public data",
        "note": "Fallback for federal contract awards. Stub: no request.",
        "join_keys": "geo_radius, date_window",
        "required_env": "",
    },
    {
        "id": "eu_ted_v3", "module": "Hidden Tech / Test Programs", "name": "EU TED v3", "status": "stub",
        "plane": "bureaucracy", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Keyless POST https://api.ted.europa.eu/v3/notices/search; 250/page; use ITERATION past 15k rows; dedupe classification-cpv; read estimated-value-cur-proc",
        "license": "Cite TED / (c) EU under Decision 2011/833/EU",
        "note": "EU procurement notices. Stub: no POST. Dedupe by classification-cpv and paging with ITERATION beyond 15k rows when enabled.",
        "join_keys": "geo_radius, date_window",
        "required_env": "",
    },
    {
        "id": "uk_find_a_tender", "module": "Hidden Tech / Test Programs", "name": "UK Find a Tender", "status": "stub",
        "plane": "bureaucracy", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Keyless GET https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages; 100/page; client-side keyword/CPV filter; dedupe amended IDs",
        "license": "OGL v3.0; cite",
        "note": "UK procurement OCDS packages. Stub: no GET. Dedupe amended IDs client-side when enabled.",
        "join_keys": "geo_radius, date_window",
        "required_env": "",
    },
    # B. Industrial / unreported output (imagery & telemetry proxy)
    {
        "id": "nasa_tempo", "module": "Industrial / Unreported Output", "name": "NASA TEMPO", "status": "stub",
        "plane": "physics", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Free Earthdata/ASDC login. V04 standard ~6 hr; V02 NRT ~2-3 hr. Hourly North America (~2 x 4.75 km center; L3 0.02 x 0.02 deg). NO2 vs Pandora R^2 about 0.73.",
        "license": "NASA open data; Earthdata terms",
        "note": "Hourly NO2 proxy over North America. Stub: no Earthdata login or download.",
        "join_keys": "lat_lon, hour_day",
        "required_env": "EARTHDATA_TOKEN",
    },
    {
        "id": "sentinel_5p", "module": "Industrial / Unreported Output", "name": "ESA Sentinel-5P", "status": "stub",
        "plane": "physics", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Free Copernicus Data Space Ecosystem (CDSE) account; non-North-America coverage",
        "license": "CC BY-SA 3.0 IGO",
        "note": "Non-North-America NO2/physics proxy. Stub: no CDSE token or download.",
        "join_keys": "lat_lon, hour_day",
        "required_env": "CDSE_TOKEN",
    },
    {
        "id": "black_marble", "module": "Industrial / Unreported Output", "name": "NASA Black Marble VNP46A2", "status": "stub",
        "plane": "physics", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Free Earthdata token; VNP46A2 v2.0 / Collection 2 via BlackMarblePy. Float radiance, no flare saturation; land + water coverage.",
        "license": "NASA open data; Earthdata terms",
        "note": "Mandatory_Quality_Flag: 0=good, 2=SZA 102-108 deg, 3=eclipse, 4=aurora, 5=glint. Stub: no Earthdata token or raster download.",
        "join_keys": "lat_lon, hour_day",
        "required_env": "EARTHDATA_TOKEN",
    },
    {
        "id": "eia_v2", "module": "Industrial / Unreported Output", "name": "EIA API v2", "status": "stub",
        "plane": "physics", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Free API key at eia.gov/opendata/; includes EIA-930 grid load",
        "license": "US government public data; EIA terms",
        "note": "Grid load proxy for plant activity when filings lag. Stub: no API key or request.",
        "join_keys": "lat_lon, hour_day",
        "required_env": "EIA_API_KEY",
    },
    {
        "id": "epa_echo", "module": "Industrial / Unreported Output", "name": "EPA ECHO REST", "status": "stub",
        "plane": "bureaucracy", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Free federal permits, compliance, and violations API",
        "license": "US government public data; EPA terms",
        "note": "Facility permit and compliance anchor. Stub: no request.",
        "join_keys": "permit_id, lat_lon",
        "required_env": "",
    },
    # C. Military tests & sea/air closures (ELINT/FISINT proxy)
    {
        "id": "nga_msi", "module": "Military Tests / Sea-Air Closures", "name": "NGA Maritime Safety Information (MSI)", "status": "stub",
        "plane": "bureaucracy", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Keyless; 15-min warning refresh; JSON/XML/CSV; 10 U.S.C. 456/425 disclaimer. Notice to Mariners frozen at 11/2026 (archive 29/1999-11/2026); DNC ended Mar 2026 (S-57 ENC).",
        "license": "US government public data; 10 U.S.C. 456/425 disclaimer",
        "note": "Sea/air warning slot. Stub: no request. Keep the 10 U.S.C. 456/425 disclaimer and frozen Notices to Mariners note.",
        "join_keys": "polygon, valid_time",
        "required_env": "",
    },
    {
        "id": "faa_nms", "module": "Military Tests / Sea-Air Closures", "name": "FAA NOTAM Management System (NMS) API", "status": "stub",
        "plane": "bureaucracy", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "No published fee (confirm on signup); OAuth 2.0; AIXM 5.1/GeoJSON; N/R/C delta sync with 5-min overlap; not self-serve (request via NMS site / NOTAMS@faa.gov). USNS retired Apr 2026, FNS pending, ICAO late 2027/early 2028.",
        "license": "FAA terms; no published fee, confirm on signup",
        "note": "N/R/C NOTAM slot. Stub: no OAuth2 request. Fallbacks: OurAirports CSVs, AWC Data API, SkyLink Free.",
        "join_keys": "polygon, valid_time",
        "required_env": "FAA_NMS_CLIENT_ID, FAA_NMS_CLIENT_SECRET",
    },
    {
        "id": "ourairports", "module": "Military Tests / Sea-Air Closures", "name": "OurAirports CSVs (fallback)", "status": "stub",
        "plane": "movement", "automation": "free_download_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Free CSV downloads; public domain",
        "license": "Public domain",
        "note": "Airport reference fallback when FAA NMS is not available. Stub: no download.",
        "join_keys": "polygon, valid_time",
        "required_env": "",
    },
    {
        "id": "awc_data_api", "module": "Military Tests / Sea-Air Closures", "name": "Aviation Weather Center (AWC) Data API", "status": "stub",
        "plane": "movement", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Free aviation weather fallback API; verify current limits",
        "license": "US government public data; NOAA/NWS terms",
        "note": "Weather fallback for closure and wind context. Stub: no request.",
        "join_keys": "polygon, valid_time",
        "required_env": "",
    },
    {
        "id": "skylink_free", "module": "Military Tests / Sea-Air Closures", "name": "SkyLink Free", "status": "stub",
        "plane": "movement", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Free tier: 1,000 requests/month; non-commercial use",
        "license": "Non-commercial; verify SkyLink terms",
        "note": "Fallback slot only. Stub: no request. Non-commercial use only.",
        "join_keys": "polygon, valid_time",
        "required_env": "SKYLINK_API_KEY",
    },
    {
        "id": "eog_vnf_vbd", "module": "Military Tests / Sea-Air Closures", "name": "EOG VNF / VBD", "status": "stub",
        "plane": "movement", "automation": "excluded_paid_or_manual",
        "eligible_for_automation": False, "automated_polling": False,
        "manual_import": True, "paid_or_manual_only": True,
        "access": "Programmatic OpenID/OAuth2 restricted to paid subscribers since 2026-06-01 (nominal fee for non-commercial). Underlying VNF detections require a subscription (academic access available). Manual web downloads require a free verified EOG account; VBD historically lags 45 days on the free tier.",
        "license": "EOG subscription terms; not licensed here",
        "note": "Excluded from automated polling. Stub programmatic ingest; manual free-account import only. No scrape, purchase, or mock.",
        "join_keys": "polygon, valid_time",
        "required_env": "",
    },
    # D. Sanctions and shadow supply chains (bills-of-lading proxy)
    {
        "id": "trade_gov_csl", "module": "Sanctions / Shadow Supply Chains", "name": "Trade.gov Consolidated Screening List (CSL) API", "status": "stub",
        "plane": "ownership", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Free API; daily refresh at 5 AM ET; fuzzy-name scoring; CSV/TSV/JSON",
        "license": "US government public data; Trade.gov terms",
        "note": "Consolidated screening anchor for the evasion chain. Stub: no request.",
        "join_keys": "fuzzy_name",
        "required_env": "TRADE_GOV_CSL_API_KEY",
    },
    {
        "id": "uk_sanctions_list", "module": "Sanctions / Shadow Supply Chains", "name": "UK Sanctions List (UKSL)", "status": "stub",
        "plane": "ownership", "automation": "free_download_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "Free CSV/XML and other formats at sanctionslist.fcdo.gov.uk; sole UK source since 2026-01-28 (OFSI Consolidated List closed); key new rows on Unique ID",
        "license": "UK government terms; verify",
        "note": "Sole UK sanctions source. Key new rows on Unique ID. Stub: no download.",
        "join_keys": "fuzzy_name",
        "required_env": "",
    },
    {
        "id": "bis_50pct_rule", "module": "Sanctions / Shadow Supply Chains", "name": "BIS 50% Affiliates Rule", "status": "reference",
        "plane": "ownership", "automation": "rule_watch",
        "eligible_for_automation": False, "automated_polling": False,
        "access": "Suspended through 2027-01-10 (FR Doc. 2026-22793); rule watch only",
        "license": "US government rule notice; cite FR Doc. 2026-22793",
        "note": "No feed and no poll. Still run Part 2-4 graph ownership tracing while the rule is suspended.",
        "join_keys": "fuzzy_name, lei_imo",
        "required_env": "",
    },
    # E. Ground changes before news (HUMINT tip proxy)
    {
        "id": "ohsome_v2", "module": "Ground Changes Before News", "name": "HeiGIT ohsome 2.0", "status": "stub",
        "plane": "physics", "automation": "free_api_stub",
        "eligible_for_automation": True, "automated_polling": False,
        "access": "API v2 requires a free API key; collaborative higher quota for research/NGOs. v1/OSHDB shut down after 2026-11-30. ohsome-planet converts OSM history PBF to GeoParquet locally. OSM/ODbL attribution.",
        "license": "OSM data ODbL; ohsome API terms; attribute OpenStreetMap contributors and ODbL",
        "note": "OSM edit history slot. Verify edits against Part 1/4 Sentinel-1/2 or VNP46A2. Stub: no API call or local PBF conversion.",
        "join_keys": "h3_cell, changeset_ts",
        "required_env": "OHSOME_API_KEY",
    },
    # F. Tempo proxies (stub only)
    {
        "id": "google_popular_times", "module": "Tempo Proxies (Stub Only)", "name": "Google Popular Times / Busyness", "status": "stub",
        "plane": "movement", "automation": "excluded_paid_or_manual",
        "eligible_for_automation": False, "automated_polling": False,
        "manual_import": False, "paid_or_manual_only": True,
        "access": "Official Google Places API (New) has no Popular Times field. Third-party APIs charge per 1k lookups (e.g. Outscraper lists only the first 500 free).",
        "license": "Not licensed here; exclude",
        "note": "Excluded from automated polling. Stub only; no scrape, no paid lookup, and no mock.",
        "join_keys": "none (excluded)",
        "required_env": "",
    },
    {
        "id": "strava_heatmap", "module": "Tempo Proxies (Stub Only)", "name": "Strava Global Heatmap", "status": "stub",
        "plane": "movement", "automation": "excluded_paid_or_manual",
        "eligible_for_automation": False, "automated_polling": False,
        "manual_import": False, "paid_or_manual_only": True,
        "access": "Strava API does not expose the heatmap. Full-resolution tiles are manual/logged-in only (free account, rolling 12-month window updated monthly).",
        "license": "Not licensed here; exclude",
        "note": "Excluded from automated polling. Stub only; no logged-in tile scrape and no mock. Use SAM.gov sudden-solicitation bursts only for tempo.",
        "join_keys": "none (excluded)",
        "required_env": "",
    },
]

# 5 join patterns from the Part 5 specification.
PART5_JOIN_PATTERNS: list[dict[str, object]] = [
    {
        "id": "testbed",
        "name": "Testbed",
        "join_keys": ["geo_radius", "date_window", "mode_s_hex", "n_number"],
        "planes": ["bureaucracy", "movement"],
        "sources": ["fcc_els_eas", "sam_gov", "eu_ted_v3", "uk_find_a_tender", "faa_aircraft_registry", "adsb_lol"],
        "rule": "FCC ELS/EAS ↔ SAM/TED/FTS by geo_radius + date_window, and FAA Registry Mode S hex / N-number ↔ Part 4 adsb.lol.",
    },
    {
        "id": "facility_output",
        "name": "Facility output",
        "join_keys": ["lat_lon", "hour_day", "permit_id"],
        "planes": ["physics", "bureaucracy"],
        "sources": ["nasa_tempo", "sentinel_5p", "black_marble", "eia_v2", "epa_echo"],
        "rule": "TEMPO/S5P NO2 + VNP46A2 radiance + EIA-930 load at lat/lon + hour/day vs EPA ECHO permit ID.",
    },
    {
        "id": "closure_corridor",
        "name": "Closure corridor",
        "join_keys": ["polygon", "valid_time"],
        "planes": ["bureaucracy", "movement"],
        "sources": ["nga_msi", "faa_nms", "part2_ais", "part3_sar"],
        "rule": "NGA MSI warnings ∩ FAA NMS N/R/C NOTAMs ∩ Part 2 AIS/SAR dropouts on polygon + valid_time.",
    },
    {
        "id": "evasion_chain",
        "name": "Evasion chain",
        "join_keys": ["fuzzy_name", "lei_imo", "dark_ais_sar"],
        "planes": ["ownership", "movement"],
        "sources": ["trade_gov_csl", "uk_sanctions_list", "part2_ofac_opensanctions", "part2_4_registries"],
        "rule": "Fuzzy name (CSL + UKSL + OFAC/OpenSanctions) → LEI/IMO (Part 2/4 registries) → dark AIS/SAR match. Run graph ownership tracing while BIS 50% is suspended through 2027-01-10.",
    },
    {
        "id": "early_build",
        "name": "Early build",
        "join_keys": ["h3_cell", "changeset_ts"],
        "planes": ["physics", "bureaucracy"],
        "sources": ["ohsome_v2", "sentinel_1_2", "epa_echo", "sam_gov"],
        "rule": "H3_cell + changeset_ts (ohsome v2 / ohsome-planet) → Sentinel-1/2 delta → ECHO/SAM.gov award.",
    },
]

# 2026 changes and overrides carried into Part 5.
PART5_CHANGES_2026: list[dict[str, str]] = [
    {
        "id": "fpds_to_sam",
        "title": "FPDS.gov moved into SAM.gov on 2026-02-24",
        "detail": "FPDS.gov moved into SAM.gov on 2026-02-24 and is decommissioned. The FPDS ATOM feed is retiring for the SAM.gov Contract Awards API. Full SAM.gov access uses a free Login.gov account; USAspending.gov is the no-key fallback.",
    },
    {
        "id": "ohsome_v1_shutdown",
        "title": "ohsome v1 / OSHDB shut down after 2026-11-30",
        "detail": "HeiGIT ohsome v1/OSHDB shut down after 2026-11-30. ohsome 2.0 requires a free API key (collaborative higher quota for research/NGOs). ohsome-planet converts OSM history PBF to GeoParquet locally. Attribute OSM/ODbL.",
    },
    {
        "id": "uk_sanctions_source",
        "title": "UK Sanctions List is the sole UK source since 2026-01-28",
        "detail": "The UK Sanctions List is the sole UK source since 2026-01-28. The OFSI Consolidated List is closed. Key new UKSL rows on Unique ID. Free CSV/XML and other formats.",
    },
    {
        "id": "bis_50pct_suspended",
        "title": "BIS 50% Affiliates Rule suspended through 2027-01-10",
        "detail": "FR Doc. 2026-22793 suspends the rule through 2027-01-10. Still run Part 2-4 graph ownership tracing; rule watch only, no automated feed.",
    },
    {
        "id": "eog_and_tempo_exclusions",
        "title": "EOG programmatic access is paid; Google busyness and Strava heatmap are excluded",
        "detail": "Since 2026-06-01 EOG restricts programmatic OpenID/OAuth2 to paid subscribers; VNF detections need a subscription. Free-account manual import only, with VBD historically lagging 45 days. Google Popular Times is not in Places API (New); third-party APIs charge per 1k lookups (e.g. Outscraper lists only the first 500 free). Strava's API does not expose the heatmap. Keep all three out of automated polling.",
    },
    {
        "id": "faa_nms_and_nga_products",
        "title": "FAA NMS onboarding is not self-serve; NGA legacy products changed",
        "detail": "FAA NMS has no published fee (confirm on signup), uses OAuth 2.0, AIXM 5.1/GeoJSON, and N/R/C delta sync with a 5-minute overlap. USNS retired Apr 2026, FNS pending, ICAO late 2027/early 2028. NGA Notice to Mariners is frozen at 11/2026 (archive 29/1999-11/2026); DNC ended Mar 2026 (S-57 ENC).",
    },
]

ALLOWED_ENTITY_TYPES = ["facility", "vessel", "aircraft", "spectrum", "company", "infrastructure"]
FORBIDDEN_ENTITY_TYPES = ["private_individual", "person"]
VNP46_QUALITY_FLAGS = {
    0: "good",
    1: "not good (flag 1)",
    2: "solar zenith angle 102-108 deg",
    3: "eclipse",
    4: "aurora",
    5: "glint",
}
NOTAM_SUPPRESS_STATUSES = ["cancelled", "canceled", "replaced"]
KP_STORM_THRESHOLD = 5.0
