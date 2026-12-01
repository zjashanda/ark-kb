# 证据提炼与知识回流规范（v1）

> 覆盖：上传 → 提炼 → 质检 → 审批 → 入库 → 清理。
> 角色：锦衣卫（上传）、翰林院·编修（提炼）、翰林院·bszT14（质检/合并）、Mika（审批）。

## 一、上传（锦衣卫）

- **全量上传，不裁剪不压缩**：`01-task / 02-plan / 03-scripts / 04-artifacts`（含 `serial_logs/` 原始串口日志）。
- 单元 = `<node>/<task>/<run>/`，run 目录唯一，天然不覆盖。
- **差分**：先 `list` 该 run 前缀拿到已有 key，只传本地有、远端无的；同 key 同 sha 跳过；不同 sha 不覆盖（新版进新 run）。
- 回执：`新增 n / 跳过 k / 失败 f`，并把每个文件的 path+sha+状态写进 `manifest.upload.json`，落在该 run 目录。服务端提供查询接口，用于确认"哪些已传"。
- 触发：每任务收尾自动一次；每日 21:00 兜底；可经 Mika/智能体手动触发。

## 二、提炼（翰林院·编修，linux003）

- **本地直读** `/srv/storage/ark/artifacts/ark-storage/evidence/noahsark/<node>/<task>/<run>/`，不下载、不复制。
- **清单快照**：扫目录 + 比对台账，生成本轮清单 `lists/<ts>.json`；清单即本轮边界，之后新上传留到下一份。
- **不漏**：每个 run 输出覆盖率报告（`total_lines / matched_by_tag / unmatched`），unmatched 逐条判定。
- **交叉验证**：`tool.log` 每个判定值必须在原始串口日志找到对应行；对不上则记"证据不足"，不进候选。
- **产出**：按 run 一条主候选；正常 → `method`，失败/异常 → `bug`（附"下次如何避免"）。
- **时间维度**：`observed_at` 用设备内层时间；同 run 多 result 按时间分别写；允许不同时间重复并存，不因相似而跳过。
- **提交**：候选写 `candidates/<run>_<ts>.json`，建 Issue 交 `翰林院·bszT14`，标题 `[待质检] <task>/<run> · <title>`。
- **台账**：`ledger.jsonl`（node/task/run/result_dir/extracted_at/candidate/evidence_sha），并备份到 `evidence/noahsark/.ledger/`；允许重提，旧候选标 `superseded`。

## 三、质检（翰林院·bszT14）

只做质检，不判价值：

| 层 | 检查 |
|---|---|
| S1 形式 | 字段齐全、uri 可回读、sha256 一致 |
| S2 证据一致 | claim 引用的原文行能在对应文件找到 |
| S3 去重 | 与库内条目比对，重复标 `duplicate-of-existing:<id>` |
| S4 影响面 | profile/config 类给 diff 与受影响项目 |

通过 → 进「知识审核」Issue；不通过 → 退回编修并写明原因。

## 四、审批与入库

`Mika 批准 → 翰林院·bszT14 promotion → ark-kb → 8091 sync`。
验收：8091 `entries` 增加且 `freshness=fresh`。

## 五、清理

| 位置 | 窗口 | 方式 |
|---|---|---|
| 8090 | 保留 **2 周** | 到期按裁剪策略处理（tool.log+summary 保留，原始串口日志按窗口裁剪） |
| 执行节点本地 | 保留 **1 月** | 独立清理，与 8090 分开 |

清理前提：该 run 已提炼且有候选记录。清理后如需补提炼，走重提流程。

## 六、并发与幂等

- 幂等键 `scope + run_id`；允许重提（新版本 + superseded 标记）。
- 同一 run 不并发处理（锁文件）。
- 巡检静默：无待提炼条目时不建 Issue、不发言。
