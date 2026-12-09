"""dedupe_candidates 单测：合并重复候选时不能丢 review/promotion 链接。"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "dedupe_candidates.py"


class DedupeCandidateTests(unittest.TestCase):
    def test_review_link_survives_dedupe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "candidates.jsonl"
            rows = [
                {
                    "candidate_id": "cand-1",
                    "candidate_sha256": "a" * 64,
                    "state": "READY_FOR_MIKA",
                    "created_at": "2026-12-09 17:59:41",
                    "packet": {"title": "t"},
                    "decisions": [],
                    "review_request_id": None,
                },
                {
                    "candidate_id": "cand-1",
                    "candidate_sha256": "a" * 64,
                    "state": "READY_FOR_MIKA",
                    "created_at": "2026-12-09 17:59:41",
                    "packet": {"title": "t"},
                    "decisions": [],
                    "review_request_id": "rev-abc",
                    "trace_id": "trc-" + "1" * 32,
                },
            ]
            path.write_text(
                "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(TOOL), "--candidates", str(path), "--apply"],
                text=True,
                capture_output=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            merged = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(merged), 1)
            self.assertEqual(merged[0]["review_request_id"], "rev-abc")
            self.assertEqual(merged[0]["trace_id"], "trc-" + "1" * 32)


if __name__ == "__main__":
    unittest.main()
