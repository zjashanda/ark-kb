import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import kb  # noqa: E402
import knowledge_canonical  # noqa: E402


def entry_v3():
    return {
        "schema": "entry.v3",
        "id": "kb-knowledge-aaaaaaaaaaa1",
        "type": "knowledge",
        "scope": {"chip": "CSK6+ASR582X", "device": "bsd14", "project": "midea",
                  "firmware": "1.2.3", "platform": "asr"},
        "title": "音量边界",
        "claim": "越界时回到中间档。",
        "evidence": [{"kind": "file", "ref": "docs/a.md", "sha256": "a" * 64,
                      "verified": True}],
        "confidence": "medium",
        "status": "active",
        "superseded_by": None,
        "source_skill": "ark-kb",
        "created": "2026-12-14T10:00:00Z",
        "updated": "2026-12-14T10:00:00Z",
        "hits": 0,
        "source_kind": "document",
        "validation_status": "not_verified",
        "validation_refs": [],
    }


def candidate_v3():
    return {
        "schema": "ark.knowledge-candidate.v3",
        "type": "knowledge",
        "title": "音量边界",
        "claim": "越界时回到中间档。",
        "scope": {"chip": "CSK6+ASR582X", "device": "bsd14", "project": "midea",
                  "firmware": "1.2.3", "platform": "asr"},
        "source_kind": "document",
        "validation_status": "partially_verified",
        "validation_refs": [{"validation_id": "val-1", "kind": "document-review",
                             "status": "partial", "uri": "ark://docs/a.md"}],
        "provenance": {"kind": "knowledge_group", "group_id": "kg-1",
                       "snapshot_id": "snap-1", "node": "pvm1005"},
        "evidence": [{"storage_uri": "ark://blobs/midea/" + "b" * 64,
                      "bytes": 12, "sha256": "b" * 64, "verified": True}],
        "value_score": 8,
    }


class V3SchemaTests(unittest.TestCase):
    def test_entry_v3_valid_and_requires_source_kind(self):
        schema = kb.load_schema(REPO, "entry.v3.json")
        self.assertEqual(kb.validate(entry_v3(), schema), [])
        broken = entry_v3()
        broken.pop("source_kind")
        self.assertTrue(kb.validate(broken, schema))

    def test_entry_v3_accepts_promotion_producer_fields(self):
        schema = kb.load_schema(REPO, "entry.v3.json")
        producer = entry_v3()
        producer.update({
            "source_kind_registered": True,
            "knowledge_form": "runbook",
            "knowledge_form_registered": True,
            "source_kind_policy_version": "2026-12-17.1",
        })
        self.assertEqual(kb.validate(producer, schema), [])
        for name in ("source_kind_registered", "knowledge_form",
                     "knowledge_form_registered", "source_kind_policy_version"):
            self.assertIn(name, schema["properties"])

    def test_candidate_v3_valid_and_validation_ref_shape(self):
        schema = kb.load_schema(REPO, "candidate.v3.json")
        self.assertEqual(kb.validate(candidate_v3(), schema), [])
        broken = candidate_v3()
        broken["validation_refs"] = [{"uri": "ark://x"}]
        self.assertTrue(kb.validate(broken, schema))

    def test_canonical_view_matches_schema(self):
        schema = kb.load_schema(REPO, "canonical-entry.v1.json")
        view = knowledge_canonical.canonicalize_entry(entry_v3())
        self.assertEqual(kb.validate(view, schema), [])


    def test_candidate_gap_fields_declared(self):
        import json
        schema = json.loads((REPO / "schema" / "candidate.v3.json").read_text(encoding="utf-8"))
        props = schema["properties"]
        self.assertIn("extraction_gaps", props)
        self.assertIn("inventory", props)
        gap_kinds = props["extraction_gaps"]["items"]["properties"]["kind"]["enum"]
        self.assertEqual(
            gap_kinds,
            ["evidence_insufficient", "content_conflict", "untrusted_source",
             "sensitive", "no_reuse_value", "other"],
        )
        statuses = props["inventory"]["items"]["properties"]["status"]["enum"]
        self.assertEqual(
            statuses,
            ["uploaded", "asset_reused", "reference_only",
             "pending_missing", "security_excluded"],
        )


if __name__ == "__main__":
    unittest.main()
