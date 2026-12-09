# 入库契约：候选 → ark-kb → 8091

> 适用范围：翰林院·bszT14 质检通过、且已获人工（用户 / Mika）批准的候选，写入 ark-kb 的 `entries/*/*.jsonl` 并被 8091 检索到。
> 本文件是**唯一真源**。任何与临时脚本、聊天记录冲突的地方，以本文件为准。

## 1. 唯一入口

```bash
python3 tools/ingest_approved.py \
  --kb-root <ark-kb work tree> \
  --candidates <candidates.jsonl> \
  --candidate cand-<20hex> \
  --merge --push
```

- **禁止**再使用 `promote-approved-receipt.py`：它调用 `kb.py record --promotion-approval/actor/message`，而 `kb.py` 从未实现这些参数，ark-kb 仓库内 `promotion` 零命中。该脚本是历史遗留孤儿。
- 允许 `--dry-run` 预览条目 JSON 与目标路径。
- `--merge` 只做 `git merge --ff-only`；`--push` 只推 `main`。

## 2. 条目 ID 规则（硬约束）

```text
id = kb-<type>-<candidate_sha256 前 12 位>
type ∈ {knowledge, method, run, bug}
```

8091 服务端校验：`^kb-(knowledge|method|run|bug)-[0-9a-f]{12}$`。

- 用**完整 32 位** sha 或 `candidate_id` 当 ID → `400 invalid_entry_id`。
- 候选 `type=policy` 必须映射为 `knowledge`（服务端不认 `policy`）。

## 3. 必填字段（entry.v2 最小集）

```json
{
  "schema": "entry.v2",
  "id": "kb-method-<12hex>",
  "type": "method",
  "title": "…",
  "claim": "…",
  "scope": {"chip": "…", "device": "…", "firmware": "…", "project": "…"},
  "evidence": [{"uri": "…", "bytes": 0, "sha256": "…", "verified": false}],
  "status": "active",
  "confidence": "high | medium",
  "superseded_by": null,
  "source_skill": "noahsark-curator",
  "skill_ref": "ark-kb",
  "skill_version": "1.0.0",
  "module": "<type>",
  "firmware_family": "…",
  "topology": "…",
  "routing_note": "",
  "created": "<iso8601>",
  "updated": "<iso8601>",
  "hits": 0,
  "validations": [],
  "tags": ["…"],
  "scope_level": "capability",
  "scope_key": "<slug>",
  "provenance": {
    "candidate_id": "cand-…",
    "candidate_sha256": "<64hex>",
    "source": "noahsark-knowledge",
    "promoted_at": "<iso8601>"
  }
}
```

### 为什么 `status` 是必填

`arkks/ledger.py` 的 `search()` 只接受 `status ∈ {pending, active}`。
缺 `status` 的条目：

- 会被 `entries()` 正常加载 → **计入 `entries` 总数、`healthz` 看起来正常**；
- 但搜索永远 0 命中、`/v1/entries/<id>` 也可能查不到。

**这是最隐蔽的坑：条目“入库了却像没入库”。** 只增行不补字段 = 假成功。

## 4. 候选重复登记

`data/candidates.jsonl` 同一 `candidate_id` 可能有多行（一条 `READY_FOR_MIKA`、一条 `MIKA_APPROVED`）。

- 读取必须**以最后一行为准**（last wins）；
- 批准判定：`state ∈ {MIKA_APPROVED, APPROVED}` **或** `decisions[]` 含 `approved/approve/merge`；
- 写入按 `id` 去重：已存在则替换该行，不存在则追加。

## 5. 同步与验证（三步缺一不可）

```text
① 写条目 → commit → FF merge main → push
② 8091 镜像 fast-forward（noahsark-knowledge-service/work/ark-kb）
③ POST /v1/sync（Bearer token 来自 config/token）
```

### token 约束

`config/token` 必须是**单行裸 token**（44 字节含换行）。
历史格式是 4 行（注释 + `read:` + `write:`），而 `sync.sh` 用 `tr -d '\n'` 拼接 → 恒定 `401 invalid_token`。若再次出现 401，先查这一点。

### reload 触发条件

