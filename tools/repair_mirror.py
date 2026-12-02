"""修复 8091 镜像与 origin/main 的分叉。

背景：镜像是只读派生状态，应由 sync 做 fast-forward。
但 agent 若直接在镜像工作树里 commit，就会分叉，sync 的 ff-only 会 503。

修复策略（无损）：
  1) 找出镜像独有的条目（按 entry id）；
  2) 把这些条目搬到 promotion 工作副本，提交并 push 到 origin；
  3) 再把镜像 reset 到 origin/main。

默认 dry-run，--apply 执行。退出码 0 正常，1 有未处理异常。
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ENTRY_FILES = ("knowledge", "method", "bug", "run", "asset")


def git(repo, *args, check=True):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} @ {repo} failed: {(r.stderr or r.stdout)[:300]}")
    return (r.stdout or "").strip()


def read_entries(repo, ref):
    """返回 {entry_id: line}"""
    out = {}
    for t in ENTRY_FILES:
        r = subprocess.run(
            ["git", "-C", str(repo), "show", f"{ref}:entries/{t}/entries.jsonl"],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            continue
        for line in r.stdout.splitlines():
            if not line.strip():
                continue
            try:
                out[json.loads(line)["id"]] = line
            except Exception:
                continue
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mirror", required=True, type=Path)
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    mirror, work = args.mirror, args.work
    if not (mirror / ".git").exists() or not (work / ".git").exists():
        print("mirror 或 work 不是 git 工作树", file=sys.stderr)
        return 1

    git(mirror, "fetch", "--quiet", "origin", "main")
    git(work, "fetch", "--quiet", "origin", "main")

    mirror_entries = read_entries(mirror, "HEAD")
    origin_entries = read_entries(work, "origin/main")
    only_mirror = {k: v for k, v in mirror_entries.items() if k not in origin_entries}

    ahead = git(mirror, "rev-list", "--count", "origin/main..HEAD")
    behind = git(mirror, "rev-list", "--count", "HEAD..origin/main")
    print(f"mirror ahead={ahead} behind={behind}  entries_only_on_mirror={len(only_mirror)}")
    for k in only_mirror:
        print("  unique:", k)

    if not only_mirror:
        if args.apply and ahead != "0":
            git(mirror, "reset", "--hard", "--quiet", "origin/main")
            print("mirror reset -> origin/main")
        else:
            print("无需搬运（dry-run 或已一致）")
        return 0

    if not args.apply:
        print("dry-run：将把上述条目搬到 work 并 push，然后 reset 镜像")
        return 0

    # 1) work 对齐 origin/main
    dirty = git(work, "status", "--porcelain")
    if dirty:
        print("work 工作树不干净，先中止：\n" + dirty, file=sys.stderr)
        return 1
    git(work, "checkout", "--quiet", "main")
    git(work, "reset", "--hard", "--quiet", "origin/main")

    # 2) 按 type 分桶写入
    buckets = {}
    for eid, line in only_mirror.items():
        try:
            etype = json.loads(line).get("type") or "knowledge"
        except Exception:
            etype = "knowledge"
        if etype not in ENTRY_FILES:
            etype = "knowledge"
        buckets.setdefault(etype, []).append(line)

    for etype, lines in buckets.items():
        path = work / "entries" / etype / "entries.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        have = set()
        for l in existing:
            if l.strip():
                try:
                    have.add(json.loads(l)["id"])
                except Exception:
                    pass
        added = 0
        for line in lines:
            eid = json.loads(line)["id"]
            if eid not in have:
                existing.append(line)
                added += 1
        path.write_text("\n".join(existing) + "\n", encoding="utf-8", newline="\n")
        print(f"  work/entries/{etype}: +{added}")

    git(work, "add", "entries")
    git(work, "-c", "user.name=bszT14", "-c", "user.email=bszt14@listenai.com",
        "commit", "-q", "-m", "kb: rescue entries committed directly into 8091 mirror")
    git(work, "push", "--quiet", "origin", "main")
    print("pushed rescued entries")

    # 3) 镜像归位
    git(mirror, "fetch", "--quiet", "origin", "main")
    git(mirror, "reset", "--hard", "--quiet", "origin/main")
    print("mirror reset -> origin/main:", git(mirror, "rev-parse", "--short", "HEAD"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
