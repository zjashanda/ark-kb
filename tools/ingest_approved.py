"""把已批准候选机械入库到 ark-kb。

护栏：
- 只写 entries/*/*.jsonl
- 条目 id 必须是 kb-<type>-<12hex>（服务端 ENTRY_ID 正则）
- 必须带 entry.v2 完整字段，否则 8091 搜索会因 status 缺失而看不见
- 只 FF 合并，不 force
"""

import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ENTRY_ID = re.compile(r"^kb-(knowledge|method|run|bug)-[0-9a-f]{12}$")
TYPES = {"knowledge", "method", "run", "bug"}


def git_result(root: Path, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def git(root: Path, *args, check=True):
    r = git_result(root, *args)
    if check and r.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {(r.stderr or r.stdout)[:300]}")
    return (r.stdout or "").strip()


def sync_main(root: Path) -> None:
    fetched = git_result(root, "fetch", "--quiet", "origin", "main")
    if fetched.returncode != 0:
        raise SystemExit(f"git fetch origin main failed: {(fetched.stderr or fetched.stdout)[:300]}")
    local = git(root, "rev-parse", "main")
    remote = git(root, "rev-parse", "origin/main")
    if local == remote:
        return
    git(root, "checkout", "--quiet", "main")
    if git_result(root, "merge-base", "--is-ancestor", "main", "origin/main").returncode == 0:
        git(root, "merge", "--ff-only", "origin/main")
        print("fast-forwarded main to origin/main")
        return
    rebased = git_result(root, "rebase", "origin/main")
    if rebased.returncode != 0:
        git_result(root, "rebase", "--abort")
        raise SystemExit(f"git rebase origin/main failed: {(rebased.stderr or rebased.stdout)[:300]}")
    print("rebased local main onto origin/main")


def push_with_retry(root: Path, ref: str) -> None:
    last = None
    for attempt in range(1, 4):
        result = git_result(root, "push", "--quiet", "origin", ref)
        if result.returncode == 0:
            return
        last = (result.stderr or result.stdout or "").strip()
        if attempt < 3 and ref == "main":
            sync_main(root)
    raise SystemExit(f"git push origin {ref} failed after 3 attempts: {last[:300]}")


def load_candidate(path: Path, cid: str) -> dict:
    """同一 candidate_id 可能有多行（重复登记），以最后一行为准。"""
    found = None
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("candidate_id") == cid:
                found = row
    if found is None:
        raise SystemExit(f"candidate not found: {cid}")
    return found


def is_approved(cand: dict) -> bool:
    state = (cand.get("state") or cand.get("status") or "").upper()
    if state in ("MIKA_APPROVED", "APPROVED"):
        return True
    return any(
        str(d.get("decision", "")).lower() in ("approved", "approve", "merge")
        for d in (cand.get("decisions") or [])
    )


def slug(text) -> str:
    s = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "-", str(text or "")).strip("-").lower()
    return s or "general"


def build_entry(cand: dict) -> dict:
    packet = cand.get("packet") or {}
    src = packet.get("draft") or packet

    sha = cand.get("candidate_sha256") or ""
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise SystemExit(f"candidate_sha256 invalid: {sha!r}")

    ctype = (src.get("type") or "method").lower()
    if ctype not in TYPES:
        ctype = "knowledge"

    scope = src.get("scope") if isinstance(src.get("scope"), dict) else {}
    evidence = src.get("evidence") or []
    chip = scope.get("chip") or scope.get("device") or ""
    verified = any(isinstance(x, dict) and x.get("verified") for x in evidence)
    now = datetime.now(timezone.utc).isoformat()

    return {
        "schema": "entry.v2",
        "id": f"kb-{ctype}-{sha[:12]}",
        "type": ctype,
        "title": src.get("title") or cand["candidate_id"],
        "claim": src.get("claim") or "",
        "scope": scope,
        "evidence": evidence,
        "confidence": "high" if verified else "medium",
        "status": "active",
        "superseded_by": None,
        "source_skill": "noahsark-curator",
        "skill_ref": "ark-kb",
        "skill_version": "1.0.0",
        "module": ctype,
        "firmware_family": scope.get("firmware") or "",
        "topology": scope.get("device") or "",
        "routing_note": "",
        "created": now,
        "updated": now,
        "hits": 0,
        "validations": [],
        "tags": [t for t in (ctype, chip, scope.get("project")) if t],
        "scope_level": "capability",
        "scope_key": slug(f"{ctype}-{chip}"),
        "provenance": {
            "candidate_id": cand["candidate_id"],
            "candidate_sha256": sha,
            "source": "noahsark-knowledge",
            "promoted_at": now,
        },
    }