`sync.pull()` 仅在 `source_commit != before` 时 `ledger.entries(force=True)`。
若镜像已被手工 fast-forward 到最新，`changed=false` → **不会 reload**，表现为“commit 变了但搜不到”。
正确做法：先 push，再让 `sync.sh` 自己把镜像拉上去；不要先手工 ff。

### 验证三件套（必须全过）

```bash
curl -s http://127.0.0.1:8091/healthz
# 期望：entries 增长、freshness=fresh、degraded=[]

curl -s http://127.0.0.1:8091/v1/entries/kb-<type>-<12hex>
# 期望：200 + 正确 title/type

curl -s "http://127.0.0.1:8091/v1/search?q=<标题关键词>"
# 期望：命中该 id
```

只做第 1 项 = 假验证。

## 6. 故障对照表

| 现象 | 根因 | 处理 |
|---|---|---|
| `400 invalid_entry_id` | ID 用了完整 sha / candidate_id | 改 `kb-<type>-<sha[:12]>` |
| entries 增了但搜索 0 命中 | 缺 `status` | 补 `entry.v2` 全字段 |
| `401 invalid_token` | token 文件多行带注释 | 规范为单行裸 token |
| `changed=false` 且查不到 | 先手工 ff 再 sync | 重排顺序，让 sync 自己 pull |
| 判定“未批准” | 重复行取到首行 | 改 last wins |
| 镜像已更新但 entries 不变 | 镜像路径错（两个目录） | 用 `ledger.root` 指向的目录 |

## 7. 红线

- 不写 `entries/` 之外的任何路径（白名单校验会拦）。
- 不 `force push`，只 `--ff-only`。
- 不因为“条目数变多了”就判定成功，必须过验证三件套。
- 未获人工批准（用户 / Mika）的候选，一律不得入库。

## 8. P0 三件套与自动闭环（2026-12-02）

### 工具（`tools/`）

| 工具 | 作用 | 退出码 |
|---|---|---|
| `verify_ingest_e2e.py` | 断言：已批准候选的条目可取（/v1/entries）、可搜（/v1/search）、healthz fresh、commit 与镜像一致 | 0 全过 / 1 有失败 / 2 服务不可达 |
| `kb_health_dashboard.py` | 单页看板：候选/待审/已批未入库/entries/commit/freshness/timer | 0 正常 / 1 有异常 |
| `dedupe_candidates.py` | 候选去重：按 id 归并，state 取最强，decisions 合并，写前备份 | 0（`--apply` 才写） |
| `reconcile_candidates.py` | 状态对账：条目确实存在 → 候选推进 ACTIVE | 0 / 1 |
| `ingest_approved_batch.py` | 批量入库所有「已批准但条目不存在」的候选 | 0 / 1 |
| `repair_mirror.py` | 修复镜像分叉：把镜像独有条目搬回 main，再 reset 镜像 | 0 / 1 |

### 自动作业（systemd user timer，宿主 bszT14）

| timer | 频率 | 动作 |
|---|---|---|
| `noahsark-kb-ingest.timer` | 每 1 分钟 | repair_mirror → 批量入库 → sync → reconcile → dedupe；Issue 只读审计独立执行 |
| `noahsark-kb-health.timer` | 每小时 | 对账 → 看板 → E2E → 去重检查；异常或每日首报写回 NOAH-461 |
| 8091 内部同步线程 | 每 900 秒 | 镜像 fast-forward + 重建索引；入库后可调用 `ark-servers/services/knowledge-8091/tools/sync.sh` 立即触发一次 |

### 闭环定义

```text
人批准 → (≤15min) 自动入库 → sync → 索引可见 → 对账置 ACTIVE
                ↘ 失败/异常 → 健康巡检 @Mika + 平台评论
```

### 两个必须监控的不变量

1. **镜像只读**：任何 agent 不得在 `noahsark-knowledge-service/work/ark-kb` 里 commit；
   一旦分叉，sync 的 `--ff-only` 会 503，`repair_mirror.py` 负责无损回收。
2. **状态与事实一致**：候选状态必须由「条目是否真的可取」决定，而不是由“跑过脚本”决定。
