import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import knowledge_canonical as canonical  # noqa: E402


def legacy_entry(**overrides):
    entry = {
        "schema": "entry.v1",
        "id": "kb-method-aaaaaaaaaaa1",
        "type": "method",
        "title": "legacy",
        "claim": "legacy claim",
        "scope": {"device": None, "project": "NoahsArk", "firmware": None,
                  "platform": "linux"},
        "tags": ["chip:CSK6+ASR"],
        "status": "active",
        "confidence": "high",
        "hits": 1,
        "created": "2026-01-01",
    }
    entry.update(overrides)
    return entry


def v3_entry(**overrides):
    entry = {
        "schema": "entry.v3",
        "id": "kb-knowledge-bbbbbbbbbbb2",
        "type": "knowledge",
        "title": "v3",
        "claim": "v3 claim",
        "scope": {"chip": "CSK7+HISI", "device": "bsd14", "project": "midea",
                  "firmware": "1.0", "platform": "hisi"},
        "source_kind": "document",
        "validation_status": "partially_verified",
        "validation_refs": [{"validation_id": "val-1", "kind": "document-review",
                             "status": "partial", "uri": "ark://x"}],
        "tags": ["chip:CSK7+HISI", "project:midea"],
        "status": "active",
        "confidence": "medium",
        "hits": 2,
        "created": "2026-02-01",
    }
    entry.update(overrides)
    return entry


class CanonicalEntryTests(unittest.TestCase):
    def test_legacy_entry_gets_navs_without_becoming_verified(self):
        view = canonical.canonicalize_entry(legacy_entry())
        self.assertTrue(view["legacy_format"])
        self.assertEqual(view["legacy_reason"], "entry_schema_v1")
        self.assertEqual(view["source_kind"], canonical.NA_SOURCE_KIND)
        self.assertEqual(view["validation_status"], "not_recorded")
        self.assertEqual(view["scope"]["chip"], "CSK6+ASR582X")
        self.assertEqual(view["scope"]["firmware"], canonical.NA_FIRMWARE)
        self.assertEqual(view["confidence"], "high")
        self.assertNotEqual(view["validation_status"], "verified")

    def test_v3_entry_keeps_scope_and_validation_facts(self):
        view = canonical.canonicalize_entry(v3_entry())
        self.assertFalse(view["legacy_format"])
        self.assertEqual(view["scope"]["chip"], "CSK7+WS63/Hi3863")
        self.assertEqual(view["validation_status"], "partially_verified")
        self.assertEqual(len(view["validation_refs"]), 1)

    def test_chip_filter_accepts_alias_and_multi_chip(self):
        alias = {"chip": "CSK6+ASR"}
        self.assertTrue(canonical.filter_entry(legacy_entry(), alias))
        multi = legacy_entry(tags=["chip:MULTI-CHIP"])
        self.assertTrue(canonical.filter_entry(multi, alias))
        self.assertFalse(canonical.filter_entry(multi, {"chip": "CSK6+ASR", "exact_chip": True}))

    def test_failed_validation_is_hidden_unless_requested(self):
        failed = v3_entry(validation_status="failed")
        self.assertFalse(canonical.filter_entry(failed, {}))
        self.assertTrue(canonical.filter_entry(failed, {"include_failed": True}))
        self.assertTrue(canonical.filter_entry(failed, {"validation_status": "failed"}))

    def test_tag_filter_supports_namespace_prefix(self):
        self.assertTrue(canonical.filter_entry(v3_entry(), {"tag": "project:midea"}))
        self.assertTrue(canonical.filter_entry(v3_entry(), {"tag": "project"}))
        self.assertFalse(canonical.filter_entry(v3_entry(), {"tag": "project:other"}))

    def test_sort_prefers_verified_then_active_and_penalizes_legacy(self):
        verified = canonical.canonicalize_entry(
            v3_entry(validation_status="verified", validation_refs=[{"id": "v"}]))
        partial = canonical.canonicalize_entry(v3_entry(validation_status="partially_verified"))
        legacy = canonical.canonicalize_entry(legacy_entry())
        self.assertGreater(canonical.sort_key(10, verified), canonical.sort_key(10, partial))
        self.assertGreater(canonical.sort_key(10, partial), canonical.sort_key(10, legacy))
        pending = canonical.canonicalize_entry(v3_entry(status="pending"))
        self.assertGreater(canonical.sort_key(10, partial), canonical.sort_key(10, pending))


if __name__ == "__main__":
    unittest.main()
