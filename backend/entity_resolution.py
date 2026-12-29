"""Entity resolution with Splink + DuckDB (Fellegi-Sunter), non-destructive.

Default scoring uses explicit Fellegi-Sunter m/u priors on small datasets.
Optional EM (`LATTICE_ER_EM=1`, >=50 profiles) trains u and m probabilities.
A deterministic fallback runs only when Splink is not installed.

Matches store `match_prob`; clusters store reversible IDs and membership. Rows
in `entities` are never merged or rewritten.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any

from .db import (
    list_entities,
    list_er_clusters,
    list_er_matches,
    list_er_profiles,
    replace_er_profiles,
    replace_er_results,
)
from .normalize import to_iso, utcnow
from .part3_config import (
    ER_EM_MODEL_VERSION,
    ER_LINK_THRESHOLD,
    ER_MATCH_THRESHOLD,
    ER_MIN_PROFILES_FOR_EM,
    ER_MODEL_VERSION,
    ER_USE_EM,
)

IDENTIFIER_KEYS = ["LEI", "IMO", "MMSI", "CIK"]
LEGAL_SUFFIXES = {
    "ltd", "limited", "llc", "inc", "incorporated", "corp", "corporation",
    "co", "company", "plc", "gmbh", "sa", "ag", "bv", "nv", "pte",
}
CYRILLIC_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "і": "i", "ї": "yi", "є": "ye", "ґ": "g",
}
GREEK_MAP = {
    "α": "a", "β": "v", "γ": "g", "δ": "d", "ε": "e", "ζ": "z", "η": "i",
    "θ": "th", "ι": "i", "κ": "k", "λ": "l", "μ": "m", "ν": "n", "ξ": "x",
    "ο": "o", "π": "p", "ρ": "r", "σ": "s", "ς": "s", "τ": "t", "υ": "y",
    "φ": "f", "χ": "ch", "ψ": "ps", "ω": "o",
}


def transliterate(value: str) -> str:
    text = value.lower()
    out = []
    for char in text:
        if char in CYRILLIC_MAP:
            out.append(CYRILLIC_MAP[char])
        elif char in GREEK_MAP:
            out.append(GREEK_MAP[char])
        else:
            out.append(char)
    decomposed = unicodedata.normalize("NFKD", "".join(out))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def normalize_name(value: str | None) -> str:
    """Transliterate, lowercase, strip punctuation, legal suffixes, and synthetic labels."""
    if not value:
        return ""
    text = transliterate(str(value))
    text = re.sub(r"\(synthetic\)", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    tokens = [token for token in text.split() if token and token != "synthetic"]
    while tokens and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    # Treat "m v" and "mv" as the same vessel prefix; same for "m t".
    joined = " ".join(tokens)
    joined = re.sub(r"\b([a-z]) ([a-z]) (?=[a-z])", r"\1\2 ", joined)
    return joined.strip()


def normalize_identifier(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"[^A-Za-z0-9]", "", str(value)).upper()


def build_profile(row: dict[str, Any]) -> dict[str, Any]:
    identifiers = {
        key.upper(): normalize_identifier(value)
        for key, value in (row.get("identifiers") or {}).items()
        if key.upper() in IDENTIFIER_KEYS and normalize_identifier(value)
    }
    name_norm = normalize_name(row.get("name_translit") or row.get("name"))
    dba_norm = normalize_name(row.get("dba"))
    alnum = re.sub(r"[^a-z0-9]", "", name_norm)
    dba_alnum = re.sub(r"[^a-z0-9]", "", dba_norm)
    return {
        "unique_id": row["profile_id"],
        "profile_id": row["profile_id"],
        "entity_id": row.get("entity_id"),
        "name": row.get("name", ""),
        "name_norm": name_norm,
        "dba_norm": dba_norm or None,
        "id_lei": identifiers.get("LEI") or None,
        "id_imo": identifiers.get("IMO") or None,
        "id_mmsi": identifiers.get("MMSI") or None,
        "id_cik": identifiers.get("CIK") or None,
        "block_name": alnum[:5] or None,
        "block_dba": dba_alnum[:7] or None,
        "hop_count": int(row.get("hop_count") or 0),
        "source": row.get("source", ""),
        "identifiers": identifiers,
    }


def _jaro(a: str, b: str) -> float:
    if a == b:
        return 1.0 if a else 0.0
    if not a or not b:
        return 0.0
    match_distance = max(len(a), len(b)) // 2 - 1
    a_matches = [False] * len(a)
    b_matches = [False] * len(b)
    matches = 0
    for i, char in enumerate(a):
        start = max(0, i - match_distance)
        end = min(i + match_distance + 1, len(b))
        for j in range(start, end):
            if not b_matches[j] and b[j] == char:
                a_matches[i] = b_matches[j] = True
                matches += 1
                break
    if not matches:
        return 0.0
    transpositions = 0
    k = 0
    for i in range(len(a)):
        if not a_matches[i]:
            continue
        while not b_matches[k]:
            k += 1
        if a[i] != b[k]:
            transpositions += 1
        k += 1
    t = transpositions / 2
    return (matches / len(a) + matches / len(b) + (matches - t) / matches) / 3


def jaro_winkler(a: str, b: str) -> float:
    j = _jaro(a, b)
    prefix = 0
    for ca, cb in zip(a, b):
        if ca != cb or prefix == 4:
            break
        prefix += 1
    return min(1.0, j + prefix * 0.1 * (1 - j))


def matched_fields(profile_a: dict[str, Any], profile_b: dict[str, Any]) -> list[str]:
    fields: list[str] = []
    for key, label in (("LEI", "LEI"), ("IMO", "IMO"), ("MMSI", "MMSI"), ("CIK", "CIK")):
        if profile_a["identifiers"].get(key) and profile_a["identifiers"].get(key) == profile_b["identifiers"].get(key):
            fields.append(f"{label} exact")
    if profile_a["name_norm"] and profile_a["name_norm"] == profile_b["name_norm"]:
        fields.append("name exact (normalized/translit)")
    elif jaro_winkler(profile_a["name_norm"], profile_b["name_norm"]) >= 0.92:
        fields.append("name fuzzy >=0.92")
    elif jaro_winkler(profile_a["name_norm"], profile_b["name_norm"]) >= 0.82:
        fields.append("name fuzzy >=0.82")
    if profile_a.get("dba_norm") and profile_a["dba_norm"] == profile_b.get("dba_norm"):
        fields.append("DBA exact")
    if not fields:
        fields.append("weak/name similarity only")
    return fields


def _score_with_splink(
    profiles: list[dict[str, Any]],
    *,
    use_em: bool,
) -> tuple[list[dict[str, Any]], str, list[str]]:
    import pandas as pd
    import splink.comparison_library as cl
    from splink import DuckDBAPI, Linker, SettingsCreator, block_on

    df = pd.DataFrame(profiles)
    comparisons = []
    blocking = []
    for column, m_probs, u_probs in (
        ("id_lei", [0.97, 0.03], [0.0005, 0.4995]),
        ("id_imo", [0.97, 0.03], [0.0005, 0.4995]),
        ("id_mmsi", [0.97, 0.03], [0.0005, 0.4995]),
        ("id_cik", [0.97, 0.03], [0.0005, 0.4995]),
    ):
        if df[column].notna().any():
            comparison = cl.ExactMatch(column)
            comparisons.append(
                comparison.configure(m_probabilities=m_probs, u_probabilities=u_probs)
            )
            blocking.append(block_on(column))
    if df["name_norm"].notna().any():
        comparisons.append(
            cl.JaroWinklerAtThresholds("name_norm", [0.92, 0.82]).configure(
                m_probabilities=[0.70, 0.16, 0.09, 0.05],
                u_probabilities=[0.005, 0.03, 0.06, 0.905],
            )
        )
        blocking.append(block_on("block_name"))
    if df["dba_norm"].notna().any():
        comparisons.append(
            cl.ExactMatch("dba_norm").configure(
                m_probabilities=[0.80, 0.20],
                u_probabilities=[0.002, 0.498],
            )
        )
        blocking.append(block_on("block_dba"))

    settings = SettingsCreator(
        link_type="dedupe_only",
        probability_two_random_records_match=0.05,
        blocking_rules_to_generate_predictions=blocking,
        comparisons=comparisons,
    )
    linker = Linker(df, settings, db_api=DuckDBAPI())
    model_version = ER_MODEL_VERSION
    notes: list[str] = []
    if use_em:
        try:
            linker.training.estimate_u_using_random_sampling(max_pairs=1_000_000, seed=42)
            for column in ("id_lei", "id_imo", "block_name"):
                if df[column].notna().any():
                    linker.training.estimate_parameters_using_expectation_maximisation(block_on(column))
            model_version = ER_EM_MODEL_VERSION
            notes.append("EM trained with u estimation and deterministic blocks (seed=42).")
        except Exception as exc:  # pragma: no cover - depends on data shape
            notes.append(f"EM failed ({type(exc).__name__}); kept explicit priors.")
            model_version = ER_MODEL_VERSION
            linker = Linker(df, settings, db_api=DuckDBAPI())
    else:
        notes.append("Explicit Fellegi-Sunter priors; EM disabled (small demo or LATTICE_ER_EM not set).")

    prediction = linker.inference.predict(threshold_match_probability=ER_LINK_THRESHOLD)
    pairs_df = prediction.as_pandas_dataframe()
    pairs = []
    for _, row in pairs_df.iterrows():
        pairs.append(
            {
                "profile_a": str(row["unique_id_l"]),
                "profile_b": str(row["unique_id_r"]),
                "match_prob": float(row["match_probability"]),
                "match_weight": float(row["match_weight"]),
            }
        )
    return pairs, model_version, notes


def _score_fallback(profiles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deterministic fallback used only when Splink is unavailable."""
    pairs = []
    for i, a in enumerate(profiles):
        for b in profiles[i + 1 :]:
            log_odds = -2.944  # prior 0.05
            strong = False
            for key in ("id_lei", "id_imo", "id_mmsi", "id_cik"):
                va, vb = a.get(key), b.get(key)
                if va and vb:
                    if va == vb:
                        log_odds += 7.0
                        strong = True
                    else:
                        log_odds -= 2.8
            similarity = jaro_winkler(a["name_norm"], b["name_norm"])
            if similarity >= 0.92:
                log_odds += 5.0
            elif similarity >= 0.82:
                log_odds += 1.8
            else:
                log_odds -= 1.2
            if a.get("dba_norm") and a["dba_norm"] == b.get("dba_norm"):
                log_odds += 5.0
                strong = True
            if not strong and similarity < 0.82:
                continue
            prob = 1 / (1 + 2.718281828459045 ** (-log_odds))
            if prob >= ER_LINK_THRESHOLD:
                pairs.append(
                    {
                        "profile_a": a["profile_id"],
                        "profile_b": b["profile_id"],
                        "match_prob": prob,
                        "match_weight": log_odds,
                    }
                )
    return sorted(pairs, key=lambda p: p["match_prob"], reverse=True)


