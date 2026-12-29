"""Part 3: missing verticals, hard-gap adapters, and provenance plumbing.

All Part 3 external feeds are registered here. Only the built-in snapshot
SHA-256 path is wired. Every other source is a stub, reference, empty schema
hook, or isolated private layer. No Part 3 stub invents telemetry.
"""

from __future__ import annotations

import os

PART3_STANDARD = "ICS 206-01"
MIN_RETENTION_DAYS = 365
SNAPSHOT_RETENTION_DAYS = int(os.getenv("SNAPSHOT_RETENTION_DAYS", "365"))
OPS_CACHE_TTL_SECONDS = int(os.getenv("OPS_CACHE_TTL_SECONDS", "3600"))
OPS_CACHE_SALT = os.getenv("LATTICE_CACHE_SALT", "lattice-local-cache")
TARGET_LOOKUP_PROXY = os.getenv("LATTICE_TARGET_PROXY", "").strip()
PRIVATE_LAYER_DIR = os.getenv("LATTICE_PRIVATE_LAYER_DIR", "data/private")
ARCHIVEBOX_URL = os.getenv("ARCHIVEBOX_URL", "").strip()
ARCHIVEBOX_API_KEY = os.getenv("ARCHIVEBOX_API_KEY", "").strip()
ENABLE_SOCIAL_STUBS = os.getenv("LATTICE_ENABLE_SOCIAL_STUBS", "0") == "1"
ER_MODEL_VERSION = "splink-4.0.17-duckdb/fs-priors-v1"
ER_EM_MODEL_VERSION = "splink-4.0.17-duckdb/em-v1"
ER_MATCH_THRESHOLD = 0.85
ER_LINK_THRESHOLD = 0.5
ER_MIN_PROFILES_FOR_EM = 50
ER_USE_EM = os.getenv("LATTICE_ER_EM", "0") == "1"

