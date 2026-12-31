"""One-page daily brief: typed sections for HTML plus a Markdown rendition."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .config import LIVE_CONTEXT_SOURCES, SOURCE_CATALOG
from .normalize import from_iso, humanize_age, utcnow

WIRED_RUN_IDS = {item["id"] for item in SOURCE_CATALOG if item.get("status") == "wired"}
PART3_VERTICAL_SOURCES = {
    "usace_lpms", "usgs_wdfn", "un_comtrade", "un_comtrade_demo", "comtrade", "census_trade",
    "ransomware_live", "cisa_kev", "nvd_cve", "ioda_demo", "courtlistener", "ecfr", "legiscan",
    "fcc_uls", "uspto_odp",
}


def _short_time(value: str) -> str:
    return from_iso(value).strftime("%d %b %H:%M UTC")


def _md_cell(value: Any) -> str:
    text = str(value if value is not None else "")
    return " ".join(text.replace("|", "\\|").split())


def _freshness(event: dict[str, Any]) -> str:
    return humanize_age(int(event.get("freshness_seconds") or 0))


def _fmt_km(value: Any) -> str:
    try:
        return f"{float(value):.1f} km"
    except (TypeError, ValueError):
        return ""


def _fmt_population(value: Any) -> str:
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return "0"


def _exposure_items_text(layer: dict[str, Any] | None, kind: str, radius: float) -> str:
    total = int((layer or {}).get("total") or 0)
    items = (layer or {}).get("items") or []
    if not items:
        return f"None in static list within {radius:g} km (unknown, not zero)."
    parts = []
    for item in items:
        distance = _fmt_km(item.get("distance_km"))
        name = str(item.get("name") or "Unnamed")
        if kind == "airports":
            code = str(item.get("iata_code") or "").strip()
            label = f"{name} ({code})" if code else name
            parts.append(f"{label}, {distance}")
        elif kind == "power_plants":
            details = []
            if item.get("capacity_mw") is not None:
                details.append(f"{float(item['capacity_mw']):g} MW")
            if item.get("fuel"):
                details.append(str(item["fuel"]))
            label = f"{name} ({', '.join(details)})" if details else name
            parts.append(f"{label}, {distance}")
        elif kind == "hospitals":
            country = str(item.get("country") or "").strip()
            label = f"{name}, {country}" if country else name
            parts.append(f"{label}, {distance}")
        else:
            parts.append(f"{name}, {distance}")
    text = "; ".join(parts)
    if total > len(items):
        text += f" (showing nearest {len(items)} of {total})"
    return text


def _exposure_population_text(population: dict[str, Any] | None, radius: float) -> str:
    population = population or {}
    count = int(population.get("places_count") or 0)
    if count == 0:
        return f"None in static city list within {radius:g} km (unknown, not zero)."
    places = population.get("places") or []
    names = ", ".join(
        f"{item.get('name', 'Unnamed')} ({_fmt_km(item.get('distance_km'))})"
        for item in places
    )
    suffix = f" (largest: {names})" if names else ""
    estimate = _fmt_population(population.get("estimate"))
    return f"~{estimate} from {count} populated place(s) within {radius:g} km{suffix}"


def _exposure_regions(overview: dict[str, Any]) -> list[dict[str, Any]]:
    regions = []
    for region in overview.get("dynamic_regions") or []:
        exposure = region.get("exposure")
        if not isinstance(exposure, dict) or exposure.get("kind") != "static_reference":
            continue
        center = region.get("center") or exposure.get("center") or {}
        regions.append(
            {
                "id": region.get("id", ""),
                "name": region.get("name", "Automatic region"),
                "lat": center.get("lat"),
                "lon": center.get("lon"),
                "exposure": exposure,
            }
        )
    return regions


def build_brief(overview: dict[str, Any]) -> dict[str, Any]:
    now = utcnow()
    mode = overview["mode"]
    pir = overview["pir"]
    multi = overview["alerts"]
    signals = overview["signals"]
    events = overview["events"]
    # Brief health covers the wired event feeds only. Part 3 vertical ingest rows
    # stay in the Hub ops panel and must not inflate the one-page brief.
    source_by_id = {
        source.get("id"): source for source in overview.get("sources") or []
    }
    runs = []
    for run in overview["runs"]:
        if run["source"] not in WIRED_RUN_IDS and run["source"] in PART3_VERTICAL_SOURCES:
            continue
        copy = dict(run)
        health = (source_by_id.get(run["source"]) or {}).get("health") or {}
        for key in (
            "last_success_at",
            "last_success_status",
            "data_age_seconds",
            "last_failure_at",
            "last_failure_status",
            "failure_reason",
            "stale",
            "stale_reason",
        ):
            copy[key] = health.get(key)
        runs.append(copy)
    gaps = overview["data_gaps"]
    all_context = (
        [event for event in events if event.get("source") in LIVE_CONTEXT_SOURCES]
        if mode == "live"
        else []
    )
    context_events = _select_context_events(all_context)
    context_total = len(all_context)
    dateslug = now.strftime("%Y-%m-%d")
    date_label = now.strftime("%d %b %Y").upper()
    classification = (
        "PUBLIC SOURCES ONLY / SYNTHETIC DEMO DATA"
        if mode == "demo"
        else "PUBLIC SOURCES ONLY / LIVE PUBLIC FEEDS"
    )

    # ------------------------------------------------------------------ BLUF
    if multi:
        lead = multi[0]
        bluf_title = (
            "Trigger met: one multi-source cue is active"
            if len(multi) == 1
            else f"Trigger met: {len(multi)} multi-source cues are active"
        )
        corroborating = [
            category
            for category in lead["categories"]
            if not (category == "seismic" and pir.get("tectonic_zone"))
        ]
        bluf_paragraphs = [
            (
                f"{lead['title']} near {lead['location_name']} reaches "
                f"{lead['score']}/100 with {len(corroborating)} corroborating source types. "
                "This is a collection cue, not an attribution."
            )
        ]
    else:
        bluf_title = "No trigger: no multi-source cue in the last 24 hours"
        bluf_paragraphs = [
            (
                "No point-anchored cluster met the multi-source rule in the PIR lookback. "
                f"{len(signals)} single-source signal(s) remain unconfirmed."
            )
        ]
        if events and not signals:
            bluf_paragraphs.append(
                f"{len(events)} raw AOI-scoped item(s) are present, but none has a located "
                "anchor that can meet the spatial rule."
            )
    bluf_paragraphs.append(
        "Synthetic demo dataset: illustrative signals, not live reporting."
        if mode == "demo"
        else (
            "Public proxies can be delayed, rate-limited, or missing. Read the gaps "
            "before treating this as a negative finding."
        )
    )

    sections: list[dict[str, Any]] = [
        {
            "id": "bluf",
            "label": "01 / Bottom line",
            "title": bluf_title,
            "paragraphs": bluf_paragraphs,
        },
        {
            "id": "pir",
            "label": "02 / PIR status",
            "title": "Trigger met — collection cue active"
            if multi
            else "Trigger not met — no multi-source cue",
            "paragraphs": [f"{pir['id']}: {pir['question']}"],
            "facts": [
                {"label": "AOI", "value": f"{pir['aoi_name']} · 24–28°N, 54–59°E"},
                {
                    "label": "Rule",
                    "value": f"2+ source types · {pir['radius_km']:.0f} km · {pir['window_hours']:.0f} h · {pir['lookback_hours']:.0f} h lookback",
                },
                {"label": "Dataset", "value": overview["dataset_label"]},
            ],
        },
        {
            "id": "alerts",
            "label": "03 / Corroborated alerts",
            "title": f"{len(multi)} multi-source alert(s)" if multi else "No multi-source alert",
            "paragraphs": [] if multi else [
                "No cluster of two or more independent source types met the rule."
            ],
            "alerts": multi,
        },
        {
            "id": "signals",
            "label": "04 / Unconfirmed signals",
            "title": f"{len(signals)} unconfirmed signal(s)",
            "paragraphs": [] if signals else [
                "No point-anchored single-source signal is inside the lookback."
            ],
            "signals": signals,
        },
    ]
    next_number = 5
    exposure_regions = _exposure_regions(overview)
    if exposure_regions:
        exposure_caveats: list[str] = []
        for region in exposure_regions:
            for caveat in region["exposure"].get("caveats") or []:
                if caveat not in exposure_caveats:
                    exposure_caveats.append(caveat)
        first_exposure = exposure_regions[0]["exposure"]
        sections.append(
            {
                "id": "exposure",
                "label": f"0{next_number} / Area exposure",
                "title": (
                    "Static area exposure for 1 automatic region"
                    if len(exposure_regions) == 1
                    else f"Static area exposure for {len(exposure_regions)} automatic regions"
                ),
                "paragraphs": [
                    "Static reference only: nearby ports, airports, power plants, hospitals, and "
                    f"city population within {float(first_exposure.get('radius_km') or 50):g} km "
                    "of each automatic-region center. This shows proximity, not operating status, "
                    "damage, or a current census count."
                ],
                "regions": exposure_regions,
                "caveats": exposure_caveats,
                "source_note": first_exposure.get("source_note", ""),
                "reference_date": first_exposure.get("reference_date", ""),
                "radius_km": first_exposure.get("radius_km", 50),
            }
        )
        next_number += 1
    if context_events:
        sections.append(
            {
                "id": "context",
                "label": f"0{next_number} / Context feeds",
                "title": f"{context_total} context feed item(s)",
                "paragraphs": [
                    (
                        f"Showing the latest {len(context_events)} of {context_total} context item(s), "
                        "with at least one item from each represented feed. "
                        if context_total > len(context_events)
                        else ""
                    )
                    + "PortWatch, ReliefWeb, NOAA NDBC/CO-OPS, and FAA NAS items are context only. "
                    "They support interpretation and do not add to alert scores. ReliefWeb reports "
                    "are country-level AOI context; airport coordinates are static reference points."
                ],
                "total": context_total,
                "events": context_events,
            }
        )
        next_number += 1
    sections.extend(
        [
            {
                "id": "health",
                "label": f"0{next_number} / Source health & data gaps",
                "title": "What the collection layer returned",
                "runs": runs,
                "gaps": gaps,
            },
            {
                "id": "next",
                "label": f"0{next_number + 1} / Next collection",
                "title": "Checks before any escalation",
                "bullets": _next_checks(overview),
            },
        ]
    )
    method_note = (
        "Events use one schema (source, observed_at, freshness_seconds, confidence_tier, url). "
        "Score = category weights + convergence + proximity + recency, capped at 100; seismic "
        "weight is 8 in this tectonic AOI. The AOI and gazetteer are static reference, not telemetry. "
        "Area exposure uses static reference points and city population estimates; it is not "
        "telemetry or a damage assessment."
    )

    markdown = _render_markdown(
        now=now,
        mode=mode,
        date_label=date_label,
        classification=classification,
        overview=overview,
        sections=sections,
        method_note=method_note,
    )
    return {
        "generated_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "mode": mode,
        "title": "Daily Fusion Brief",
        "subtitle": f"{pir['id']} · {pir['name']}",
        "date_label": date_label,
        "edition": f"24-hour lookback · generated {now.strftime('%H:%M')} UTC",
        "classification": classification,
        "sections": sections,
        "method_note": method_note,
        "markdown": markdown,
        "filename": f"lattice-brief-{dateslug}-{mode}.md",
        "word_count": len(markdown.split()),
    }


def _select_context_events(events: list[dict[str, Any]], limit: int = 8) -> list[dict[str, Any]]:
    """Show the latest items, with one newest item per feed first."""
    ordered = sorted(events, key=lambda item: item["observed_at"], reverse=True)
    selected: list[dict[str, Any]] = []
    selected_ids: set[str] = set()
    seen_sources: set[str] = set()
    for event in ordered:
        source = str(event.get("source") or "")
        if source in seen_sources or len(selected) >= limit:
            continue
        selected.append(event)
        selected_ids.add(event["id"])
        seen_sources.add(source)
    for event in ordered:
        if len(selected) >= limit:
            break
        if event["id"] in selected_ids:
            continue
        selected.append(event)
        selected_ids.add(event["id"])
    selected.sort(key=lambda item: item["observed_at"], reverse=True)
    return selected


def _next_checks(overview: dict[str, Any]) -> list[str]:
    multi = overview["alerts"]
    mode = overview["mode"]
    bullets: list[str] = []
    if multi:
        lead = multi[0]
        categories = set(lead["categories"])
        if "thermal" in categories:
            bullets.append(
                "Check the thermal cluster against wildfire, gas-flare, and industrial-heat "
                "inventories before calling it an incident."
            )
        if "outage" in categories or "news" in categories:
            bullets.append(
                "Cross-check the outage signal against maintenance or a second outage feed, and "
                "read the primary wire items. Repeated GDELT coverage counts as one source."
            )
        bullets.append(
            "If overhead access is available, queue Sentinel-1 SAR or Sentinel-2 optical "
            "imagery for the cluster coordinates and time window."
        )
        if mode == "demo":
            bullets.append(
                "Switch to Live and run collection to replace synthetic signals with public-feed results."
            )
        else:
            bullets.append("Do not attribute intent from correlation alone.")
    else:
        bullets.append(
            "Close the largest data gap first. A missing feed is an unknown, not a negative finding."
        )
        bullets.append(
            "Keep the rule fixed while collecting. Do not lower thresholds to manufacture convergence."
        )
        if mode == "demo":
            bullets.append(
                "Switch to Live and run collection to replace synthetic signals with public-feed results."
            )
    return bullets


def _render_markdown(
    *,
    now: datetime,
    mode: str,
    date_label: str,
    classification: str,
    overview: dict[str, Any],
    sections: list[dict[str, Any]],
    method_note: str,
) -> str:
    lines: list[str] = []
    add = lines.append
    add(f"# Daily Fusion Brief — {now.strftime('%d %B %Y')}")
    add("")
    add(f"**{overview['pir']['id']} · {overview['pir']['name']}**  ")
    add(f"{classification}  ")
    add(f"24-hour lookback · generated {now.strftime('%H:%M')} UTC")
    add("")
    add("---")
    add("")

    for section in sections:
        add(f"## {section['label']}")
        add("")
        add(f"### {section['title']}")
        add("")
        for paragraph in section.get("paragraphs", []):
            add(paragraph)
            add("")
        for fact in section.get("facts", []):
            add(f"- **{fact['label']}:** {fact['value']}")
        if section.get("facts"):
            add("")
        if section["id"] == "alerts":
            for index, alert in enumerate(section.get("alerts", []), start=1):
                add(f"#### {index}. {alert['title']}")
                add("")
                add(f"- **Tier:** {alert['tier']} · **Score:** {alert['score']}/100")
                add(f"- **Where:** {alert['location_name']} ({alert['lat']:.2f}, {alert['lon']:.2f})")
                add(
                    f"- **Window:** {_short_time(alert['window_start'])} → "
                    f"{_short_time(alert['window_end'])}"
                )
                add(f"- **Sources:** {', '.join(alert.get('source_names', alert['sources']))}")
                add("")
                add(alert["summary"])
                add("")
                add("**Why it scored this way**")
                add("")
                for item in alert["rationale"][:3]:
                    add(f"- {item}")
                add("")
                add("**Evidence**")
                add("")
                add("| Source | Observed (UTC) | Freshness | Signal | Link |")
                add("|---|---|---|---|---|")
                for event in alert["events"]:
                    add(
                        "| {source} | {observed} | {fresh} | {title} | {url} |".format(
                            source=_md_cell(event["source_name"]),
                            observed=_md_cell(_short_time(event["observed_at"])),
                            fresh=_md_cell(_freshness(event)),
                            title=_md_cell(event["title"]),
                            url=_md_cell(event["url"]),
                        )
                    )
                add("")
        elif section["id"] == "signals":
            for alert in section.get("signals", []):
                add(
                    f"- **{alert['title']}** — {alert['location_name']} · score "
                    f"{alert['score']}/100 · {', '.join(alert.get('source_names', alert['sources']))}"
                )
            if section.get("signals"):
                add("")
        elif section["id"] == "exposure":
            for region in section.get("regions", []):
                exposure = region.get("exposure") or {}
                radius = float(exposure.get("radius_km") or section.get("radius_km") or 50)
                center = exposure.get("center") or {}
                lat = region.get("lat", center.get("lat"))
                lon = region.get("lon", center.get("lon"))
                add(f"#### {region.get('name', 'Automatic region')}")
                add("")
                add(
                    f"- **Center:** {float(lat):.2f}, {float(lon):.2f} · "
                    f"static reference radius {radius:g} km"
                )
                add(f"- **Ports:** {_exposure_items_text(exposure.get('ports'), 'ports', radius)}")
                add(f"- **Airports:** {_exposure_items_text(exposure.get('airports'), 'airports', radius)}")
                add(
                    f"- **Power plants:** "
                    f"{_exposure_items_text(exposure.get('power_plants'), 'power_plants', radius)}"
                )
                add(
                    f"- **Hospitals:** "
                    f"{_exposure_items_text(exposure.get('hospitals'), 'hospitals', radius)}"
                )
                add(
                    f"- **Population:** "
                    f"{_exposure_population_text(exposure.get('population'), radius)}"
                )
                add("")
            if section.get("caveats"):
                add("**Area exposure caveats**")
                add("")
                for caveat in section["caveats"]:
                    add(f"- {caveat}")
                add("")
            if section.get("source_note"):
                add(section["source_note"])
                add("")
        elif section["id"] == "context":
            add("| Source | Observed (UTC) | Where | Context | Link |")
            add("|---|---|---|---|---|")
            for event in section.get("events", []):
                add(
                    "| {source} | {observed} | {where} | {title} | {url} |".format(
                        source=_md_cell(event["source_name"]),
                        observed=_md_cell(_short_time(event["observed_at"])),
                        where=_md_cell(event["location_name"]),
                        title=_md_cell(event["title"]),
                        url=_md_cell(event["url"]),
                    )
                )
            add("")
        elif section["id"] == "health":
            add("| Source | Status | Last success | Data age | Stale | Stored | Latest message |")
            add("|---|---|---|---|---|---|---|")
            if section.get("runs"):
                for run in section["runs"]:
                    failed = run.get("status") not in {"ok", "empty"}
                    message = (
                        (run.get("failure_reason") or "No failure reason recorded.")
                        if failed
                        else run.get("message", "")
                    )
                    add(
                        "| {source} | {status} | {success} | {age} | {stale} | {stored} | {message} |".format(
                            source=_md_cell(run["source_name"]),
                            status=_md_cell(run["status"]),
                            success=_md_cell(
                                _short_time(run["last_success_at"])
                                if run.get("last_success_at")
                                else "—"
                            ),
                            age=_md_cell(
                                humanize_age(int(run["data_age_seconds"]))
                                if run.get("data_age_seconds") is not None
                                else "unknown"
                            ),
                            stale=_md_cell("stale" if run.get("stale") else "no"),
                            stored=_md_cell(run.get("stored", 0)),
                            message=_md_cell(message),
                        )
                    )
            else:
                add("| — | not run | — | unknown | no | 0 | No live collection recorded. |")
            add("")
            add("**Data gaps**")
            add("")
            for gap in section.get("gaps", []):
                add(f"- {gap}")
            add("")
        elif section.get("bullets"):
            for bullet in section["bullets"]:
                add(f"- {bullet}")
            add("")

    add(f"**Method.** {method_note}")
    add("")
    add("---")
    add("")
    add(
        "LATTICE v0.2 · Public proxies only. No classified data, raw intercepts, or "
        "classified weapons tables are used. Verify every item before operational use."
    )
    add("")
    return "\n".join(lines)
