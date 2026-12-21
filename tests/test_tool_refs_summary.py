from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import kb  # noqa: E402

TOOL_REF = {
    "kind": "tool",
    "id": "arcs-cskburn",
    "tier": "burner",
    "version": "2.0.9",
    "sha256": "2a875d41f13a6226e663e74641a0e3bd898aa283bd9b63a476036398023d81e0",
    "bytes": 464488,
    "platform": "linux-x86_64",
    "oss_key": "noahsark/assets/blobs/2a/x/cskburn",
    "usage": "cskburn -C arcs -s {port} -b {baud} --verify-all {addr} {image} --unlock",
}

ENTRY = {
    "schema": "entry.v3",
    "id": "kb-knowledge-ttttttttttt1",
    "type": "knowledge",
    "title": "arcs cskburn burn plan",
    "claim": "burn via cskburn",
    "source_kind": "document",
    "validation_status": "verified",
    "status": "active",
    "scope": {"chip": "CSK6012", "device": "dooya", "project": "dooya",
              "firmware": "fw1", "platform": "aitest000"},
    "tool_refs": [dict(TOOL_REF)],
}


class SummarizeToolRefsTests(unittest.TestCase):
    def test_summary_keeps_tool_refs(self) -> None:
        summary = kb.summarize_entry(dict(ENTRY), 3)
        self.assertEqual(summary["tool_refs"], [TOOL_REF])

    def test_summary_falls_back_to_entry_when_canonical_drops_them(self) -> None:
        from unittest import mock

        dropped = {key: value for key, value in ENTRY.items() if key != "tool_refs"}
        with mock.patch.object(kb.knowledge_canonical, "canonicalize_entry", return_value=dropped):
            summary = kb.summarize_entry(dict(ENTRY), 3)
        self.assertEqual(summary["tool_refs"], [TOOL_REF])


if __name__ == "__main__":
    unittest.main()
