# 知识闭环方案（提炼 → 质检 → 审核 → 归档）

> 目的：杜绝「事实已变、状态未变」的僵尸单与假成功。
> 核心原则：**每层只由上一层事实投影，Issue 永远不是事实。**

## 1. 分层与唯一事实源

| 层 | 数据 | 唯一事实源 | 谁写 |
|---|---|---|---|
| L0 证据 | run 目录（4 类） | 8090 存储 | 锦衣卫上传 |
| L1 提炼 | `ledger.jsonl` + `lists/<ts>.json` | 编修台账 | 编修 |
| L2 候选 | `data/candidates.jsonl` | 该文件（state + entry_id） | 编修登记 / 对账工具 |
| L3 知识 | `entries/*/*.jsonl` → 8091 索引 | **ark-kb main** | `ingest_approved.py` |
| L4 展示 | 平台 Issue | **投影，不是事实** | `sync_issue_state_v2.py`（只读）/ 人工补建 |

**红线**：任何判断「是否完成」只看 L3（`/v1/entries` 200）。Issue 状态再好看也不算数。

## 2. 状态机

```text
候选： READY_FOR_MIKA(待审) → MIKA_APPROVED(已批准) → ACTIVE(已归档)
                              ↘ decisions.rejected → REJECTED(已驳回)

提炼： PENDING → EXTRACTED(READY_FOR_MIKA) | NO_CANDIDATE
```

Issue 标题/属性/状态**必须**与上表一致：

| 事实 | 标题 | 属性 审核状态 | Issue 状态 |
|---|---|---|---|
| 待审 | `[待审] <hex8> · …` | 待审 | todo |
| 已批准未入库 | `[已批准] <hex8> · …` | 已批准 | in_review |
| 条目存在 | `[已归档] <hex8> · …` | 已归档 | done |
| 被驳回 | `[已驳回] <hex8> · …` | 已驳回 | cancelled |

## 3. 执行体（唯一入口）

```bash
bash tools/kb_reconcile_all.sh
```

六步，幂等，`flock` 防并发：

1. `repair_mirror.py` —— 镜像分叉无损回收（agent 误在镜像 commit 时）
2. `ingest_approved_batch.py` —— 已批准且条目不存在 → 逐条入库
3. `sync.sh` —— 镜像 ff + 重建索引（3 次重试）
4. `reconcile_candidates.py` —— 条目存在 → 候选置 ACTIVE
5. `dedupe_candidates.py` —— 重复登记归并（写前备份）
6. `sync_issue_state_v2.py` —— 只读核对 Issue；缺 Issue 只报给编修，不在入库主链自动补建

调度：`noahsark-kb-ingest.timer` 每 **1 分钟**。

## 4. 审计（与执行分离）

```bash
python3 tools/verify_ingest_e2e.py    # 已批准候选必须可取可搜
python3 tools/kb_health_dashboard.py  # 单页看板
```

`noahsark-kb-health.timer` 每小时跑，异常或每日首报写回 NOAH-461。

## 5. 不变量（CI 级）

1. 每个已批准候选 `/v1/entries/<id>` = 200，且 `/v1/search` 命中。
2. `/healthz`：`freshness=fresh`、`degraded=[]`、`commit == 镜像 HEAD`。
3. 候选表无重复行（unique == rows）。
4. 每条候选至多一个 Issue，标题标签与事实一致。
5. 镜像 `ahead=0`（不得有本地提交）。
6. 条目 id 必须匹配 `kb-<type>-<12hex>` 且 `status=active`。

## 6. 人只做两件事

1. **审批**：在 `[待审]` 单上回「批准」或改属性。
2. **看板**：NOAH-461 每小时更新，异常会 @。

其余全部自动，1 分钟内收敛。

## 7. 故障对照

| 现象 | 根因 | 自愈 |
|---|---|---|
| 单子写待审但已入库 | 投影未跑 | 第 6 步 |
| entries 涨了但搜不到 | 缺 `status` | ingest 契约校验 |
| sync 503 | 镜像分叉 | 第 1 步 |
| 候选重复 | 编修重复登记 | 第 5 步 |
| 待审候选没有 Issue | 未建单 | 第 6 步补建 |
| 积压单数字不更新 | 快照过期 | 编修每轮刷新（L1 归编修） |