def mark_active(candidates_path: Path, cid: str, entry_id: str) -> None:
    """入库成功后把候选推进到 ACTIVE，避免看板/巡检把已入库当成待处理。"""
    if not candidates_path.exists():
        return
    rows = [json.loads(l) for l in candidates_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    now = datetime.now(timezone.utc).isoformat()
    changed = False
    for row in rows:
        if row.get("candidate_id") == cid:
            row["state"] = "ACTIVE"
            row["entry_id"] = entry_id
            row["updated_at"] = now
            changed = True
    if not changed:
        return
    tmp = candidates_path.with_suffix(candidates_path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    tmp.replace(candidates_path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kb-root", required=True, type=Path)
    ap.add_argument("--candidates", required=True, type=Path)
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--branch")
    ap.add_argument("--merge", action="store_true", help="提交后 FF 合并到 main")
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cand = load_candidate(args.candidates, args.candidate)
    if not is_approved(cand):
        raise SystemExit(
            f"candidate not approved: state={cand.get('state')!r} "
            f"decisions={len(cand.get('decisions') or [])}"
        )

    entry = build_entry(cand)
    if not ENTRY_ID.match(entry["id"]):
        raise SystemExit(f"bad entry id: {entry['id']}")

    target = args.kb_root / "entries" / entry["type"] / "entries.jsonl"
    print(f"entry {entry['id']} -> {target}")

    if args.dry_run:
        print(json.dumps(entry, ensure_ascii=False)[:500])
        return 0

    sync_main(args.kb_root)
    branch = args.branch or f"ingest/{cand['candidate_id']}"
    git(args.kb_root, "checkout", "--quiet", "main")
    git(args.kb_root, "checkout", "-B", branch)

    target.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    if target.exists():
        rows = [l for l in target.read_text(encoding="utf-8").splitlines() if l.strip()]

    replaced = False
    out = []
    for line in rows:
        cur = json.loads(line)
        if cur.get("id") == entry["id"]:
            out.append(json.dumps(entry, ensure_ascii=False))
            replaced = True
        else:
            out.append(line)
    if not replaced:
        out.append(json.dumps(entry, ensure_ascii=False))

    target.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    git(args.kb_root, "add", str(target.relative_to(args.kb_root)))
    git(args.kb_root, "-c", "user.name=bszT14", "-c", "user.email=bszt14@listenai.com",
        "commit", "-q", "-m", f"kb: promote {entry['id']} ({entry['type']})")

    changed = git(args.kb_root, "diff", "--name-only", "main..HEAD").splitlines()
    bad = [f for f in changed if not f.startswith("entries/")]
    if bad:
        raise SystemExit(f"whitelist violation: {bad}")
    print("changed", changed)

    if args.merge:
        git(args.kb_root, "checkout", "--quiet", "main")
        git(args.kb_root, "merge", "--ff-only", branch)
        print("merged ff -> main")
    if args.push:
        ref = "main" if args.merge else branch
        push_with_retry(args.kb_root, ref)
        print("pushed", ref)
        mark_active(args.candidates, cand["candidate_id"], entry["id"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
