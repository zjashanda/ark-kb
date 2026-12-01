# 通用任务执行框架 v1（六层）

> 适用范围：任意设备的测试/压测任务（OTA、唤醒交互、烧录、联网、BLE、功耗、老化…）。
> 迁移成本：换项目/芯片只改 `ports + profile.event_rules + markers/catalog 追加 + unit 定义`，引擎代码零改动。

## 一、六层分工

| 层 | 职责 | 禁止 |
|---|---|---|
| 1 采集 | 单进程独占串口，原始字节写 `serial_logs/`，写心跳；常驻不断开 | 空闲就关端口；每轮重开；两个进程抢同一口 |
| 2 标记 | 原始行 → `MarkerExtractor` → `MarkerHit` → `emit_markers` → `flush_markers` → `[MARK]` | 自拼裸行；`emit("MARKER")` / `emit("UNIT_*")` 绕过 |
| 3 动作 | 执行**做什么**：播报、发命令、上下电、复位、烧录、OTA 下发；只记动作 + 参数 + 回执码（`[ACTION]`） | 把判定写进 ACTION；脚本硬编码动作；额外授权门禁 |
| 4 单元 | 起止锚点开轮、状态机推进、判定、单元自汇总（`[TASK] UNIT_END`） | 单条终态标记直接判成功；缺 required 仍判 PASS |
| 5 汇总 | 按 `unit_id` 聚合轮次/成功率/耗时/版本对照/并行动作关联 | 跨单元拼证据；不同 sn 拼成一条"完整链" |
| 6 控制 | 单实例 PID 锁、watchdog 只在真死时拉起、`logs/STOP` 唯一停止信号、隐藏执行 | 重复拉起；弹控制台窗口；用进程名误杀 daemon |

**写入权限**：只有标记层与单元层能经 `artifacts` API 写 `tool.log`；原始行只进 `serial_logs/`；动作层只写 `[ACTION]`。

## 二、动作层（本轮补全，之前缺失）

- 动作来自 **profile / scenario 声明**，不写死在脚本里；
- 类型：`play`（播报）、`cmd`（命令）、`power`（上下电/复位）、`burn`（烧录）、`ota`（下发）；
- 记录格式：`[ACTION] 播报 hellohaier.wav case=W1 attempt=1 rc=0` —— 只含动作、参数、回执码；
- **判定结论不进 ACTION**，进 `[TASK]`；设备事实进 `[MARK]`；
- 并行动作（如每 20s 唤醒）跨轮常驻，但**每次事件挂当前 `unit_id`**；
- 失败处理：分类重试，连续失败升级 `BLOCKED`，不许静默；
- **不加授权门禁**：任务需要烧录/断电就执行，授权由任务侧决定，框架不拦。

## 三、内部容灾（框架核心）

1. 长驻循环 `try / except / finally: continue`；
2. 异常三分类：可恢复 → `[ANOMALY] action=skip` 跳过；可重连 → 有限重试（10×1s）+ 重开端口；致命 → `GATE/BLOCKED`；
3. 外部数据先校验：时间戳越界（2020–2100 外）降级为采集时间并标 `ts_source=collector`，不抛异常；
4. 每轮清缓冲（`cleanRegexResultBuff`），防跨轮污染；
5. 自愈必须留证 `[ANOMALY]`；同因连续 3 次升级 `BLOCKED`；
6. **自愈不得掩盖故障，不得把异常刷成 PASS**。

## 四、标记回填（每轮任务后）

对照 `markers/catalog.json` 与当轮 `serial_logs/`：

1. `marker_discovery` 出 `[可新增]/[疑似失效]/[未认领]`；
2. 只保留有判定价值的高频行（噪声不加）；
3. 先查码表：语义对得上就用通用 code，禁止另起名字；一事件多写法归同一 code；
4. 每条给：原始行 + 正则 + **完整值** + role/port + 一条反例；
5. 固件确实不输出的，写 `capabilities.markers_absent` 并注明原因（先找同义词，别急着声明）；
6. 落账 `[MARK] 复查 新增=n 失效=n 未认领=n`。

## 五、正式测试前自检门禁

