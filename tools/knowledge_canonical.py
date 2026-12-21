"""Canonical read view for ark-kb entries.

The ledger keeps v1/v2 rows byte-for-byte.  This module fills the fields that
older rows never recorded, so search, detail, 8092/8093 and agents can read one
shape without pretending legacy facts were verified.
"""

from __future__ import annotations

import json
from pathlib import Path


CANONICAL_SCHEMA = "ark.canonical-entry.v1"
NA_SOURCE_KIND = "NA-SOURCE-KIND-NOT-RECORDED"
NA_CHIP = "NA-CHIP-NOT-PROVIDED"
NA_DEVICE = "NA-DEVICE-NOT-PROVIDED"
NA_PROJECT = "NA-PROJECT-NOT-PROVIDED"
NA_FIRMWARE = "NA-FIRMWARE-NOT-PROVIDED"
NA_PLATFORM = "NA-PLATFORM-NOT-PROVIDED"
NA_ERROR_NONE = "NA-ERROR-NONE"

SOURCE_KINDS = (
    "execution-evidence", "document", "plan", "skill", "reference",
    "dataset", "policy", "profilepack", "template", "asset",
)
VALIDATION_STATUSES = (
    "not_recorded", "not_verified", "partially_verified", "verified", "failed",
)
VALIDATION_RANK = {
    "verified": 3,
    "partially_verified": 2,
    "not_verified": 1,
    "not_recorded": 0,
    "failed": -1,
}
STATUS_RANK = {
    "active": 3,
    "pending": 2,
    "stale": 1,
    "superseded": 0,
}
DEFAULT_CHIP_ALIASES = {
    "CSK6": "CSK6+ASR582X",
    "CSK6+ASR": "CSK6+ASR582X",
    "CSK6+WB01": "CSK6+ASR582X",
    "ASR582X": "CSK6+ASR582X",
    "CSK7": "CSK7+WS63/Hi3863",
    "CSK7+HISI": "CSK7+WS63/Hi3863",
    "CSK7+HI3863": "CSK7+WS63/Hi3863",
    "HI3863": "CSK7+WS63/Hi3863",
    "WS63": "CSK7+WS63/Hi3863",
    "MULTI-CHIP": "MULTI-CHIP",
    "跨芯片": "MULTI-CHIP",
    "通用芯片": "MULTI-CHIP",
}


def _text(value: object) -> str:
    return str(value or "").strip()


def _list(value: object) -> list:
    return list(value) if isinstance(value, list) else []


def load_chip_aliases(root: Path | None) -> dict[str, str]:
    aliases = dict(DEFAULT_CHIP_ALIASES)
    if root is None:
        return aliases
    path = root / "registry" / "chip-aliases.v1.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return aliases
    chips = data.get("chips") if isinstance(data, dict) else None
    if not isinstance(chips, dict):
        return aliases
    for canonical, record in chips.items():
        aliases[_text(canonical).upper()] = canonical
        if isinstance(record, dict):
            for alias in _list(record.get("aliases")):
                aliases[_text(alias).upper()] = canonical
    return aliases


def normalize_chip(value: object, aliases: dict[str, str] | None = None) -> str:
    text = _text(value)
    if not text:
        return NA_CHIP
    aliases = aliases or DEFAULT_CHIP_ALIASES
    return aliases.get(text.upper(), text)


def chip_from_tags(tags: list, aliases: dict[str, str] | None = None) -> str:
    aliases = aliases or DEFAULT_CHIP_ALIASES
    for tag in tags:
        text = _text(tag)
        if not text:
            continue
        candidate = text.split(":", 1)[1] if text.lower().startswith("chip:") else text
        canonical = aliases.get(candidate.upper())
        if canonical:
            return canonical
    return ""


def load_legacy_enrichment(root: Path) -> dict[str, dict]:
    for name in ("legacy-enrichment.v1.jsonl", ".legacy-enrichment.jsonl"):
        path = root / "entries" / name
        if not path.is_file():
            continue
        records: dict[str, dict] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict) and _text(item.get("entry_id")):
                records[_text(item["entry_id"])] = item
        return records
    return {}


def _scope(entry: dict, enrichment: dict, aliases: dict[str, str]) -> dict:
    raw = entry.get("scope") if isinstance(entry.get("scope"), dict) else {}
    chip = normalize_chip(
        enrichment.get("scope_chip") or raw.get("chip") or chip_from_tags(_list(entry.get("tags")), aliases),
        aliases,
    )
    return {
        "chip": chip,
        "device": _text(raw.get("device")) or NA_DEVICE,
        "project": _text(raw.get("project")) or NA_PROJECT,
        "firmware": _text(raw.get("firmware")) or NA_FIRMWARE,
        "platform": _text(raw.get("platform")) or NA_PLATFORM,
    }