# Status values used by the Part 3 register:
#   wired      built-in path exists and runs
#   stub       adapter interface exists; disabled by default and returns no data
#   reference  documented target; no adapter code path
#   hooks      empty schema hooks only; no telemetry
#   private    user-supplied isolated layer; not public telemetry
PART3_SOURCES: list[dict[str, str]] = [
    # SOCMINT, messaging, dark web, defensible capture
    {"id": "snapshot_sha256", "module": "SOCMINT / Capture", "name": "Snapshot + SHA-256 (built-in)", "status": "wired", "access": "POST /api/snapshots: URL or supplied text, 5 MB cap", "license": "MIT (built-in); no SingleFile or ArchiveBox binary bundled", "note": "SingleFile-style hash-on-ingest is built in. External ArchiveBox and SingleFile capture adapters are optional stubs."},
    {"id": "bluesky_atproto", "module": "SOCMINT / Messaging", "name": "Bluesky AT Protocol", "status": "stub", "access": "Free, no key; public reads/firehose. Write quotas: 5,000 points/hr, 35,000/day (not used)", "license": "AT Protocol public data; verify current platform terms", "note": "Optional TOS-compliant read-only connector stub; disabled by default. No firehose is opened."},
    {"id": "telegram", "module": "SOCMINT / Messaging", "name": "Telegram", "status": "stub", "access": "Verify current tier/access per platform; API credential required", "license": "Platform terms; no scraping", "note": "Optional connector stub only. No channel collection by default."},
    {"id": "mastodon", "module": "SOCMINT / Messaging", "name": "Mastodon", "status": "stub", "access": "Per-instance public API; verify current tier/access and instance rules", "license": "Instance terms; no scraping", "note": "Optional connector stub. Fediverse data is not uniform across instances."},
    {"id": "discord", "module": "SOCMINT / Messaging", "name": "Discord", "status": "stub", "access": "Bot token and permitted server access required; verify current tier/access", "license": "Discord terms; no scraping", "note": "Optional connector stub only. No bot or token is configured."},
    {"id": "tiktok", "module": "SOCMINT / Messaging", "name": "TikTok", "status": "stub", "access": "Research API eligibility required; verify current tier/access", "license": "TikTok research terms", "note": "Optional connector stub only. No public scrape path."},
    {"id": "x_platform", "module": "SOCMINT / Messaging", "name": "X", "status": "stub", "access": "Paid API tier or approved research access required; verify current tier/access", "license": "X API terms", "note": "Optional connector stub only. No credentialed request is made."},
    {"id": "ransomware_live", "module": "SOCMINT / Leaks", "name": "ransomware.live API PRO", "status": "stub", "access": "Free API key; 500k calls/mo; TAXII 2.1 / STIX 2.1. Skip legacy v1 (1 req/min)", "license": "Provider terms; cite ransomware.live", "note": "No key configured. Legacy v1 is not used. Stub returns no victims."},
    {"id": "ransomlook", "module": "SOCMINT / Leaks", "name": "RansomLook", "status": "reference", "access": "ransomlook.io; verify current terms and cadence", "license": "Provider terms; cite", "note": "Groups, markets, and torrents. Reference only; not polled."},
    {"id": "archivebox", "module": "SOCMINT / Capture", "name": "ArchiveBox", "status": "stub", "access": "Self-hosted; HTML/SingleFile/PDF/PNG/WARC/SQLite, REST/webhooks, optional TLSNotary", "license": "ArchiveBox open source; check terms", "note": "Adapter stub. Set ARCHIVEBOX_URL to enable later. Export must strip cookies and tokens."},
    {"id": "singlefile_ext", "module": "SOCMINT / Capture", "name": "SingleFile (self-contained HTML)", "status": "reference", "access": "Browser extension or CLI; no binary bundled", "license": "SingleFile open source", "note": "Use POST /api/snapshots for a hashed single-file-style capture. No SingleFile binary is bundled."},
    # Legal, litigation, regulatory
    {"id": "courtlistener", "module": "Legal / Courts", "name": "CourtListener REST API v4.7", "status": "stub", "access": "Free auth; default 5/min, 50/hr, 125/day (since 2026-05-07); federal dockets/RECAP; aggressive cache mandatory", "license": "CourtListener / Free Law Project terms; cite", "note": "No token configured. Cached client required before any call. Official MCP is not bundled."},
    {"id": "courtlistener_mcp", "module": "Legal / Courts", "name": "CourtListener official MCP", "status": "reference", "access": "mcp.courtlistener.com", "license": "Free Law Project terms", "note": "Reference for analyst workflow. Not wired."},
    {"id": "legiscan", "module": "Legal / Legislation", "name": "LegiScan Public API", "status": "stub", "access": "API key; 10,000 queries/mo advertised on live site; verify cap on registration", "license": "LegiScan terms", "note": "No key configured. Cap must be confirmed on registration."},
    {"id": "govinfo", "module": "Legal / Legislation", "name": "govinfo", "status": "stub", "access": "api.data.gov key; GPO MCP preview launched 2026-01-22", "license": "US government public data", "note": "No key configured. GPO MCP is a reference target."},
    {"id": "ecfr", "module": "Legal / Regulations", "name": "eCFR API", "status": "reference", "access": "Keyless; /api/admin/v1/, /api/search/v1/, /api/versioner/v1/", "license": "US government public data", "note": "Keyless reference API. Not polled in v0.3; adapter stub is defined."},
    # MEDINT / BIOINT
    {"id": "promed", "module": "MEDINT / BIOINT", "name": "ProMED", "status": "stub", "access": "Freemium $0/mo personal; Standard $10/mo; Pro $1,000/yr", "license": "ProMED terms; paid tiers may restrict redistribution", "note": "No subscription. Stub returns no alerts."},
    {"id": "cdc_nwss", "module": "MEDINT / BIOINT", "name": "CDC NWSS wastewater", "status": "reference", "access": "data.cdc.gov API; updated weekly Friday; flu A, COVID-19, RSV, measles, H5, monkeypox", "license": "US government public data", "note": "Reference only; not polled."},
    {"id": "who_don", "module": "MEDINT / BIOINT", "name": "WHO Disease Outbreak News", "status": "reference", "access": "REST: GET /api/news/diseaseoutbreaknews; GET /api/hubs/diseaseoutbreaknews", "license": "WHO terms; cite", "note": "Reference only; no live poll in v0.3."},
    # Economic, grid, hydro, supply chain
    {"id": "eia_v2", "module": "Economic / Grid", "name": "EIA API v2", "status": "stub", "access": "Free key; v2.1.14; length <= 5000; bulk zips keyless 2x/day", "license": "US government public data", "note": "No key configured. Bulk zip path is reference only."},
    {"id": "gridstatus", "module": "Economic / Grid", "name": "gridstatus / gridstatus.io", "status": "stub", "access": "gridstatus Python library; gridstatus.io API & MCP (ISOs, outages, nodal prices)", "license": "Library open source; API per provider", "note": "Optional library/API adapter stub. Not installed or polled."},
    {"id": "lbnl_queued_up", "module": "Economic / Grid", "name": "LBNL Queued Up 2026", "status": "reference", "access": "Static report; CC BY 4.0; 7 ISOs/RTOs + 50 utilities, ~98% US capacity", "license": "CC BY 4.0; cite LBNL", "note": "Reference dataset for interconnection queues. Not downloaded."},
    {"id": "usgs_wdfn", "module": "Economic / Hydro", "name": "USGS WDFN APIs v1", "status": "stub", "access": "Keyless /continuous, /daily, /peaks; dataretrieval Python; migrate off legacy WaterServices before Winter 2027 decommission", "license": "US government public data", "note": "Adapter stub. No gauge is polled."},
    {"id": "usace_cwms", "module": "Economic / Hydro", "name": "USACE CWMS Data API", "status": "stub", "access": "cwms-data.usace.army.mil; keyless read", "license": "US government public data", "note": "Adapter stub. No water-control data is polled."},
    {"id": "usace_lpms", "module": "Economic / Hydro", "name": "USACE Corps Locks / LPMS", "status": "reference", "access": "ndc.ops.usace.army.mil ORDS; 15-min lock status/queues, 30-min river map, monthly tonnage; non-public LOMA requires FOIA", "license": "US government public data; LOMA restricted", "note": "Reference only. Do not bypass FOIA for LOMA."},
    {"id": "un_comtrade", "module": "Economic / Trade", "name": "UN Comtrade", "status": "stub", "access": "comtradeapi.un.org/public/v1 keyless preview: 500 rows; free registered account up to 100k rows/call", "license": "UN terms; cite", "note": "Adapter stub. No trade query is sent."},
    {"id": "census_trade", "module": "Economic / Trade", "name": "US Census International Trade API", "status": "stub", "access": "API key required; monthly 2010-present", "license": "US government public data", "note": "No key configured. Adapter stub returns no records."},
    # Unstructured media and forensics
    {"id": "ocr_pipeline", "module": "Forensics / Media", "name": "OCR pipeline (non-Latin scripts)", "status": "stub", "access": "Local pipeline slot; no engine bundled", "license": "Per engine chosen later", "note": "Stub only. No OCR is executed."},
    {"id": "asr_pipeline", "module": "Forensics / Media", "name": "ASR transcription", "status": "stub", "access": "Local pipeline slot; no model bundled", "license": "Per model chosen later", "note": "Stub only. No audio is transcribed."},
    {"id": "exif_extractor", "module": "Forensics / Media", "name": "EXIF extraction", "status": "stub", "access": "Local metadata parser slot", "license": "Built-in later", "note": "Stub only. Uploaded media is not parsed."},
    {"id": "perceptual_hash", "module": "Forensics / Media", "name": "Perceptual hashing / reverse image search", "status": "stub", "access": "Local hash slot; reverse search requires a provider", "license": "Per provider", "note": "Stub only. No image hash or reverse search is run."},
    {"id": "deepfake_checks", "module": "Forensics / Media", "name": "Deepfake checks", "status": "stub", "access": "No detector bundled; provider terms apply", "license": "Per provider", "note": "Stub only. A detector result is not proof of authenticity."},
    {"id": "c2patool", "module": "Forensics / Provenance", "name": "C2PA / c2patool", "status": "stub", "access": "c2patool CLI slot. Validate Trust List + CRL/OCSP + full cert chain; Interim Trust List frozen 2026-01-01", "license": "C2PA specification; check tool licence", "note": "Stub only. Self-signed manifests can be forged. C2PA is provenance, not proof of truth."},
    # Hard-gap legal proxies
    {"id": "fcc_uls", "module": "Hard-gap proxy / RF", "name": "FCC ULS bulk downloads", "status": "stub", "access": "Keyless bulk; weekly full + daily delta: licenses, call signs, frequencies, locations", "license": "US government public data", "note": "Adapter stub for the restricted ELINT/FISINT proxy. No bulk file is downloaded."},
    {"id": "satnogs_db", "module": "Hard-gap proxy / RF", "name": "SatNOGS DB", "status": "reference", "access": "API token (see Part 2 register)", "license": "Open; check per dataset", "note": "Part 2 Space proxy for RF observations. Not polled."},
    {"id": "gpsjam_h3_method", "module": "Hard-gap proxy / RF", "name": "gpsjam H3 method", "status": "reference", "access": "No ADS-B connector in v0.3", "license": "Method reference only", "note": "Part 2 method reference. GNSS interference is a gate input, not a live feed."},
    {"id": "umbra_open", "module": "Hard-gap proxy / Imagery", "name": "Umbra Open Data", "status": "reference", "access": "AWS open bucket; SAR to 25 cm", "license": "CC BY 4.0", "note": "Part 2 open SAR proxy. No scene is fetched."},
    {"id": "wyvern_open", "module": "Hard-gap proxy / Imagery", "name": "Wyvern Open Data", "status": "reference", "access": "Sample scenes; 5.3 m, 110+ bands", "license": "CC BY 4.0", "note": "Part 2 hyperspectral proxy. No scene is fetched."},
    {"id": "licensed_webcam_commercial", "module": "Hard-gap proxy / Imagery", "name": "Licensed webcam / commercial imagery slot", "status": "stub", "access": "Optional paid adapter slot", "license": "Commercial licence required", "note": "Non-free placeholder. No commercial feed is called or mocked."},
    {"id": "uspto_odp", "module": "Hard-gap proxy / TECHINT", "name": "USPTO Open Data Portal", "status": "stub", "access": "Free USPTO.gov account + required profile fields", "license": "US government public data", "note": "Adapter stub for physical TECHINT proxy. USPTO Open Data Portal only; PatentsView API shut down 2026-03-20 and is skipped. No patent query is sent."},
    {"id": "cisa_kev", "module": "Hard-gap proxy / TECHINT", "name": "CISA KEV JSON feed", "status": "reference", "access": "Keyless JSON; CC0 1.0", "license": "CC0 1.0", "note": "Cyber-to-physical proxy. Not polled in v0.3; adapter stub returns no CVEs."},
    {"id": "nvd_cve", "module": "Hard-gap proxy / TECHINT", "name": "NIST NVD CVE API 2.0", "status": "stub", "access": "Keyless 5 req/30 s; key 50 req/30 s; max 120-day window; cache required", "license": "US government public data; NVD terms", "note": "Adapter stub. Must parse both CPE and CNA affected blocks before enabling. No request is made."},
    {"id": "paid_cai_hooks", "module": "Hard-gap / Paid CAI", "name": "Paid CAI schema hooks", "status": "hooks", "access": "Empty hooks: ad-tech location, dark-web stealer dumps, credit graphs, bills of lading", "license": "Paid; not licensed here", "note": "Empty schema only. Never invent substitute telemetry for paid collection."},
    {"id": "private_layer", "module": "Hard-gap / Friendly tracks", "name": "User-supplied private CSV/GeoJSON", "status": "private", "access": "Local file under data/private/ (gitignored); isolated layer", "license": "User-supplied; user is responsible for handling", "note": "Isolated from public feeds and events. Classified weapon specs are refused."},
]

