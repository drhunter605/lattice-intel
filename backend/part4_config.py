"""Part 4: final free additions and 2026 overrides on the shared spine.

Every Part 4 external source is a stub or reference row. No paid, proprietary,
or classified source is accepted, and no source returns invented records.
"""

from __future__ import annotations

PART4_VERSION = "v0.4"
PART4_STANDARD = "Pt 4 / 2026 overrides on shared spine"

# Part 4 source register. `stub` = adapter exists, disabled, returns no records.
# `reference` = already registered in Part 1/2/3 and reused here as a target.
PART4_SOURCES: list[dict[str, str]] = [
    # Threat intel platforms and IOC feeds
    {
        "id": "misp", "module": "Threat Intel / Platforms", "name": "MISP", "status": "stub",
        "access": "AGPLv3, v2.5; self-hosted; API key; ingest free IOC feeds (CIRCL, abuse.ch, CISA KEV, OTX)",
        "license": "AGPLv3",
        "note": "Reuse MISP as the IOC graph. OpenCTI pulls events through the native MISP connector. Stub: no MISP server is contacted.",
        "spine": "entities, links, claims, ACH queue",
        "required_env": "MISP_URL, MISP_API_KEY",
    },
    {
        "id": "opencti", "module": "Threat Intel / Platforms", "name": "OpenCTI", "status": "stub",
        "access": "Apache 2.0; native MISP connector; STIX 2.1 GraphQL graph",
        "license": "Apache 2.0",
        "note": "Reuse OpenCTI for actors, campaigns, and TTPs. Do not rebuild the core IOC graph or GraphQL client. Stub: no OpenCTI server is contacted.",
        "spine": "entities, links, claims, ER, ACH queue",
        "required_env": "OPENCTI_URL, OPENCTI_TOKEN",
    },
    {
        "id": "circl", "module": "Threat Intel / IOC Feeds", "name": "CIRCL IOC feeds", "status": "stub",
        "access": "Free feeds ingested through MISP feed integration; verify current feed list and terms",
        "license": "CIRCL terms; verify per feed",
        "note": "Ingest via MISP, not a custom crawler. No request is sent.",
        "spine": "claims, provenance",
        "required_env": "MISP_URL, MISP_API_KEY",
    },
    {
        "id": "abusech_ioc", "module": "Threat Intel / IOC Feeds", "name": "abuse.ch IOC feeds (URLhaus, ThreatFox)", "status": "reference",
        "access": "Free Auth-Key; URLhaus no faster than every 5 min; ingest via MISP",
        "license": "abuse.ch terms",
        "note": "Reuses the Part 2 register row `abusech` (reference). MISP feed source, not a new crawler.",
        "spine": "claims, provenance",
        "required_env": "MISP_URL, MISP_API_KEY",
    },
    {
        "id": "cisa_kev", "module": "Threat Intel / IOC Feeds", "name": "CISA KEV JSON feed", "status": "reference",
        "access": "Keyless JSON; CC0 1.0; ingest via MISP",
        "license": "CC0 1.0",
        "note": "Reuses the Part 3 register row `cisa_kev` (reference). Free IOC feed for MISP; not polled directly here.",
        "spine": "claims, provenance",
        "required_env": "MISP_URL, MISP_API_KEY",
    },
    {
        "id": "otx", "module": "Threat Intel / IOC Feeds", "name": "AlienVault OTX", "status": "stub",
        "access": "Free account/API key; pulses; verify current tier and terms",
        "license": "OTX terms; verify",
        "note": "Optional MISP feed source. No pulse query is sent.",
        "spine": "claims, provenance",
        "required_env": "OTX_API_KEY",
    },
    # Document / leak cross-reference
    {
        "id": "openaleph", "module": "Document / Leak", "name": "OpenAleph (DARC fork)", "status": "stub",
        "access": "Self-hosted open-source FollowTheMoney-compatible vault; OCR/index scanned PDFs and spreadsheets; auto cross-ref names, phones, tax IDs",
        "license": "OpenAleph open source (DARC fork); verify dataset terms",
        "note": "Reuse the vault instead of rebuilding a leak search engine. Stub: no vault is queried and no leak corpus is bundled.",
        "spine": "entities, links, claims, ER, provenance, ACH queue",
        "required_env": "OPENALEPH_URL, OPENALEPH_API_KEY",
    },
    {
        "id": "aleph_pro", "module": "Document / Leak", "name": "OCCRP Aleph Pro", "status": "stub",
        "access": "OCCRP Aleph Pro deployment/account; FollowTheMoney-compatible vault; verify access terms",
        "license": "OCCRP Aleph Pro terms; verify",
        "note": "Optional managed Aleph alternative. Stub: no account, no query, no records.",
        "spine": "entities, links, claims, ER, provenance, ACH queue",
        "required_env": "ALEPH_PRO_URL, ALEPH_PRO_API_KEY",
    },
    # Global energy and industrial utilization
    {
        "id": "gem_gipt", "module": "Global Energy / Industrial", "name": "Global Energy Monitor - GIPT (Sept 2026)", "status": "stub",
        "access": "Global Integrated Power Tracker (Sept 2026 release); 31,000+ assets",
        "license": "Global Energy Monitor terms; cite GEM; verify current licence",
        "note": "Reuse GEM for power assets instead of rebuilding an asset inventory. Stub: no download.",
        "spine": "entities, links, claims",
        "required_env": "GEM_DATA_URL, GEM_API_KEY",
    },
    {
        "id": "gem_ownership", "module": "Global Energy / Industrial", "name": "Global Energy Monitor - Ownership Tracker (Nov 2026)", "status": "stub",
        "access": "Ownership Tracker (Nov 2026); 27,000+ entities with PermID, LEI, and ownership trees",
        "license": "Global Energy Monitor terms; cite GEM; verify current licence",
        "note": "Ownership trees map to FollowTheMoney links and Splink ER profiles when enabled. Stub: no download.",
        "spine": "entities, links, ER",
        "required_env": "GEM_DATA_URL, GEM_API_KEY",
    },
    {
        "id": "climate_trace", "module": "Global Energy / Industrial", "name": "Climate TRACE v5.14.0", "status": "stub",
        "access": "Monthly satellite-backed emissions; 901M assets, 11,575 power plants; beta API - keep volume low",
        "license": "Climate TRACE terms; cite Climate TRACE; verify current licence",
        "note": "Plant-activity proxy when filings lag. Stub: no beta API call; no bulk download.",
        "spine": "claims, provenance",
        "required_env": "CLIMATE_TRACE_API_KEY",
    },
    # Non-US corporate / UBO
    {
        "id": "companies_house_uk", "module": "Non-US Corporate / UBO", "name": "UK Companies House API", "status": "stub",
        "access": "Free API key; officers, PSC filings; OGL v3.0",
        "license": "Open Government Licence v3.0",
        "note": "UK officers and persons with significant control for non-US UBO resolution. Stub: no API key, no query.",
        "spine": "entities, links, ER, claims",
        "required_env": "COMPANIES_HOUSE_API_KEY",
    },
    {
        "id": "canada_bods", "module": "Non-US Corporate / UBO", "name": "Canada BODS", "status": "stub",
        "access": "Federal beneficial-ownership register; verify current access and format",
        "license": "Open Government Licence - Canada; verify",
        "note": "Federal beneficial-ownership register for non-US UBO resolution. Stub: no query.",
        "spine": "entities, links, ER, claims",
        "required_env": "CANADA_BODS_URL",
    },
    # R&D / TECHINT
    {
        "id": "openalex", "module": "R&D / TECHINT", "name": "OpenAlex", "status": "stub",
        "access": "Free API; polite pool with contact e-mail; CC0 metadata",
        "license": "CC0",
        "note": "R&D TECHINT lead source. Stub: no API call.",
        "spine": "claims, provenance",
        "required_env": "OPENALEX_MAILTO",
    },
    {
        "id": "crossref", "module": "R&D / TECHINT", "name": "Crossref", "status": "stub",
        "access": "Free REST API; polite pool with contact e-mail; verify current limits",
        "license": "Crossref metadata terms; verify",
        "note": "Scholarly metadata for R&D leads. Stub: no request.",
        "spine": "claims, provenance",
        "required_env": "CROSSREF_MAILTO",
    },
    {
        "id": "semantic_scholar", "module": "R&D / TECHINT", "name": "Semantic Scholar", "status": "stub",
        "access": "Free API; free key advised to avoid HTTP 429s; verify current limits",
        "license": "Semantic Scholar terms; verify",
        "note": "Optional R&D lead enrichment. Stub: no request.",
        "spine": "claims, provenance",
        "required_env": "SEMANTIC_SCHOLAR_API_KEY",
    },
    {
        "id": "arxiv", "module": "R&D / TECHINT", "name": "arXiv", "status": "stub",
        "access": "Keyless API; verify current rate limits",
        "license": "arXiv terms; metadata per paper licence",
        "note": "Preprint R&D lead source. Stub: no request.",
        "spine": "claims, provenance",
        "required_env": "",
    },
    # Biotech / MEDINT
    {
        "id": "clinicaltrials_v2", "module": "Biotech / MEDINT", "name": "ClinicalTrials.gov v2 API", "status": "stub",
        "access": "Keyless API; 480k+ studies",
        "license": "US government public data",
        "note": "Biotech MEDINT baseline. Stub: no study query.",
        "spine": "claims, provenance",
        "required_env": "",
    },
    {
        "id": "pubmed", "module": "Biotech / MEDINT", "name": "PubMed", "status": "stub",
        "access": "37M papers; free NCBI API key advised for higher limits",
        "license": "NLM terms; verify",
        "note": "Biomedical literature baseline. Stub: no E-utilities request.",
        "spine": "claims, provenance",
        "required_env": "NCBI_API_KEY",
    },
    {
        "id": "openfda", "module": "Biotech / MEDINT", "name": "openFDA", "status": "stub",
        "access": "Keyless API; verify current limits",
        "license": "US government public data",
        "note": "Regulatory and product baseline. Stub: no request.",
        "spine": "claims, provenance",
        "required_env": "",
    },
    # Macro / humanitarian
    {
        "id": "world_bank", "module": "Macro / Humanitarian", "name": "World Bank Open Data", "status": "stub",
        "access": "Keyless API; 16,000+ series",
        "license": "World Bank terms; cite",
        "note": "Macro baseline. Stub: no indicator query.",
        "spine": "claims, provenance",
        "required_env": "",
    },
    {
        "id": "hdx_hapi", "module": "Macro / Humanitarian", "name": "HDX HAPI", "status": "stub",
        "access": "Free API; app identifier required; verify current limits",
        "license": "HDX terms; cite",
        "note": "Humanitarian baseline. Stub: no request.",
        "spine": "claims, provenance",
        "required_env": "HDX_HAPI_APP_IDENTIFIER",
    },
    {
        "id": "reliefweb", "module": "Macro / Humanitarian", "name": "ReliefWeb", "status": "stub",
        "access": "Free API; appname required; IDP, refugee, food-security baselines",
        "license": "ReliefWeb terms; cite",
        "note": "Humanitarian and displacement baseline. Stub: no request.",
        "spine": "claims, provenance",
        "required_env": "RELIEFWEB_APPNAME",
    },
    # Network exposure
    {
        "id": "shodan_internetdb", "module": "Network Exposure", "name": "Shodan InternetDB", "status": "stub",
        "access": "Keyless API; open ports and CVEs for an IP; verify current terms",
        "license": "Shodan terms; verify",
        "note": "Network exposure cue. Stub: no IP lookup; target lookups require query OPSEC routing.",
        "spine": "claims, provenance",
        "required_env": "",
    },
    {
        "id": "greynoise", "module": "Network Exposure", "name": "GreyNoise", "status": "stub",
        "access": "Community/API access; verify current free tier and key",
        "license": "GreyNoise terms; verify",
        "note": "Scan-noise context. Stub: no request.",
        "spine": "claims, provenance",
        "required_env": "GREYNOISE_API_KEY",
    },
    {
        "id": "crtsh", "module": "Network Exposure", "name": "crt.sh", "status": "stub",
        "access": "Keyless certificate transparency log search; verify current limits",
        "license": "crt.sh terms; verify",
        "note": "Certificate and subdomain exposure cue. Stub: no request.",
        "spine": "claims, provenance",
        "required_env": "",
    },
    {
        "id": "ripestat", "module": "Network Exposure", "name": "RIPEstat", "status": "stub",
        "access": "Keyless data API; verify current limits",
        "license": "RIPE NCC terms; cite",
        "note": "Routing and registry context. Stub: no request.",
        "spine": "claims, provenance",
        "required_env": "",
    },
    {
        "id": "ripe_ris", "module": "Network Exposure", "name": "RIPE RIS", "status": "stub",
        "access": "Keyless dumps and API; passive DNS history, BGP route leaks",
        "license": "RIPE NCC terms; cite",
        "note": "BGP route-leak and passive-DNS history. Stub: no dump or collector; RIPE Atlas v1 is not used.",
        "spine": "claims, provenance",
        "required_env": "",
    },
    # Cloud EO
    {
        "id": "planetary_computer", "module": "Cloud EO", "name": "Microsoft Planetary Computer (STAC + NASA HLS v2.0)", "status": "stub",
        "access": "STAC + NASA HLS v2.0 harmonized Landsat/Sentinel-2 COGs; data free; Azure compute paid only if used",
        "license": "Microsoft Planetary Computer terms; HLS open data; Azure compute paid only if used",
        "note": "STAC/COG slot for cloud EO. No STAC query, COG fetch, or Azure compute is used in v0.4.",
        "spine": "claims, provenance",
        "required_env": "PC_SDK_SUBSCRIPTION_KEY",
    },
    # Override / Air ADS-B providers (adsb.lol is updated in Part 1 register)
    {
        "id": "opensky", "module": "Override / Air ADS-B", "name": "OpenSky Network", "status": "stub",
        "access": "400 anonymous / 4,000 registered / 8,000 feeder credits per day; non-commercial",
        "license": "Non-commercial; verify OpenSky terms",
        "note": "2026 ADS-B override. Stub: no request. Sensitive lookups need query OPSEC routing.",
        "spine": "claims, provenance, anti-spoofing",
        "required_env": "OPENSKY_USERNAME, OPENSKY_PASSWORD",
    },
    {
        "id": "adsb_fi", "module": "Override / Air ADS-B", "name": "adsb.fi", "status": "stub",
        "access": "1 request/sec; personal non-commercial use",
        "license": "Personal, non-commercial; verify terms",
        "note": "2026 ADS-B override. Stub: no request.",
        "spine": "claims, provenance, anti-spoofing",
        "required_env": "",
    },
    {
        "id": "avioadsb", "module": "Override / Air ADS-B", "name": "AvioADSB", "status": "stub",
        "access": "100 requests/day anonymous; 10,000/month contributor; adds ACARS/VDL2/HFDL/SATCOM/ADS-C datalinks",
        "license": "AvioADSB terms; verify",
        "note": "2026 ADS-B override. Stub: no request; datalink text is not collected.",
        "spine": "claims, provenance, anti-spoofing",
        "required_env": "AVIOADSB_API_KEY",
    },
]

