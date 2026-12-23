# 证据提炼与知识回流规范（v1）

> 覆盖：上传 → 提炼 → 质检 → 审批 → 入库 → 清理。
> 角色：锦衣卫（上传）、翰林院·编修（提炼）、翰林院·bszT14（质检/合并）、Mika（审批）。

> 2.9.18 起新 candidate 固定 `ark.knowledge-candidate.v3`，`scope` 为五键，必须带 `source_kind/validation_status/validation_refs`。审核批准 v3 candidate 必须提交 `validation_assessment`，否则 8091 返回 `422 validation_assessment_required`。`active` 只表示可检索，不表示已验证。

## 一、上传（锦衣卫）

- 新主链：`resolve knowledge-group → 读取 current snapshot → 只补缺失 blob → 创建一个 batch → seal 完整 snapshot`。
- 知识包身份：`workspace | task/run 或 subject | topic | node_scope`；默认按节点隔离，跨节点共享必须显式 `SHARED`。
- 一次上传 = 一个不可变 batch；同一任务后续补传仍进同一 group，并以当前 `snapshot_id` 作为 base。不得把补传拆成孤立 group。
- 文件按 SHA-256 去重；同 path 同 SHA 为 `reuse`，同 path 不同 SHA 为 `replace`，新 path 为 `add`。Seal 时服务端复核所有 blob 的 bytes/SHA。
- 回执必须包含：`group_id / batch_id / trace_id / snapshot_id / snapshot_sha256 / file_count / total_bytes / add|replace|reuse / state`。
- 触发：每任务收尾自动一次；每日 21:00 兜底；可经 Mika/智能体手动触发。
- 旧 `/storage/v1/objects` 与旧 batch 只作历史兼容；旧 batch 不会自动生成 snapshot，8091 会标 `legacy_no_snapshot`，不能进入正式提炼。
- **上传前盘点（2.9.35 增补）**：上传前盘点本次任务可见的可复用材料——工具（路径/版本/sha256）、脚本、配置与 profile、调试参数与时序调整过程、测试方案与判定、原始日志、结果目录、附件、会话中已确认但未落文件的方法、已有知识中可复用但未引用的条目。
- 每项标 `uploaded`、`asset_reused`、`reference_only`、`pending_missing`、`security_excluded` 并写理由；宁可保留可复用材料，也不能静默丢弃。无法判断标 `pending_missing` 并写缺口。
- 检索未命中不等于不存在：按芯片/项目/设备/工具/版本扩词重查，仍无结果才记 `NO_KNOWLEDGE_HIT`；426/超时/服务异常不算未命中。

## 二、提炼（翰林院·编修，linux003）

- **输入是完整 snapshot**：读 `knowledge-groups/<workspace>/<subject>/<group_id>/revisions/snap-*.json`，不是只看最新 batch 的少量补传文件。
- **本地直读 blob CAS**：`blobs/<workspace>/sha256/<ab>/<cd>/<sha256>`；不下载、不复制、不改写。
- **自动入队**：8091 intake consumer 消费 8090 `intake-outbox.jsonl`，按 `group_id + snapshot_id` 幂等创建 `QUEUED` job；重复事件不重复建 job。
- 旧路径 `/srv/storage/ark/artifacts/ark-storage/evidence/noahsark/<node>/<task>/<run>/` 只用于历史证据；新知识包以 snapshot 为准。
- **清单快照**：扫目录 + 比对台账，生成本轮清单 `lists/<ts>.json`；清单即本轮边界，之后新上传留到下一份。
- **不漏**：每个 run 输出覆盖率报告（`total_lines / matched_by_tag / unmatched`），unmatched 逐条判定。
- **交叉验证**：`tool.log` 每个判定值必须在原始串口日志找到对应行。
- **缺口保留（2.9.35 增补）**：证据不足但来源真实的内容保留为候选并写 `extraction_gaps`，不得直接丢弃。`kind` 取 `evidence_insufficient`/`content_conflict`/`untrusted_source`/`sensitive`/`no_reuse_value`/`other`，每个 gap 写 `detail` + `source_ref`（快照路径或条目 ID）。
- 盘点表随候选提交到 `inventory`：`item`、`kind`、`status`、`reason`；未上传的材料也要有状态。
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

**分类（2.9.35 增补）**：每个问题只归一类——证据不足 / 内容矛盾 / 来源不可信 / 敏感越权 / 无复用价值。证据不足退回补证或保留候选并标 gap；内容矛盾要求双证据；来源不可信拒绝；敏感越权标 `security_excluded`；无复用价值写理由后归档。自动化只校验字段、来源、SHA、任务关联和状态，不把检索未命中当成不存在。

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