def _cluster_id(member_ids: list[str]) -> str:
    digest = hashlib.sha1("|".join(sorted(member_ids)).encode("utf-8")).hexdigest()[:10]
    return f"ercl-{digest}"


def build_clusters(
    profiles: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
    *,
    match_threshold: float = ER_MATCH_THRESHOLD,
) -> list[dict[str, Any]]:
    """Group profiles into reversible clusters; never edit entity rows."""
    by_id = {profile["profile_id"]: profile for profile in profiles}
    parent = {profile_id: profile_id for profile_id in by_id}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    strong_pairs = [p for p in pairs if p["match_prob"] >= match_threshold]
    for pair in strong_pairs:
        if pair["profile_a"] in by_id and pair["profile_b"] in by_id:
            union(pair["profile_a"], pair["profile_b"])

    groups: dict[str, list[str]] = {}
    for profile_id in by_id:
        groups.setdefault(find(profile_id), []).append(profile_id)

    best_prob = {}
    for pair in strong_pairs:
        for a, b in ((pair["profile_a"], pair["profile_b"]), (pair["profile_b"], pair["profile_a"])):
            best_prob[a] = max(best_prob.get(a, 0.0), pair["match_prob"])

    clusters = []
    for members in groups.values():
        if len(members) < 2:
            continue
        members = sorted(members)
        cluster_id = _cluster_id(members)
        anchor = next((by_id[m].get("entity_id") for m in members if by_id[m].get("entity_id")), None)
        for member in members:
            profile = by_id[member]
            entity_id = profile.get("entity_id") or anchor
            clusters.append(
                {
                    "cluster_id": cluster_id,
                    "profile_id": member,
                    "entity_id": entity_id,
                    "match_prob": 1.0 if member == members[0] else round(best_prob.get(member, 0.0), 4),
                    "hop_flag": any(by_id[x].get("hop_count", 0) > 0 for x in members),
                    "profile": {
                        "profile_id": member,
                        "entity_id": profile.get("entity_id"),
                        "name": profile["name"],
                        "name_norm": profile["name_norm"],
                        "dba": profile.get("dba_norm"),
                        "identifiers": profile["identifiers"],
                        "hop_count": profile.get("hop_count", 0),
                        "source": profile.get("source", ""),
                    },
                }
            )
    clusters.sort(key=lambda c: (c["cluster_id"], -c["match_prob"], c["profile_id"]))
    return clusters


