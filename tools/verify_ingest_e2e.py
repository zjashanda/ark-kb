"""知识链路端到端自检（假成功告警）。

只做断言，不做执行：执行与审计分离。
断言项：
  1) 每个「已批准」候选都能被 8091 按 ID 取到（/v1/entries/<id> == 200）
  2) 该条目能被搜索命中（/v1/search）
  3) /healthz: freshness == fresh、degraded 为空
  4) /healthz commit == ark-kb 镜像 HEAD（防 commit 变了但索引没 reload）

退出码：0 全部通过；1 存在失败；2 运行错误（如服务不可达）。
"""

import argparse
import json
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TYPES = {"knowledge", "method", "run", "bug"}
APPROVED_STATES = {"MIKA_APPROVED", "APPROVED"}


def http_json(url, token=None, timeout=20):
    req = urllib.request.Request(url)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except Exception:
        return -1, None


def load_candidates(path: Path):
    rows = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def last_wins(rows):
    out = {}
    for row in rows:
        cid = row.get("candidate_id")
        if cid:
            out[cid] = row
    return out


def is_approved(row):
    state = (row.get("state") or row.get("status") or "").upper()
    if state in APPROVED_STATES:
        return True
    return any(
        str(d.get("decision", "")).lower() in ("approved", "approve", "merge")
        for d in (row.get("decisions") or [])
    )


def entry_of(row):
    packet = row.get("packet") or {}
    src = packet.get("draft") or packet
    ctype = (src.get("type") or "knowledge").lower()
    ctype = ctype if ctype in TYPES else "knowledge"
    sha = row.get("candidate_sha256") or ""
    return f"kb-{ctype}-{sha[:12]}", src


def pick_keyword(title):
    parts = re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9._-]{3,}", title or "")
    parts.sort(key=len, reverse=True)
    return parts[0] if parts else ""


def mirror_head(kb_root):
    try:
        out = subprocess.run(
            ["git", "-C", str(kb_root), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=15,
        )
        return out.stdout.strip() or None
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", required=True, type=Path)
    ap.add_argument("--base-url", default="http://127.0.0.1:8091")
    ap.add_argument("--token-file", type=Path)
    ap.add_argument("--kb-root", type=Path, help="8091 的镜像工作树，用于核对 commit")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    token = None
    if args.token_file and args.token_file.exists():
        token = args.token_file.read_text(encoding="ascii", errors="replace").strip()

    base = args.base_url.rstrip("/")
    code, health = http_json(base + "/healthz")
    if code != 200 or not isinstance(health, dict):
        print(f"FATAL 8091 /healthz 不可用 code={code}", file=sys.stderr)
        return 2

    head = mirror_head(args.kb_root) if args.kb_root else None
    problems = []

    if health.get("freshness") != "fresh":
        problems.append(f"freshness={health.get('freshness')}")
    if health.get("degraded"):
        problems.append(f"degraded={health.get('degraded')}")
    if head and health.get("commit") != head:
        problems.append(f"commit 不一致 healthz={str(health.get('commit'))[:12]} mirror={head[:12]}")

    rows = last_wins(load_candidates(args.candidates))
    approved = [(cid, r) for cid, r in rows.items() if is_approved(r)]

    results = []
    for cid, row in approved:
        eid, src = entry_of(row)
        title = src.get("title") or ""
        code_e, _ = http_json(base + "/v1/entries/" + eid, token=token)
        kw = pick_keyword(title)
        hit_ids = []
        if kw:
            code_s, data = http_json(base + "/v1/search?q=" + urllib.parse.quote(kw) + "&limit=10")
            if code_s == 200 and isinstance(data, dict):
                for h in (data.get("hits") or []):
                    entry = h.get("entry") if isinstance(h, dict) else None
                    eid_hit = (entry or h or {}).get("id") if isinstance(h, dict) else None
                    if eid_hit:
                        hit_ids.append(eid_hit)
        ok_entry = code_e == 200
        ok_search = eid in hit_ids
        results.append({
            "candidate_id": cid,
            "entry_id": eid,
            "entry_status": code_e,
            "entry_ok": ok_entry,
            "search_keyword": kw,
            "search_ok": ok_search,
            "title": title[:60],
        })
        if not ok_entry:
            problems.append(f"{eid} 取不到 (HTTP {code_e})")
        if kw and not ok_search:
            problems.append(f"{eid} 搜索未命中 (q={kw})")

    summary = {
        "ok": not problems,
        "health": {
            "entries": health.get("entries"),
            "commit": health.get("commit"),
            "freshness": health.get("freshness"),
            "degraded": health.get("degraded"),
            "mirror_head": head,
        },
        "approved": len(approved),
        "checked": results,
        "problems": problems,
    }

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        h = summary["health"]
        print("=== 知识链路端到端自检 ===")
        print(f"entries={h['entries']}  commit={str(h['commit'])[:12]}  freshness={h['freshness']}  degraded={h['degraded']}")
        print(f"已批准候选 {len(approved)} 条：")
        for r in results:
            state = "OK  " if (r["entry_ok"] and r["search_ok"]) else "FAIL"
            print(f"  {state} {r['entry_id']:<34} entry={r['entry_status']} search={r['search_ok']}  {r['title'][:40]}")
        if problems:
            print("\n问题：")
            for p in problems:
                print("  -", p)
        print("\n结论：" + ("PASS" if not problems else f"FAIL ({len(problems)} 项)"))

    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
