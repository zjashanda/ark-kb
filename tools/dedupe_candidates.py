"""候选去重治理。

同一 candidate_id 可能被重复登记（READY_FOR_MIKA + MIKA_APPROVED 各一行）。
归并规则：
  - 每个 candidate_id 保留一条；
  - 生存者按 (有无 decisions, decisions 数, state 强度) 取最大；
  - decisions 按 (actor, decision, at) 去重合并；
  - packet 以生存者为主，缺失键用其他记录补齐；
  - created_at 取最早；
  - 保持首次出现的顺序。

默认 dry-run，`--apply` 才写盘；写盘前自动备份。
"""

import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

STATE_RANK = {"ACTIVE": 6, "INDEXING": 5, "COMMITTED": 5, "MIKA_APPROVED": 4, "APPROVED": 4, "READY_FOR_MIKA": 2}

# A later append-only revision often carries a link that the first draft lacks
# (review_request_id is written by link_review).  Dedupe must preserve those
# facts instead of letting the first row win by tie-break order.
MISSING_FILL_KEYS = (
    "review_request_id",
    "promotion_id",
    "entry_id",
    "batch_id",
    "group_id",
    "snapshot_id",
    "snapshot_sha256",
    "trace_id",
    "source_kind",
    "asset_id",
    "asset_version_id",
    "basis_batch_ids",
    "used_file_refs",
    "candidate_key",
    "candidate_revision",
    "curator",
)


def rank(row):
    decisions = row.get("decisions") or []
    state = (row.get("state") or row.get("status") or "").upper()
    return (1 if decisions else 0, len(decisions), STATE_RANK.get(state, 0))


def merge_decisions(rows):
    seen, out = set(), []
    for row in rows:
        for d in (row.get("decisions") or []):
            key = json.dumps(
                [d.get("actor"), d.get("decision"), d.get("at") or d.get("created_at")],
                ensure_ascii=False, sort_keys=True,
            )
            if key not in seen:
                seen.add(key)
                out.append(d)
    return out


def merge_packet(survivor, others):
    packet = dict(survivor.get("packet") or {})
    for other in others:
        for k, v in (other.get("packet") or {}).items():
            if k not in packet or packet[k] in (None, "", [], {}):
                packet[k] = v
    return packet


def merge_missing(survivor, others):
    """Keep the strongest row, but never drop links held by a later revision."""
    item = dict(survivor)
    for key in MISSING_FILL_KEYS:
        if item.get(key) not in (None, "", [], {}):
            continue
        for other in others:
            value = other.get(key)
            if value not in (None, "", [], {}):
                item[key] = value
                break
    return item


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", required=True, type=Path)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    path = args.candidates
    rows = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rows.append(json.loads(line))

    order, groups = [], {}
    for row in rows:
        cid = row.get("candidate_id")
        if not cid:
            continue
        if cid not in groups:
            order.append(cid)
            groups[cid] = []
        groups[cid].append(row)

    merged, changed = [], 0
    for cid in order:
        group = groups[cid]
        survivor = max(group, key=rank)
        if len(group) > 1:
            changed += 1
        item = merge_missing(survivor, [g for g in group if g is not survivor])
        item["decisions"] = merge_decisions(group)
        item["packet"] = merge_packet(survivor, [g for g in group if g is not survivor])
        created = [g.get("created_at") for g in group if g.get("created_at")]
        if created:
            item["created_at"] = min(created)
        merged.append(item)

    print(f"rows {len(rows)} -> {len(merged)}  (groups merged: {changed})")
    for cid in order:
        group = groups[cid]
        if len(group) > 1:
            states = [f"{g.get('state') or g.get('status')}({len(g.get('decisions') or [])})" for g in group]
            print(f"  {cid}: {' + '.join(states)} -> {merged[order.index(cid)].get('state')}")

    if not args.apply:
        print("dry-run：未写盘（加 --apply 执行）")
        return 0

    if len(merged) == len(rows):
        print("无重复，无需写盘")
        return 0

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    backup = path.with_suffix(path.suffix + f".bak-dedupe-{stamp}")
    shutil.copy2(path, backup)
    print("backup:", backup)

    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        for item in merged:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")
    tmp.replace(path)
    print(f"written: {path}  lines={len(merged)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