# Reused open-source platforms. Reuse before a custom rebuild.
OSS_PLATFORMS: list[dict[str, object]] = [
    {
        "platform_id": "misp",
        "name": "MISP",
        "version": "v2.5",
        "license": "AGPLv3",
        "availability": "self-hosted open source; free",
        "native_integration": "Ingest free IOC feeds (CIRCL, abuse.ch, CISA KEV, OTX) in MISP; pair with OpenCTI through the native MISP connector.",
        "reuse_rule": "Do not rebuild the core IOC graph. Keep MISP as the IOC store and feed source.",
        "schema_fields": ["event_id", "attribute_type", "value", "category", "to_ids", "confidence", "published_at"],
        "schema_mapping": [
            {"from": "MISP Event / Attribute", "to": "STIX 2.1 Indicator / Observable", "owner": "OpenCTI native MISP connector"},
            {"from": "MISP Galaxy / Tag", "to": "STIX 2.1 Threat Actor / Campaign / TTP", "owner": "OpenCTI native MISP connector"},
        ],
        "spine_targets": ["Claims + provenance", "ACH queue", "Splink ER"],
        "required_env": ["MISP_URL", "MISP_API_KEY"],
        "source_ids": ["misp", "circl", "abusech_ioc", "cisa_kev", "otx"],
        "note": "Stub only. No MISP server is contacted; no events, attributes, or IOCs are created.",
    },
    {
        "platform_id": "opencti",
        "name": "OpenCTI",
        "version": "current (Apache 2.0)",
        "license": "Apache 2.0",
        "availability": "self-hosted open source; free",
        "native_integration": "Connect MISP with the native MISP connector; expose the STIX 2.1 GraphQL graph of actors, campaigns, and TTPs to analysts.",
        "reuse_rule": "Reuse the native connector and STIX 2.1 GraphQL graph. Do not build a custom IOC graph, STIX parser, or GraphQL client here.",
        "schema_fields": ["stix_id", "type", "name", "relationship_type", "confidence", "valid_from", "external_references"],
        "schema_mapping": [
            {"from": "STIX 2.1 Threat Actor / Campaign / TTP", "to": "Part 2 entities + links", "owner": "future native connector export"},
            {"from": "STIX 2.1 Indicator / Sightings", "to": "Part 3 claims + provenance", "owner": "future native connector export"},
        ],
        "spine_targets": ["Splink ER", "Claims + provenance", "ACH queue"],
        "required_env": ["OPENCTI_URL", "OPENCTI_TOKEN", "OPENCTI_MISP_CONNECTOR_ID"],
        "source_ids": ["opencti", "misp"],
        "note": "Stub only. No GraphQL query and no connector token. Do not rebuild the core IOC graph.",
    },
    {
        "platform_id": "openaleph",
        "name": "OpenAleph (DARC fork)",
        "version": "DARC fork",
        "license": "Open source (DARC fork); verify dataset terms",
        "availability": "self-hosted FollowTheMoney-compatible vault",
        "native_integration": "FollowTheMoney-compatible vault: OCR and index scanned PDFs and spreadsheets, then auto cross-reference names, phones, and tax IDs across leaks and registries.",
        "reuse_rule": "Reuse the FollowTheMoney-compatible vault and its indexing/OCR. Do not build a custom leak indexer.",
        "schema_fields": ["doc_id", "collection", "entity_schema", "name", "phone", "tax_id", "text_excerpt", "source_url"],
        "schema_mapping": [
            {"from": "FollowTheMoney Entity", "to": "Part 2 entities", "owner": "future import adapter"},
            {"from": "FollowTheMoney Link / Statement", "to": "Part 2 links + claims", "owner": "future import adapter"},
            {"from": "Vault cross-reference hit", "to": "ACH queue + provenance", "owner": "human review"},
        ],
        "spine_targets": ["Splink ER", "Claims + provenance", "ACH queue"],
        "required_env": ["OPENALEPH_URL", "OPENALEPH_API_KEY"],
        "source_ids": ["openaleph"],
        "note": "Stub only. No vault connection, no OCR run, and no leak corpus is bundled.",
    },
    {
        "platform_id": "aleph_pro",
        "name": "OCCRP Aleph Pro",
        "version": "managed Aleph Pro",
        "license": "OCCRP Aleph Pro terms; verify before use",
        "availability": "managed deployment / account terms apply",
        "native_integration": "Managed FollowTheMoney-compatible vault with document search and cross-reference.",
        "reuse_rule": "Use Aleph Pro when a managed vault is already licensed. Do not duplicate its document search or cross-reference engines.",
        "schema_fields": ["doc_id", "collection", "entity_schema", "name", "phone", "tax_id", "source_url"],
        "schema_mapping": [
            {"from": "Aleph Pro Entity / Document", "to": "Part 2 entities + claims", "owner": "future import adapter"},
        ],
        "spine_targets": ["Splink ER", "Claims + provenance", "ACH queue"],
        "required_env": ["ALEPH_PRO_URL", "ALEPH_PRO_API_KEY"],
        "source_ids": ["aleph_pro"],
        "note": "Stub only. No account is configured and no query is sent.",
    },
    {
        "platform_id": "gem",
        "name": "Global Energy Monitor (GEM)",
        "version": "GIPT Sept 2026; Ownership Tracker Nov 2026",
        "license": "Global Energy Monitor terms; cite GEM; verify current licence",
        "availability": "free public energy data releases",
        "native_integration": "GIPT covers 31,000+ assets. Ownership Tracker covers 27,000+ entities with PermID, LEI, and ownership trees.",
        "reuse_rule": "Reuse GEM asset and ownership data instead of building a power-asset or ownership inventory.",
        "schema_fields": ["asset_id", "asset_type", "country", "owner_entity_id", "perm_id", "lei", "ownership_tree"],
        "schema_mapping": [
            {"from": "GEM asset", "to": "Part 2 entity + claim", "owner": "future import adapter"},
            {"from": "GEM ownership tree", "to": "Part 2 OWNS/OPERATES links + ER profile", "owner": "future import adapter"},
        ],
        "spine_targets": ["Splink ER", "Claims + provenance", "Part 2 ownership links"],
        "required_env": ["GEM_DATA_URL", "GEM_API_KEY"],
        "source_ids": ["gem_gipt", "gem_ownership"],
        "note": "Stub only. No GEM download is made; no asset or ownership record is invented.",
    },
    {
        "platform_id": "climate_trace",
        "name": "Climate TRACE",
        "version": "v5.14.0",
        "license": "Climate TRACE terms; cite Climate TRACE; verify current licence",
        "availability": "free data; beta API - keep volume low",
        "native_integration": "Monthly satellite-backed emissions across 901M assets and 11,575 power plants. Beta API access stays low-volume; use as a plant-activity proxy when filings lag.",
        "reuse_rule": "Reuse Climate TRACE emissions data as a proxy. Do not build a custom emissions estimator or bulk scraper.",
        "schema_fields": ["asset_id", "month", "sector", "co2e_tonnes", "method", "confidence"],
        "schema_mapping": [
            {"from": "Climate TRACE monthly asset row", "to": "Part 3 claim with ICS 206-01 provenance", "owner": "future import adapter"},
        ],
        "spine_targets": ["Claims + provenance"],
        "required_env": ["CLIMATE_TRACE_API_KEY"],
        "source_ids": ["climate_trace"],
        "note": "Stub only. No beta API request and no asset record is returned.",
    },
]

