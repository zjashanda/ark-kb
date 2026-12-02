"""状态投影：把唯一事实源投影到平台 Issue。

事实源：L2 候选状态（candidates.jsonl）+ L3 条目是否存在（8091 /v1/entries）。
Issue 只是投影，永远不是事实。

投影：标题标签、属性「审核状态」、Issue 状态。
补建：只对「待审」且无 Issue 的候选补建（需要人审批才建）。
匹配：标题 hex → 标题里的 node/task/run 路径。幂等，默认 dry-run。
"""

import argparse
import json
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

WS = "66f56c0f-69cd-43ef-b7c6-c582889dd600"
PROJECT = "4fc47d41-dade-429d-b55a-c7b4798d56f4"
BASE = "http://127.0.0.1:8091"
TYPES = {"knowledge", "method", "run", "bug"}
HEX = re.compile(r"^\s*\[([^\]]+)\]\s*([0-9a-f]{8})\b")

TARGET = {
    "READY_FOR_MIKA": ("待审", "待审", "todo"),
    "APPROVED": ("已批准", "已批准", "in_review"),
    "ARCHIVED": ("已归档", "已归档", "done"),
    "REJECTED": ("已驳回", "已驳回", "cancelled"),
}


def cli(*args, timeout=90):
    r = subprocess.run(["/usr/local/bin/multica", "--workspace-id", WS, *args],
                       capture_output=True, text=True, timeout=timeout)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def load_candidates(path):
    last = {}
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                r = json.loads(line)
                last[r.get("candidate_id")] = r
    return last


def entry_and_src(row):
    packet = row.get("packet") or {}
    src = packet.get("draft") or packet
    ctype = (src.get("type") or "knowledge").lower()
    ctype = ctype if ctype in TYPES else "knowledge"
    sha = row.get("candidate_sha256") or ""
    return f"kb-{ctype}-{sha[:12]}", src, packet


def entry_exists(eid):
    try:
        with urllib.request.urlopen(BASE + "/v1/entries/" + eid, timeout=15) as r:
            return r.status == 200
    except urllib.error.HTTPError:
        return False
    except Exception:
        return None


def fact_state(row, exists):
    decisions = row.get("decisions") or []
    if any(str(d.get("decision", "")).lower() in ("rejected", "reject") for d in decisions):
        return "REJECTED"
    if exists:
        return "ARCHIVED"
    state = (row.get("state") or "").upper()
    if state in ("MIKA_APPROVED", "APPROVED", "COMMITTING", "INDEXING", "ACTIVE") or decisions:
        return "APPROVED"
    return "READY_FOR_MIKA"


def run_key(packet):
    prov = packet.get("provenance") or {}
    node, task, run = prov.get("node"), prov.get("task"), prov.get("run")
    if node and task and run:
        return f"{node}/{task}/{run}"
    return None


def retitle(tag, hex8, title):
    body = title.strip()
    if HEX.match(body) and " · " in body:
        body = body.split(" · ", 1)[1]
    return f"[{tag}] {hex8} · {body}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", required=True, type=Path)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    rc, out, err = cli("issue", "list", "--project", PROJECT, "--limit", "100", "--output", "json")
    if rc != 0:
        raise SystemExit(f"issue list failed: {err[:200]}")
    i = min([p for p in (out.find("["), out.find("{")) if p >= 0] or [0])
    data = json.loads(out[i:])
    if isinstance(data, dict):
        for k in ("issues", "items", "data", "results"):
            if isinstance(data.get(k), list):
                data = data[k]
                break
    issues = [x for x in data if isinstance(x, dict)]

    by_hex = {}
    for issue in issues:
        m = HEX.match(issue.get("title") or "")
        if m:
            by_hex.setdefault(m.group(2), issue)

    cands = load_candidates(args.candidates)
    actions, skipped = [], []
    for cid, row in cands.items():
        eid, src, packet = entry_and_src(row)
        exists = entry_exists(eid)
        if exists is None:
            raise SystemExit("8091 不可达")
        fact = fact_state(row, exists)
        hex8 = cid[5:13]
        key = run_key(packet)

        issue = by_hex.get(hex8)
        if issue is None and key:
            issue = next((x for x in issues if key in (x.get("title") or "")), None)
        if issue is None:
            if fact == "READY_FOR_MIKA":
                actions.append(("create", cid, eid, fact, src.get("title") or cid, None))
            else:
                skipped.append((cid, fact, eid))
            continue

        cur = HEX.match(issue.get("title") or "")
        cur_tag = cur.group(1) if cur else ""
        tag, _, status = TARGET[fact]
        if cur_tag != tag or issue.get("status") != status:
            actions.append(("update", cid, eid, fact, src.get("title") or cid, issue))

    print(f"需投影 {len(actions)} 条，跳过 {len(skipped)} 条")
    for kind, cid, eid, fact, title, issue in actions:
        tag, _, status = TARGET[fact]
        num = f"NOAH-{issue.get('number')}" if issue else "NEW"
        cur = HEX.match(issue.get("title") or "") if issue else None
        detail = (f"{cur.group(1) if cur else '?'}/{issue.get('status')} -> {tag}/{status}"
                  if issue else "补建")
        print(f"  {kind:7} {num:10} {eid:32} {detail}")
    for cid, fact, eid in skipped:
        print(f"  skip    {'-':10} {eid:32} {fact} 无 Issue，不补建")

    if not args.apply:
        print("dry-run（加 --apply 执行）")
        return 0

    created = updated = 0
    for kind, cid, eid, fact, title, issue in actions:
        tag, prop, status = TARGET[fact]
        hex8 = cid[5:13]
        if kind == "create":
            desc = (f"## 候选\n\n- candidate_id: `{cid}`\n- entry_id: `{eid}`\n"
                    f"- 事实状态: `{fact}`\n")
            Path("/tmp/_proj.md").write_text(desc, encoding="utf-8")
            rc1, o1, _ = cli("issue", "create", "--project", PROJECT,
                             "--title", retitle(tag, hex8, title),
                             "--description-file", "/tmp/_proj.md", "--allow-external-file")
            if rc1 == 0:
                j = min([p for p in (o1.find("["), o1.find("{")) if p >= 0] or [0])
                try:
                    new_id = json.loads(o1[j:]).get("id")
                except Exception:
                    new_id = None
                if new_id:
                    cli("issue", "property", "set", new_id, "--name", "审核状态", "--value", prop)
                created += 1
            continue
        iid = issue["id"]
        cli("issue", "update", iid, "--title", retitle(tag, hex8, title))
        cli("issue", "property", "set", iid, "--name", "审核状态", "--value", prop)
        if issue.get("status") != status:
            cli("issue", "status", iid, status)
        updated += 1

    print(f"完成：补建 {created} / 更新 {updated}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