PART3_STATUS_VALUES = ["wired", "stub", "reference", "hooks", "private"]

# Hard-gap adapters. Each maps a unavailable or non-free collection gap to legal
# open proxies. Stubs never generate telemetry.
HARD_GAP_ADAPTERS: list[dict[str, object]] = [
    {
        "adapter_id": "clandestine_humint",
        "name": "Clandestine HUMINT",
        "availability": "non-free / unavailable",
        "reason": "No clandestine collection exists here. Use legal open proxies only.",
        "open_proxies": ["courtlistener", "think_tank_briefs", "structured_debrief_notes", "public_testimony"],
        "proxy_notes": {
            "courtlistener": "CourtListener dockets and RECAP filings (stub, free auth).",
            "think_tank_briefs": "Public think-tank briefs (reference).",
            "structured_debrief_notes": "Analyst-entered debrief notes with ICS 206-01 fields.",
            "public_testimony": "Public testimony and hearing records (reference).",
        },
        "schema_fields": ["entity_id", "claim_id", "statement", "src_descriptor", "bias_note"],
    },
    {
        "adapter_id": "restricted_sigint_elint_fisint",
        "name": "Restricted SIGINT / ELINT / FISINT",
        "availability": "restricted / unavailable",
        "reason": "No intercept, classified sensor, or restricted spectrum feed is accepted.",
        "open_proxies": ["fcc_uls", "satnogs_db", "gpsjam_h3_method"],
        "proxy_notes": {
            "fcc_uls": "FCC ULS bulk licences, call signs, frequencies, locations (stub, keyless).",
            "satnogs_db": "Part 2 SatNOGS RF observations (reference).",
            "gpsjam_h3_method": "Part 2 GNSS interference method reference (no live feed).",
        },
        "schema_fields": ["licensee", "callsign", "frequency_hz", "location", "valid_from"],
    },
    {
        "adapter_id": "persistent_submeter_imagery_fmv",
        "name": "Persistent sub-meter imagery / FMV",
        "availability": "paid / unavailable",
        "reason": "No persistent sub-meter or full-motion video feed. Use open drops or an optional licensed slot.",
        "open_proxies": ["umbra_open", "wyvern_open", "licensed_webcam_commercial"],
        "proxy_notes": {
            "umbra_open": "Part 2 Umbra open SAR drops (CC BY 4.0).",
            "wyvern_open": "Part 2 Wyvern hyperspectral sample data (CC BY 4.0).",
            "licensed_webcam_commercial": "Optional paid webcam / commercial imagery adapter slot (stub).",
        },
        "schema_fields": ["scene_id", "sensor", "captured_at", "license", "geometry"],
    },
    {
        "adapter_id": "physical_techint",
        "name": "Physical TECHINT",
        "availability": "unavailable",
        "reason": "No physical collection. Use public technical and vulnerability proxies.",
        "open_proxies": ["uspto_odp", "cisa_kev", "nvd_cve"],
        "proxy_notes": {
            "uspto_odp": "USPTO Open Data Portal, free account + required profile fields (stub).",
            "cisa_kev": "CISA KEV JSON feed, CC0 1.0 (reference).",
            "nvd_cve": "NIST NVD CVE API 2.0, keyless quota, 120-day window, cache required (stub).",
        },
        "schema_fields": ["cve_id", "vendor", "product", "version", "cpe", "cna_affected"],
    },
    {
        "adapter_id": "paid_cai",
        "name": "Paid CAI (ad-tech location, stealer dumps, credit, bills of lading)",
        "availability": "paid / unavailable",
        "reason": "No paid collection and no substitute telemetry. Hooks stay empty.",
        "open_proxies": [],
        "proxy_notes": {},
        "schema_fields": ["hook_type", "entity_id", "observed_at", "vendor", "licence"],
        "schema_hooks": {
            "adtech_location": {"records": [], "note": "No ad-tech location data is collected or simulated."},
            "darkweb_stealer_dumps": {"records": [], "note": "No stealer-log data is collected or simulated."},
            "credit_graphs": {"records": [], "note": "No credit-graph data is collected or simulated."},
            "bills_of_lading": {"records": [], "note": "Public trade aggregates are a separate proxy; no paid bill-of-lading data."},
        },
    },
    {
        "adapter_id": "friendly_tracks_classified_specs",
        "name": "Friendly tracks / classified weapon specs",
        "availability": "private / refused if classified",
        "reason": "User-supplied private layer only. Classified specifications are refused and never accepted.",
        "open_proxies": [],
        "proxy_notes": {},
        "schema_fields": ["layer_id", "feature_type", "coordinates", "source_label"],
        "isolation": "Isolated private layer under data/private/. Never mixed into public events, feeds, or alerts.",
    },
]