# 2026 overrides applied over Part 1 and Part 3 registers.
PART4_OVERRIDES: dict[str, object] = {
    "adsb": {
        "title": "Air ADS-B (replaces Part 1 ADS-B Exchange)",
        "action": "replace",
        "removed": ["adsb_exchange", "airplanes_live"],
        "removed_reason": "Skip ADS-B Exchange (no free API; RapidAPI Community $10/mo, 10k req) and airplanes.live (starts at $25/mo).",
        "providers": [
            {
                "id": "adsb_lol", "name": "adsb.lol", "status": "reference",
                "access": "500 keyless/day, 1,000 free key/day, 7,200/day with feeder; daily GitHub archives",
                "license": "ODbL 1.0 for daily archives",
                "note": "Primary 2026 ADS-B override. Part 1 reference row updated; no live connector in v0.4.",
            },
            {
                "id": "opensky", "name": "OpenSky Network", "status": "stub",
                "access": "400 anonymous / 4,000 registered / 8,000 feeder credits per day",
                "license": "Non-commercial; verify OpenSky terms",
                "note": "Part 4 stub; no request.",
            },
            {
                "id": "adsb_fi", "name": "adsb.fi", "status": "stub",
                "access": "1 request/sec; personal non-commercial use",
                "license": "Personal, non-commercial; verify terms",
                "note": "Part 4 stub; no request.",
            },
            {
                "id": "avioadsb", "name": "AvioADSB", "status": "stub",
                "access": "100 requests/day anonymous; 10,000/month contributor; adds ACARS/VDL2/HFDL/SATCOM/ADS-C datalinks",
                "license": "AvioADSB terms; verify",
                "note": "Part 4 stub; no request and no datalink text collection.",
            },
        ],
        "applied": [
            "Part 1 SOURCE_CATALOG: adsb_lol reference row updated to the 2026 quotas and ODbL 1.0 archives.",
            "Part 1 SOURCE_CATALOG: OpenSky Network, adsb.fi, and AvioADSB added as reference rows.",
            "No ADS-B connector is wired; Part 4 stubs return no records.",
        ],
    },
    "patents": {
        "title": "Patents (reinforces Part 3)",
        "action": "replace",
        "removed": ["patentsview"],
        "removed_reason": "Skip PatentsView API: shut down 2026-03-20.",
        "providers": [
            {
                "id": "uspto_odp", "name": "USPTO Open Data Portal", "status": "stub",
                "access": "Free USPTO.gov account plus required profile fields; the only supported patent source",
                "license": "US government public data",
                "note": "Part 3 stub only. No patent query is sent.",
            },
        ],
        "applied": [
            "Part 3 PART3_SOURCES: uspto_odp note updated to say PatentsView is skipped and USPTO Open Data Portal is the only patent source.",
        ],
    },
}