def canonicalize_entry(entry: dict, enrichment: dict | None = None,
                       aliases: dict[str, str] | None = None) -> dict:
    """Return a canonical view while preserving the original fields."""
    if not isinstance(entry, dict):
        return {
            "canonical_schema": CANONICAL_SCHEMA,
            "entry_schema": "NA-ENTRY-SCHEMA-NOT-PROVIDED",
            "id": "NA-ENTRY-ID-NOT-PROVIDED",
            "type": "knowledge",
            "title": "NA-TITLE-NOT-PROVIDED",
            "claim": "NA-CLAIM-NOT-PROVIDED",
            "scope": {"chip": NA_CHIP, "device": NA_DEVICE, "project": NA_PROJECT,
                      "firmware": NA_FIRMWARE, "platform": NA_PLATFORM},
            "source_kind": NA_SOURCE_KIND,
            "validation_status": "not_recorded",
            "validation_refs": [], "validations": [], "tags": [], "attachments": [],
            "tool_refs": [],
            "confidence": "low", "status": "stale",
            "legacy_format": True, "legacy_reason": "entry_not_object",
            "canonical_error": "entry_not_object",
        }
    enrichment = enrichment if isinstance(enrichment, dict) else {}
    aliases = aliases or DEFAULT_CHIP_ALIASES
    entry_schema = _text(entry.get("schema")) or "entry.v1"
    legacy = entry_schema in ("entry.v1", "entry.v2")
    source_kind = _text(entry.get("source_kind")) or _text(enrichment.get("source_kind"))
    validation_status = _text(entry.get("validation_status")) or _text(
        enrichment.get("validation_status"))
    canonical_error = NA_ERROR_NONE
    if source_kind not in SOURCE_KINDS:
        if source_kind and source_kind != NA_SOURCE_KIND:
            canonical_error = "invalid_source_kind"
        source_kind = NA_SOURCE_KIND
    if validation_status not in VALIDATION_STATUSES:
        if validation_status:
            canonical_error = "invalid_validation_status"
        validation_status = "not_recorded" if legacy else "not_verified"
    if not legacy and not _text(entry.get("source_kind")):
        canonical_error = "v3_missing_source_kind"
    view = dict(entry)
    view.update({
        "canonical_schema": CANONICAL_SCHEMA,
        "entry_schema": entry_schema,
        "source_kind": source_kind,
        "validation_status": validation_status,
        "validation_refs": _list(entry.get("validation_refs")),
        "validations": _list(entry.get("validations")),
        "tags": _list(entry.get("tags")),
        "attachments": _list(entry.get("attachments")),
        "scope": _scope(entry, enrichment, aliases),
        "legacy_format": legacy,
        "legacy_reason": ("entry_schema_" + entry_schema.split(".")[-1]) if legacy else "",
        "canonical_error": canonical_error,
    })
    if enrichment:
        view["enrichment_basis"] = enrichment.get("basis") or {}
        view["enrichment_source"] = _text(enrichment.get("enriched_by")) or "legacy-enrichment"
    return view


def ranking_for(canonical: dict, score: int) -> dict:
    reasons: list[str] = []
    if score:
        reasons.append("query_relevance")
    validation_status = _text(canonical.get("validation_status")) or "not_recorded"
    validation_rank = VALIDATION_RANK.get(validation_status, 0)
    if validation_status == "verified":
        reasons.append("validation_verified")
    elif validation_status == "partially_verified":
        reasons.append("validation_partial")
    elif validation_status == "not_recorded":
        reasons.append("validation_not_recorded")
    legacy_penalty = 1 if canonical.get("legacy_format") else 0
    if legacy_penalty:
        reasons.append("legacy_format")
    status = _text(canonical.get("status")) or "unknown"
    if status != "active":
        reasons.append("status_" + status)
    return {
        "score": int(score),
        "reasons": reasons,
        "validation_rank": validation_rank,
        "status_rank": STATUS_RANK.get(status, 0),
        "legacy_penalty": legacy_penalty,
    }


def canonicalize_search_hit(canonical: dict, score: int) -> dict:
    hit = dict(canonical)
    hit["ranking"] = ranking_for(hit, score)
    return hit


def sort_key(score: int, canonical: dict) -> tuple:
    ranking = ranking_for(canonical, score)
    return (
        int(score),
        int(ranking["validation_rank"]),
        int(ranking["status_rank"]),
        -int(ranking["legacy_penalty"]),
        int(canonical.get("hits") or 0),
        _text(canonical.get("created")),
    )


def filter_entry(entry: dict, query: dict, aliases: dict[str, str] | None = None) -> bool:
    """Apply v3 facets before relevance scoring.  Empty filters do not exclude."""
    canonical = canonicalize_entry(entry, aliases=aliases)
    chip = _text(query.get("chip"))
    if chip:
        target = normalize_chip(chip, aliases)
        actual = canonical["scope"]["chip"]
        if query.get("exact_chip"):
            if actual != target:
                return False
        elif actual not in (target, "MULTI-CHIP"):
            return False
    source_kind = _text(query.get("source_kind"))
    if source_kind and canonical["source_kind"] != source_kind:
        return False
    validation_status = _text(query.get("validation_status"))
    if validation_status:
        values = {item.strip() for item in validation_status.split(",") if item.strip()}
        if canonical["validation_status"] not in values:
            return False
    elif canonical["validation_status"] == "failed" and not query.get("include_failed"):
        return False
    tag = _text(query.get("tag"))
    if tag:
        tags = {_text(item) for item in canonical.get("tags") or []}
        if tag not in tags and not any(item.startswith(tag + ":") for item in tags):
            return False
    legacy_format = query.get("legacy_format")
    if legacy_format is not None and bool(legacy_format) != bool(canonical["legacy_format"]):
        return False
    return True
