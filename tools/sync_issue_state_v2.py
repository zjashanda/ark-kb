"""Issue 状态同步（只读事实 → 改状态，不创建 Issue）。

唯一的写作者是编修：登记候选时必须同时建好带全文的 Issue。
本工具只做三件事：
  1 标题标签与事实对齐
  2 属性「审核状态」对齐
  3 Issue 状态对齐

发现以下问题只报错、不修补（交回编修处理）：
  - 候选没有 Issue
  - Issue 正文过短（< 400 字，人不具备审核条件）

退出码：0 一致；1 有不一致或缺陷。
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
MIN_BODY = 400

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


def entry_of(row):
    packet = row.get("packet") or {}
    src = packet.get("draft") or packet
    t = (src.get("type") or "knowledge").lower()
    t = t if t in TYPES else "knowledge"
    return f"kb-{t}-{(row.get('candidate_sha256') or '')[:12]}", src, packet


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
    if decisions or (row.get("state") or "").upper() in ("MIKA_APPROVED", "APPROVED",
                                                         "COMMITTING", "INDEXING", "ACTIVE"):
        return "APPROVED"
    return "READY_FOR_MIKA"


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
    fixes, problems = [], []
    for cid, row in cands.items():
        eid, src, packet = entry_of(row)
        exists = entry_exists(eid)
        if exists is None:
            raise SystemExit("8091 不可达")
        fact = fact_state(row, exists)
        hex8 = cid[5:13]

        issue = by_hex.get(hex8)
        if issue is None:
            prov = packet.get("provenance") or {}
            key = "/".join(str(prov.get(k)) for k in ("node", "task", "run") if prov.get(k))
            if key:
                issue = next((x for x in issues if key in (x.get("title") or "")), None)
        if issue is None:
            issue = next((x for x in issues if cid in (x.get("description") or "")), None)

        if issue is None:
            # 历史归档/驳回条目不必有 Issue；只有仍在流程中的才必须有单
            if fact in ("READY_FOR_MIKA", "APPROVED"):
                problems.append(("CANDIDATE_WITHOUT_ISSUE", f"{cid} 无 Issue，编修需补建"))
            continue
        if issue.get("status") not in ("done", "cancelled") and \
                len(issue.get("description") or "") < MIN_BODY:
            problems.append(("SHORT_BODY", f"NOAH-{issue.get('number')} 正文 < {MIN_BODY} 字"))

        tag, prop, status = TARGET[fact]
        cur = HEX.match(issue.get("title") or "")
        cur_tag = cur.group(1) if cur else ""
        if cur_tag != tag or issue.get("status") != status:
            fixes.append((issue, cid, eid, fact, src.get("title") or cid))

    print(f"状态待同步 {len(fixes)} 条，问题 {len(problems)} 条")
    for issue, cid, eid, fact, title in fixes:
        tag, _, status = TARGET[fact]
        cur = HEX.match(issue.get("title") or "")
        print(f"  NOAH-{issue.get('number'):<5} {cur.group(1) if cur else '?'}/{issue.get('status')}"
              f" -> {tag}/{status}  {eid}")
    for code, msg in problems:
        print(f"  [{code}] {msg}")

    if args.apply:
        for issue, cid, eid, fact, title in fixes:
            tag, prop, status = TARGET[fact]
            iid = issue["id"]
            cli("issue", "update", iid, "--title", retitle(tag, cid[5:13], title))
            cli("issue", "property", "set", iid, "--name", "审核状态", "--value", prop)
            if issue.get("status") != status:
                cli("issue", "status", iid, status)
        print(f"已同步 {len(fixes)} 条")
    elif fixes or problems:
        print("dry-run（加 --apply 执行；问题项不会被修补）")

    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