def run_entity_resolution(dataset: str, *, use_em: bool | None = None) -> dict[str, Any]:
    """Score stored er_profiles, persist matches/clusters, and return a summary."""
    rows = list_er_profiles(dataset)
    if not rows:
        replace_er_results(dataset, [], [])
        return {
            "dataset": dataset,
            "engine": "none",
            "model_version": ER_MODEL_VERSION,
            "em_requested": False,
            "profiles": 0,
            "matches": [],
            "clusters": [],
            "cluster_count": 0,
            "cluster_ids": [],
            "notes": ["No ER profiles are stored for this dataset."],
            "reversible": True,
            "link_threshold": ER_LINK_THRESHOLD,
            "match_threshold": ER_MATCH_THRESHOLD,
            "destructive_merges": False,
            "persisted": True,
        }
    profiles = [build_profile(row) for row in rows]
    em_requested = (ER_USE_EM if use_em is None else use_em) and len(profiles) >= ER_MIN_PROFILES_FOR_EM
    notes: list[str] = []
    try:
        pairs, model_version, splink_notes = _score_with_splink(profiles, use_em=em_requested)
        notes.extend(splink_notes)
        engine = "splink-duckdb"
    except ImportError:
        pairs = _score_fallback(profiles)
        model_version = ER_MODEL_VERSION + "+fallback"
        notes.append("Splink is not installed; used the deterministic Fellegi-Sunter fallback.")
        engine = "fallback"
    if em_requested and not ER_USE_EM:
        notes.append("EM requested for this run only.")
    by_id = {profile["profile_id"]: profile for profile in profiles}
    created_at = to_iso(utcnow())
    matches = []
    for pair in sorted(pairs, key=lambda p: (-p["match_prob"], p["profile_a"], p["profile_b"])):
        a, b = by_id[pair["profile_a"]], by_id[pair["profile_b"]]
        digest = hashlib.sha1(f"{pair['profile_a']}|{pair['profile_b']}".encode()).hexdigest()[:10]
        matches.append(
            {
                "match_id": f"erm-{digest}",
                "profile_a": pair["profile_a"],
                "profile_b": pair["profile_b"],
                "entity_a": a.get("entity_id") or b.get("entity_id"),
                "entity_b": b.get("entity_id") or a.get("entity_id"),
                "match_prob": round(pair["match_prob"], 4),
                "match_weight": round(pair["match_weight"], 3),
                "fields": matched_fields(a, b),
                "model_version": model_version,
                "created_at": created_at,
            }
        )
    clusters = build_clusters(profiles, pairs)
    replace_er_results(dataset, matches, clusters)
    cluster_ids = sorted({c["cluster_id"] for c in clusters})
    return {
        "dataset": dataset,
        "engine": engine,
        "model_version": model_version,
        "em_requested": em_requested,
        "profiles": len(profiles),
        "matches": matches,
        "clusters": clusters,
        "cluster_count": len(cluster_ids),
        "cluster_ids": cluster_ids,
        "notes": notes,
        "reversible": True,
        "link_threshold": ER_LINK_THRESHOLD,
        "match_threshold": ER_MATCH_THRESHOLD,
        "destructive_merges": False,
        "persisted": True,
    }