1. 1 轮短跑或 replay 生成 `tool.log`；
2. 逐条核对**值**（不是条数）：值完整、语义正确、端口正确、不重复、不刷屏、ACTION 不含判定、时间基准用设备时间；
3. 通过写 `[TASK] profile 自检 PASS 规则=n 版本=<sha256> 正例=n 反例=n`；失败写 FAIL 并停止；
4. FAIL 未清不得进正式压测。

## 六、结果目录语义

- 一次用户指令 = 一个结果目录，按 `task_id` 隔离，`--run-dir` 显式指定；
- **禁止进程级全局 `LSTEST_RUN_DIR`**（同机多任务会串台）；
- 目录稳定靠「进程不退出」，不靠固定路径；
- 真重启记 `[TASK] restart pid=<new> reason=<crash|watchdog|manual>`，继续写同一目录。

## 七、判定矩阵与证据

| 结论 | 判据 |
|---|---|
| PASS | 采集不断、四口 ATTACHED、required 齐 + terminal=true、版本一致、无未恢复异常 |
| FAIL | UNEXPECTED_DETACH、PID 丢失、无数据、版本回滚、终态为失败 |
| NEEDS_REVIEW | 数据在但链路不全（缺阶段/跨端口错序/版本待复核） |
| BLOCKED_* | SERIAL_LEASE / WORKDIR_POLICY / SOURCE_ACCESS / EXECUTION_CHANNEL / STORAGE_* |

判定必须能回到原始行；跨端口、跨单元不得拼证据；耗时用 `clock=dev`。

## 八、8090 四类上传与提取

### 上传（分类归档，不做判断）

```text
evidence/noahsark/<node>/<task>/<run>/
├─ 01-task/      任务描述（Issue 下发 / 动作自述）      直接传
├─ 02-plan/      执行方案（知识库或会话产出）           直接传
├─ 03-scripts/   执行脚本（方案+设备+lstest 落地物）    直接传（最有沉淀价值）
└─ 04-artifacts/ 测试产物                             抽取压缩后传
```

04 抽取规则：

| 项 | 规则 |
|---|---|
| 必留 | `tool.log`、每单元 summary/CSV、`manifest.json` |
| 异常窗口 | FAIL/NEEDS_REVIEW 单元：前后各 **50 行**原始日志 |
| 正常单元 | 头尾各 **20 行**，不留全文 |
| 舍弃 | 正常轮次完整原始日志（留本地，URI 可回取） |
| 超限 | 单文件 ≤500 MiB；超限先截片段再压缩；仍超限标 `DEFERRED_LARGE_FILE / LOCAL_ONLY` |
| 回执 | 必须 `uri + bytes + sha256` |

### 提取（bszT14 只读被标记的少量文件，不全量扫描）

| 触发条件 | 读什么 | 产出 |
|---|---|---|
| FAIL / NEEDS_REVIEW / BLOCKED 单元 | 该单元 tool.log 片段 + 异常窗口 | 失败现象、首个异常行、复现条件 |
| 回填有新增/失效/未认领 | 回填报告 + 对应原始行 | 新标记：原始行→code→正则→反例 |
| 03-scripts 与基线 diff | 脚本变更 | 可复用方法与判据（价值最高） |
| 人工在 Issue @翰林院 或批准 | 指定 run | 指定范围内容 |

提取产物 = `claim（条件→判据→反例）+ evidence(uri/bytes/sha256) + scope + 价值分 + 去重`，状态 `READY_FOR_MIKA` → 人工审批 → ark-kb。

## 九、职责边界

| 角色 | 做 | 不做 |
|---|---|---|
| Mika | 建 Issue、派单、记录审批、汇总 | 不执行设备测试、不动 8091 |
| 锦衣卫·节点 | 本节点执行、证据上传、按 6 层落地 | 不跨节点、不改他人目录 |
| 平台（Multica） | 唯一执行账本（Issue）、触发与留痕 | 不替代执行 |
| bszT14 / linux003 | 证据整理、候选创建 | 不直接改 ark-kb main |

## 十、沉淀归属

| 内容 | 放哪 |
|---|---|
| 六层、容灾、回填、自检门禁、目录语义、判定矩阵 | **lstest**（引擎 + references） |
| 执行纪律（触发、串口独占、8090 四类、禁 SSH 代执行） | **锦衣卫基座** |
| 平台操作（触发/取消/核验命令） | **nodehub multica-cli.md** |
| 案例（日志摘录 + profile） | **ark-kb cases** |