SKIPPED_SOURCES: list[dict[str, str]] = [
    {
        "id": "adsb_exchange", "name": "ADS-B Exchange",
        "reason": "No free API; RapidAPI Community $10/mo, 10k requests.",
        "replaced_by": "adsb.lol, OpenSky Network, adsb.fi, AvioADSB",
    },
    {
        "id": "airplanes_live", "name": "airplanes.live",
        "reason": "Starts at $25/mo.",
        "replaced_by": "adsb.lol, OpenSky Network, adsb.fi, AvioADSB",
    },
    {
        "id": "opencorporates", "name": "OpenCorporates",
        "reason": "Free only for qualifying journalists, NGOs, and academics; Essentials starts at GBP 2,250/yr with 500 calls/mo.",
        "replaced_by": "UK Companies House API, Canada BODS, GLEIF LEI (Part 2)",
    },
    {
        "id": "patentsview", "name": "PatentsView API",
        "reason": "Shut down 2026-03-20.",
        "replaced_by": "USPTO Open Data Portal (Part 3 stub)",
    },
]

# Out of scope. Stubs only; do not mock or collect.
SCOPE_BOUNDARY: list[dict[str, object]] = [
    {
        "adapter_id": "paid_commercial_feeds",
        "name": "Paid commercial feeds",
        "examples": "Tasked sub-meter imagery, dark-web stealer corpora, shipping manifests",
        "reason": "Paid commercial feeds are out of scope. No purchase, no substitute telemetry, and no simulated records.",
        "schema_fields": ["feed_id", "vendor", "licence", "record_type", "observed_at"],
        "policy": "stub_only_no_mock",
    },
    {
        "adapter_id": "proprietary_internal_telemetry",
        "name": "Proprietary internal telemetry",
        "examples": "Private sensor, operator, or corporate internal telemetry",
        "reason": "Proprietary internal telemetry is out of scope. No internal feed is accepted, inferred, or simulated.",
        "schema_fields": ["source_system", "asset_id", "observed_at", "metric", "value"],
        "policy": "stub_only_no_mock",
    },
    {
        "adapter_id": "automated_strategic_intent",
        "name": "Automated strategic intent",
        "examples": "Automatic intent labels or intent scores for an actor or state",
        "reason": "The app does not infer or assert strategic intent automatically. Ambiguous conflicts go to the human ACH queue with PIR feedback.",
        "schema_fields": ["case_id", "hypothesis_id", "human_review_required"],
        "policy": "stub_only_human_review",
    },
]