def seed_profiles_from_entities(dataset: str) -> int:
    """Build one profile per existing entity for live runs. No aliases are invented."""
    entities = list_entities(dataset)
    profiles = []
    for entity in entities:
        entity_ids = entity.get("identifiers") or {}
        identifiers = {}
        for key in IDENTIFIER_KEYS:
            if entity_ids.get(key):
                identifiers[key] = entity_ids[key]
        profiles.append(
            {
                "profile_id": f"profile:{entity['id']}",
                "entity_id": entity["id"],
                "name": entity["name"],
                "name_translit": entity["name"],
                "identifiers": identifiers,
                "dba": "",
                "hop_count": 0,
                "source": "Stored entity record",
                "observed_at": to_iso(utcnow()),
            }
        )
    return replace_er_profiles(dataset, profiles)


def er_payload(dataset: str) -> dict[str, Any]:
    profiles = list_er_profiles(dataset)
    matches = list_er_matches(dataset)
    clusters = list_er_clusters(dataset)
    profile_by_id = {row["profile_id"]: row for row in profiles}
    cluster_groups: dict[str, list[dict[str, Any]]] = {}
    for row in clusters:
        profile = profile_by_id.get(row["profile_id"], {})
        cluster_groups.setdefault(row["cluster_id"], []).append(
            {
                **row,
                "name": profile.get("name", row["profile_id"]),
                "name_norm": profile.get("name_translit", ""),
                "dba": profile.get("dba", ""),
                "identifiers": profile.get("identifiers") or {},
                "source": profile.get("source", ""),
            }
        )
    groups = []
    for cluster_id, members in sorted(cluster_groups.items()):
        anchor = next((m["entity_id"] for m in members if m.get("entity_id")), None)
        groups.append(
            {
                "cluster_id": cluster_id,
                "entity_id": anchor,
                "hop_flag": any(m["hop_flag"] for m in members),
                "members": members,
                "max_match_prob": max(m["match_prob"] for m in members),
            }
        )
    return {
        "profiles": profiles,
        "profile_count": len(profiles),
        "matches": matches,
        "match_count": len(matches),
        "clusters": groups,
        "cluster_count": len(groups),
        "model": {
            "engine": "splink-4.0.17-duckdb",
            "default_model_version": ER_MODEL_VERSION,
            "em_model_version": ER_EM_MODEL_VERSION,
            "em_enabled_by_default": ER_USE_EM,
            "em_min_profiles": ER_MIN_PROFILES_FOR_EM,
            "link_threshold": ER_LINK_THRESHOLD,
            "match_threshold": ER_MATCH_THRESHOLD,
            "reversible": True,
            "destructive_merges": False,
            "identifiers": IDENTIFIER_KEYS,
            "note": (
                "Clusters are reversible membership records. Original entities are never merged. "
                "Probabilities are Fellegi-Sunter estimates from explicit priors on small data."
            ),
        },
        "stored": bool(profiles or matches or clusters),
    }
