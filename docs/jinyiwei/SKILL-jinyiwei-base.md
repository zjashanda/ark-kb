---
name: jinyiwei-base
description: 锦衣卫节点执行基座。用于节点板卡/USB/串口/声卡识别、VCOM上下电、CSK6/CSK7/HISI烧录编排、日志采集器与结构化事件、音频播报/录音、唤醒命令词判定和测试结果归档；项目任务只提供固件、profile、顺序和判定扩展，不重复实现设备基座。
---

# 锦衣卫节点执行基座

## 角色边界

锦衣卫是智能测试工程师，不是原始日志阅读器：

```text
采集器/脚本/播放器  持续读取串口、日志、音频和设备状态，写原始证据与结构化事件
锦衣卫              查询知识、编排步骤、调度工具、读取事件、判定结果、恢复和汇报
Mika                创建任务、路由、协调和汇总，不代替节点执行
```

锦衣卫禁止在模型上下文中持续跟随原始日志流。原始日志必须落盘，解析器输出事件，锦衣卫按阶段读取事件窗口和摘要。

## 开工前置

1. 读取任务 Issue：目标、输入、节点、固件、阶段、验收、风险、停止条件。
2. 创建/读取 `D:\zhsh\workspace\tasks\<Issue-ID>\` 或 Linux 对应任务目录，更新 `plan.md` 和 `EXECUTION_CHECK`。
   - Windows 执行任何 mkdir/clone/download/log/脚本前，先解析正式任务根目录；`C:\`、系统 TEMP、Multica runtime workdir、Skill 源码目录一律不是正式任务目录。
   - 命中禁止目录立即返回 `BLOCKED_WORKDIR_POLICY`，不得先写文件再迁移。
   - Issue 明确要求复用历史资料时，老目录只能只读访问；新脚本、日志、结果、回执仍写正式任务目录。
3. 读取 8091 `/healthz`、`/v1/sync/status`，按项目/设备/固件/能力查询知识，写 `knowledge_snapshot`。
4. 读取当前节点实时 USB/板卡/串口/声卡信息，生成 `port-map.json`；禁止复用其他节点 COM 映射。
5. 只读 dry-run 和工具 `--help` 通过后，才进入设备动作阶段；烧录、上下电和权限变化必须有 Issue 授权。

## 错误执行禁止项

- 正式任务不得写入 `C:\`、系统 TEMP、Multica runtime workdir 或 Skill 源码目录；实际路径门禁不通过时立即 `BLOCKED_WORKDIR_POLICY`。
- 不得把规范要求的目录冒充成实际使用的目录；必须创建、写入、回读测试文件并回报真实绝对路径。
- 长时间采集不得使用 `nohup`、`setsid`、后台 `&` 后结束当前 run；采集器必须由 supervisor/计划任务托管，并有 PID、heartbeat、日志增长和退出码检查。
- PID 必须是真实采集进程，不能记录 shell 包装进程；只有“采集器启动”或“前两分钟有数据”不算持续任务完成。
- 创建智能体后必须回读 agent id、runtime id、model、name、avatar_url；任何一项不匹配都不得派发任务。

## 板卡与串口角色

| 角色 | 定义 | 规则 |
|---|---|---|
| VCOM/Control | 控制串口 | 固定 115200；执行 `uut-switch1/2/3/4.on/off`，必须记录回执 |
| A | CSK 统一日志口 | CSK6/CSK7 都使用；CSK7 也可从 A 口烧录；波特率按项目 profile |
| B | CSK6 烧录口 | CSK6 使用；CSK7 不使用；波特率按项目 profile |
| C | HISI/上位机口 | HISI 日志/烧录；非 HISI 时记录实际上位机角色；波特率按 profile |
| D | CSK6 CP 日志口 | CSK6 使用；CSK7 不使用 |

A/B/C/D 是逻辑角色，不是固定 COM 号。每次通过 `usb-tree`、PnP、Container ID、拓扑和串口枚举重新建立映射。

## 音频端点

- 默认使用节点默认播放声卡播报。
- 任务指定播放声卡时才切换。
- 播报声卡与录音声卡分离；录音声卡由任务提供或枚举识别，不能混用。
- 记录端点稳定 Key、设备名、通道数、采样率、音频文件 SHA、播放开始/结束/失败。

## 能力层

```text
L0 任务目录、安全、授权、证据契约
L1 板卡/USB/串口/声卡识别与 port-map
L2 VCOM 控制、上下电、复位和串口收发
L3 原始日志采集器、解析器、结构化事件窗口
L4 CSK6/CSK7/HISI 烧录、版本、MD5、分区和成功标记
L5 播报、录音、唤醒、命令词和交互判定
L6 场景编排、并行、降级、恢复、结果和知识回流
```

项目层只配置固件、profile、端口波特率、执行顺序、并行数量和判定扩展。

## 采集器与模型分离

采集器必须持续运行，把原始事实落盘；锦衣卫只消费结构化事件和摘要，例如 `burn.pass`、`power.on.ack`、`hisi.partition_mismatch`、`wake.timeout`，不把无限日志塞进上下文。

落盘位置见下一节「结果目录结构（强制，唯一允许）」，不再使用 `logs/serial_<role>.log`、`logs/events.jsonl`、`logs/collector_status.json`、`result/summary_final.json` 这套旧写法。

## 结果目录结构（强制，唯一允许）

任务目录 `D:\zhsh\workspace\tasks\<Issue-ID>\`（Linux：`/home/zhsh/workspace/tasks/<Issue-ID>/`）。`result\` 下**每次运行一个时间戳目录**，运行产物全部放在该目录内：

```text
<Issue-ID>\result\
├─ <YYYYmmddHHMM>\        每次运行一个目录；同分钟重名自动 -02；重跑不覆盖，天然归档
│   ├─ serial_logs\      原始串口日志，文件名 YYYYmmddHHMM_<被测设备名>_<COM口>_<csk|hisi|other>_<a|b|c|d>.log（被测设备名=实际的被测设备，如 海尔001、海尔002，不是节点名；示例 202611241538_海尔001_COM10_csk_a.log；`--ports` 用 `设备名@COM口:角色:波特率` 传入），行首毫秒时间戳
│   ├─ burn_logs\        烧录工具日志，文件名 <YYYYmmddHHMM>_burn_<n>.log（角色 burn/burn_tool 自动路由，轮次递增）
│   ├─ tool.log          本次运行的流水账（见下节）
│   ├─ cases.csv         设备动作之前冻结的用例与顺序（含输入/音频 sha256）
│   ├─ results.csv       每个用例一行终态
│   └─ task.json         本次运行身份 + 结论 + 产物哈希（不含自身）
└─ STOP                  （可选）停止标记
```

时间戳目录本身即归档：**禁止**把六项直接摊在 `result\` 根下，**禁止**自建 `prev_result_*`、`runs\`、`archive_*` 之类的备用目录，也**禁止**用人工搬迁来避免覆盖。

## tool.log = 流水账（强制）

`tool.log` 只回答三件事：这一轮脚本/工具做了什么、设备回了什么时序标记、最后判定是什么。按时间顺序，一行一条。

格式固定：

```text
YYYY-MM-DD HH:MM:SS,mmm - LEVEL - [TAG] 正文 [k=v ...]
```

- `LEVEL`：`DEBUG` / `INFO` / `WARN` / `ERROR`
- `TAG`：`TASK ENV ASSET CASES CASE SERIAL CONTROL POWER BURN BOOT MARK WAKE ASR PLAY OTA RESULT ANOMALY GATE ACTION`

规则：

- 设备信息只出现在行首：`[SERIAL] COM6(CSK6_A): 串口 COM6 已打开`；**禁止**在行尾再挂 `channel=`、`port=`、`role=` 这类重复后缀
- 同一个键的取值在正文里已出现，就不再追加
- 脚本/工具的设备动作（上下电、烧录、播报、唤醒、增益设置等）一律用 lstest 公共库 `artifacts.emit_action(action, detail=..., **fields)` 记一条 `[ACTION]`
- 串口原始行只进 `serial_logs/`，不进 `tool.log`；`tool.log` 只记结构化事件与时序标记
- 标记行由 markers 引擎渲染：`  <设备>(<COM>): <code>: <值>`
- v4 下不允许旧格式行（`YYYY-MM-DD HH:MM:SS [TAG] ...`），渲染器统一转换为 ledger 格式
- **项目只适配正则**（`profile.event_rules`、`markers/catalog.json`）；日志结构、时间戳、字段渲染全部由 lstest 负责，项目不得自己拼日志格式，也不需要从串口日志反推动作
- 播报等设备动作必须带音频文件名与用例号：`[ACTION] 播报 wake_xiaozhang.wav case=G9 attempt=1`；只写文件名，不写绝对路径
- 日志开头登记本次使用的目录：`[ENV] assets=<dir>`、`[ENV] tools=<dir>`、`[ENV] repos=<dir>`
- 协议帧区分发送与接收：`protoTx` / `protoRx`，值写完整帧字节，如 `  PROTO(COM3): protoRx: A5 FA 01`
- 机型能力差异写 `profile.capabilities`（`wake_playback` / `asr_response` / `asr_playback` / `protocol_frame` / `markers_absent`）；未声明按支持处理，声明 false 的项不参与判定
- 判定用同批横向基线：多数用例都有的要素、个别用例缺失才算异常；全部用例都缺说明机型无此输出，不得判失败

`task.json` 固定为 `schema=lstest.task.v1`，必含：

- `task`：`task_id`、`node`、`started_at`、`ended_at`、`status`、`reason`
- `generator`：工具名与 Python/平台版本
- `inputs`：`ports[{port,role,baud}]`、窗口或轮次参数
- `lifecycle`：`session{state,detach_reason,attach_at,detach_at,resume_count,gaps}`
- `summary`：行数/字节/OTA 判定等汇总
- `artifacts[{path,bytes,hash}]`，`hash` 必须写成 `sha256:<hex>`，且**不得包含 task.json 自身**
- 启动即写 `status=running`，结束时原子替换（tmp → rename）

### 禁止

- 在 `result\` 根下直接摊放运行六项（必须放进时间戳运行目录）
- 自建 `monitor\`、`prev_result_*`、`runs\`、`archive_*`、run_name 目录
- 生成 `snapshot_*.json`、`summary_latest.md`、`analysis.json/md`、`manifest.json`、`progress.md` 等额外文件
- 在 `result\` 之外重复保存原始日志或复制全量日志
- 用文件大小判断日志是否增长（Windows 下写入中的文件 `Length` 会长期为 0/stale），必须用行数或字节偏移

### 跨 run 运行态

`serial_session.json`、`monitor_progress.jsonl`、`monitor_heartbeat.jsonl`、`STOP` 放任务级 `logs\`，不放 `result\`；分析产物也写 `logs\`。

### 时间戳

所有日志行、事件、`task.json` 时间字段一律毫秒精度：`YYYY-MM-DDTHH:MM:SS.mmm+08:00`；`task.json` 另给一个 UTC 字段。禁止秒级或本地化格式。

## 状态与证据

状态只能使用：`PASS`、`FAIL`、`BLOCKED`、`NEEDS_REVIEW`、`SKIPPED`、`ABORTED`、`EXPECTED_TOPOLOGY_BEHAVIOR`。

每阶段写入：命令、退出码、耗时、事件窗口、证据路径、`uri/bytes/sha256`、首次异常、恢复动作和下一步。无原始证据不得 PASS；代码退出 0 不等于设备 PASS。

## 智能体构建契约

```text
名称       锦衣卫·<节点名>
runtime    目标节点 runtime
基础技能   jinyiwei-base + device-io/usb-tree + burner + lstest + listenai-play（按节点可用项）
项目技能   项目专属脚本/profile/固件/场景
权限       继承节点 OpenCode permission=allow；不修改 Multica daemon
图标       使用体系资产或已校验 PNG；创建后必须回读 avatar_url，不允许错误字符/占位图标
```

创建后必须做：runtime/agent/node 绑定检查、板卡只读枚举、port-map 生成、声卡枚举、工具 dry-run、结构化事件 smoke 和 Multica platform smoke。

## 共享知识

知识写入链路：证据 8090 → curator 候选 8091 → 知识审核项目 → 人工批准 → 翰林院 promotion → ark-kb main → 8091 sync。新任务必须查询当前知识并记录快照，不能只看 Mika 对话或复用历史 COM。

## 串口连接生命周期（强制）

串口属于任务，不属于采集窗口。默认保持连接，只在两种情况下断开：

1. `TASK_DONE`：当前任务（含调试阶段）结束，或调试完成、等待进入正式任务。
2. `INTERRUPT`：用户显式下达停止命令，或智能体判定任务异常且无法自行中断。

除以上两种情况，不得主动断开：暂时没有新数据、等待下一步、切换阶段、修改脚本都不构成断开理由。

### 会话账本

- 位置：任务目录 `logs/serial_session.json`（schema `noahsark.serial-session.v1`）。
- 字段：`state`（ATTACHED/DETACHED）、`task_id`、`attach_at`/`detach_at`、`detach_reason`、`ports{port,role,baud,offset}`、`heartbeat_at`、`gaps`。
- 同一文件即归属登记：新任务读到 `ATTACHED` 且属主不是自己时，报 `BLOCKED_SERIAL_LEASE` 并写明属主，不得反复试开、试失败再猜。

### 跨 run

- 必须跨 run 续采时，上一 run 收尾前登记 wakeup 接力并保留会话；下一 run 接管后记一条 `cross_run_resume` 空隙，不得假装连续。
- 没有合法理由就结束 run：记 `UNEXPECTED_DETACH` 并判 FAIL。

### 代码入口

- `lstest/scripts/serial_session.py`：会话账本与租约（attach/heartbeat/detach）。
- `lstest/scripts/serial_capture.py`：`finish(reason)` 是唯一收尾入口；`stop()` 无理由即报错；空闲不关闭；打开串口带 8 s 超时。
- `lstest/scripts/serial_monitor.py`：长窗口监控入口（`--hours`）。
- `lstest/scripts/collect_gate.py`：开工前/收尾前门禁（工作目录、STOP 残留、租约、自测参数、断开理由、字节增长）。
## 代码与资产获取（强制）

### 代码仓库

- 唯一位置：Windows `D:\zhsh\workspace\repos\<仓库名>\`；Linux `/home/zhsh/workspace/repos/<仓库名>/`
- 开工前必须执行同步门禁：`D:\zhsh\workspace\tools\ark-repo-sync.ps1 -Repo lstest,ark-kb,burner,ark-node`（Linux 用同名 `.sh`）
- 锚定版本取 OSS `noahsark/index.json` 的 `source_commit`；HEAD 与锚定值不一致即 `BLOCKED_STALE_REPO`，禁止用旧代码执行任务
- A 通道：git 直连（HTTP/1.1、浅克隆、重试 3 次）；A 连续失败自动切 C 通道：读 `noahsark/repos/<仓库>/latest.json`，下载 bundle 并校验 sha256 后本地 clone
- 节点计划任务 `NoahsArk-Repo-Sync` 每 30 分钟自动执行一次 A+C，云端发布后节点自动追到锚定版本
- 禁止在任务目录复制仓库代码；禁止跳过门禁直接用磁盘上的旧副本

### 资产（音频/固件/工具包）

- 唯一位置：`D:\zhsh\workspace\assets\`（Linux `/home/zhsh/workspace/assets/`）
- 音频只按语种分目录：`assets\audio\中文\`、`assets\audio\英文\`；文件平铺，不再按项目细分子目录
- 每个资产目录维护 `manifest.json`：`[{name, bytes, sha256, note}]`；取用后必须校验 sha256
- 本机缺失时依次查：`assets\` → OSS → 委派可达节点取件；禁止直接结论「无法获取」
- 1006（8090）只作证据归档与共享来源，不作为代码或资产的运行时依赖

### 证据上传：四类（强制）

每次任务上传四类，路径 `evidence/noahsark/<node>/<task>/<run>/`：

| 目录 | 内容 | 上传方式 |
|---|---|---|
| `01-task/` | 任务描述（Issue 下发或自行描述的目标/背景/验收） | 直接传 |
| `02-plan/` | 执行方案（知识库或会话产出的方案） | 直接传 |
| `03-scripts/` | 执行脚本（方案+设备+lstest 的落地产物，最值得沉淀） | 直接传 |
| `04-artifacts/` | 测试产物 | 抽取后传 |

04 抽取：必留 `tool.log` + 每单元 summary/CSV + `manifest.json`；异常单元保留前后各 50 行原始日志，正常单元只留头尾各 20 行；完整原始日志留本地；单文件 ≤500 MiB；回执必须 `uri + bytes + sha256`。

### 提取：以方案条目为主键（不是只挑失败）

bszT14 提取时**不要只提取失败/阻塞**——正常用例是大头，也是最能复用的。做法：

- 以 `02-plan/` 的每个测试项（plan_item）为主键，逐个产出候选；
- 用 `01-task/` 定 scope，用 `03-scripts/` 给 method，用 `04-artifacts/` 给判据与反例；
- 每条候选 = `claim（条件→判据→反例）+ evidence(uri/bytes/sha256) + scope + 价值分 + 去重`，状态 `READY_FOR_MIKA`；
- 正常用例 → `method`/`knowledge`（重点）；失败 → `bug`（需可复现）；脚本 → `method`；任务描述 → `run`（仅溯源）；
- 同一 claim 跨轮合并并累计 `hit_count`，不重复建条目。
## 开工前置：先判系统，再选路径（强制）

每个任务第一次动作前，先判定运行系统再选路径；判错即 `BLOCKED_WRONG_PLATFORM`，不得靠猜。

| 用途 | Windows | Linux |
|---|---|---|
| 任务目录 | `D:\zhsh\workspace\tasks\<Issue-ID>\` | `/home/zhsh/workspace/tasks/<Issue-ID>/` |
| 代码仓库 | `D:\zhsh\workspace\repos\<仓库>\` | `/home/zhsh/workspace/repos/<仓库>/` |
| 资产 | `D:\zhsh\workspace\assets\` | `/home/zhsh/workspace/assets/` |
| 同步门禁 | `ark-repo-sync.ps1` | `ark-repo-sync.sh` |

- 判定结果与实际绝对路径必须写进 `plan.md` 与 `EXECUTION_CHECK`，并回读确认可写
- 禁止跨系统混用路径；禁止用 `C:\`、`/tmp`、runtime workdir 代替任务目录

## 标记位写入规范（强制）

- 标记位必须经 `artifacts.emit_markers(hits)` 写入；禁止自己拼 `  DEV(COM): code: value` 裸行（无时间戳，校验会直接报错）
- 窗口结束或任务收尾调 `artifacts.flush_markers()`，输出 summary 类标记的汇总行
- 码表 `markers/catalog.json` 的 `log_policy` 决定频率：`always` 每条都写、`change` 值变化才写、`summary` 只在收尾汇总一行
- 单个 code 在单窗口出现超过 50 次即视为刷屏，必须改成 `change` 或 `summary`
- 关键行（reset / version / bootReason / 结果判定）保持 `always`，不得降级

## 标记位回填（每轮任务后强制）

profile 不是一次写完的：**真实日志里总有没覆盖的标记，每轮任务后用当轮 `serial_logs/` 回填一次**，这是补全 profile 最快、最有效的方法。禁止靠猜正则，禁止拖到"下个任务再说"。

### 正式测试前的自检门禁（强制，先自检再压测）

自己写的 profile，**必须先验证 `tool.log` 里的标记对不对，确认没问题才能正式执行测试**；不通过就改、就调，不许直接开正式压测。

1. 用 **1 轮短跑**或真实日志 replay 生成一份 `tool.log`；
2. 逐条对照当轮 `serial_logs/` 原始行，检查**值**而不是条数；
3. 全部通过才允许正式测试。

| 检查项 | 不合格示例 |
|---|---|
| 值完整 | `wakeup data:{`、`ota download fin` |
| 语义正确 | 唤醒词写成 `intent`；`algo info` 当成 `asrResult` |
| 端口正确 | `dl_complete` 出现在 CSK_A（应在 HISI_C） |
| 不重复 | 同一时刻同一 code 两条（`asrTimeout`） |
| 不刷屏 | 单 code 单窗口 > 50 条 |
| 动作/结论分离 | `[ACTION]` 里出现 `verdict=` / `resp=` |
| 时间基准 | 用采集时间算间隔，未用设备内层时间 |
| 缺项有交代 | 该有没有，且未在 `capabilities`/`markers_absent` 说明 |

证据：至少 3 组「原始行 → `[MARK]`」对照 + 1 条反例。结论写 `[TASK] profile 自检 PASS|FAIL`；FAIL 立即停止，不得进入正式测试。

**可复用案例**：`docs/jinyiwei/cases/` 存放「原始日志摘录 + 对应 profile 规则 + 错误修正 + 反例」的项目案例，接入新项目时先查这里有没有同类芯片/场景，直接抄规则再改端口。
- `NOAH-413-ota-wake-markers.md`：CSK6 + HISI，OTA 与唤醒并行，含 `miniplayer/soundplayer` 播放类标记的别名映射。

## 结果目录语义（强制）：一次任务执行 = 一个结果目录

- 一次用户指令（执行任务）= 一个结果目录，按 `task_id` 隔离，由触发方显式指定（`--run-dir`）；**不要用进程级全局 `LSTEST_RUN_DIR`**，同机多任务会串台；
- 目录稳定靠「进程不退出」：读串口/解析/状态机/播报必须内部容灾，异常在循环内消化；真重启才可能新建目录，必须记 `[TASK] restart pid=<new> reason=<crash|watchdog|manual>`；
- **执行期间一律复用**：换轮次、单元收口、进程崩溃重启、watchdog 拉起、补跑，都写同一目录，不得新建 `-02` / `-03`；
- **只有用户下达新指令才另起目录**：重新执行、修复后执行、增加需求执行；
- 重启必须同目录记 `[TASK] restart pid=<new> reason=<crash|watchdog|manual>`，用于区分"重启"与"新任务"；
- 串口只在进程启动时打开一次，一轮结束不关闭、不重开；只有进程真的退出才重连，并记录 `detach_reason`；
- 收尾检查 `result/` 下是否只有本次目录，多个且非用户指令触发即 `RESULT_ROOT_EXTRA`。

## 内部容灾（框架核心，强制）

长驻脚本必须自己兜住小问题：**单行解析失败、设备时间戳异常、串口短暂掉线，都不许让进程退出**。进程一退，watchdog 拉起就换 PID、换目录、断整段采集，属框架缺陷。

执行时必须做到（细则以 lstest `references/resilience.md` 为唯一真源，不在本手册重复维护）：

- 捕获分四层：进程级（`main` 兜底）、循环级（读串口）、单行级（解析/时间戳）、批次级（写盘）；
- 区分"数据脏"与"代码错"：脏数据跳过继续；`KeyError/TypeError` 这类代码错**不吞**，直接 `BLOCKED_INTERNAL_BUG`；
- 端口掉线有限重试并退避；同端口连续 3 次熔断该口；同 code 连续 3 次升级 `BLOCKED_*`；
- 时间戳越界降级为采集时间并标 `ts_source=collector`；
- 自愈必须写 `[ANOMALY]`，汇总带 `anomalies/recovered/skipped/blocked` 且计数闭合；
- 禁止 `except: pass`、裸 `except:`、用 try 兜逻辑 bug、自愈不记账。

自愈不得掩盖真实故障或把异常刷成 PASS。

## 标记位回填四步（接上）

1. **机器发现**：`python -m lstest.scripts.marker_discovery --logs result/<时间戳>/serial_logs --catalog markers/catalog.json --profile <profile>`，看 `[可新增]` / `[疑似失效]` / `[未认领]`。
2. **人工判值不值**：能否反映设备状态或动作结果、是否参与 PASS/FAIL、能否与其他标记构成时序链；三条都不满足的纯噪声不加。
3. **先查码表再决定新造**：语义对得上就用通用 code，禁止另起名字；一个事件多种写法（`plays:: 153` / `toneid[0]:153` / `tone_id[0]:153`）归到同一 code；确实没有且反复出现，先在 catalog 加 code 再写 profile。
4. **写规则并自检**：`rule_id / code / event_type / sources(role,port) / regex / presentation_capture / stage / log_policy` 一个不少。

### 硬性自检项（都真实踩过）

| 检查 | 反例 |
|---|---|
| 值必须完整 | `wakeup data:{`、`ota download fin` 都是截断错误 |
| 端口必须对 | `dl_complete` 属 HISI_C，不能出现在 CSK_A |
| 同一行不得被两条规则命中 | `asrTimeout` 每轮重复两次 |
| 唤醒词不能当意图 | `intent: HELLO HAIER` 应归 `wakeup.keyword` |
| 找不到不等于不存在 | `miniplayer status: PLAYING/COMPLETE` 就是 playStart/playStop |
| 时间基准 | 采集时间晚于设备内层时间数秒，间隔与耗时用设备时间算 |

### 交付

每条新规则给出：真实原始行、正则、**完整值**、命中 role/port、一条"不应命中"的反例。用 replay 在真实日志上验证，**不接受只报 `MARK=n`**。复查结论写 `tool.log`：

```text
[MARK] 复查 新增=<n> 失效=<n> 未认领=<n>
```

完整流程见 lstest `references/marker-backfill.md`。

## 长任务引擎（强制）

任何**超过单次工具调用时长**的任务（多轮压测、长时间监控、OTA 持续观察），必须用 lstest 公共引擎，**禁止自己写 while 循环**、禁止把长过程阻塞在一个工具调用里。

### 三种场景，同一套命令

```bash
# 调试：1 轮（默认），前台跑完即回
python -m lstest.scripts.longrun start --name dbg --work-dir work --rounds 1 \
    -- python work/one_round.py --round {round}

# 短测：3 轮
python -m lstest.scripts.longrun start --name smoke --work-dir work --rounds 3 \
    -- python work/one_round.py --round {round}

# 压测：500 轮，必须 --detach（立即返回），每 50 轮上报
python -m lstest.scripts.longrun start --name soak --work-dir work --rounds 500 \
    --milestone-every 50 --issue <issue-id> --detach \
    -- python work/one_round.py --round {round}

# 长监控：--infinite 必须显式声明
python -m lstest.scripts.longrun start --name ota --work-dir work --infinite --detach \
    --interval 60s -- python work/one_sample.py
```

### 智能体只做三件事

| 动作 | 命令 |
|---|---|
| 启动 | `... start ... --detach`（立即返回 pid） |
| 查进度 | `python -m lstest.scripts.longrun status --name soak --work-dir work` |
| 停止 | `python -m lstest.scripts.longrun stop --name soak --work-dir work` |

### 引擎自带（项目不用实现）

- **断点续跑**：每轮写 `work/longrun_<name>.state.json`，重启从 `completed+1` 继续
- **里程碑**：每 N 轮写 `work/longrun_<name>.milestones.jsonl`，可自动发 Issue 评论
- **停止文件**：`work/STOP_<name>`，每轮检查，无需杀进程
- **磁盘门限**：剩余低于阈值转 `blocked`，不继续写
- **每轮日志**：`work/rounds/<name>_00001.log`，失败可单独回看
- **隐藏启动**：`launch_hidden` 用 `CREATE_NO_WINDOW` + 窗口枚举验证，不弹任何窗口

### 铁律

- **默认 rounds=1**：不传参数就不会无限跑
- **无限必须写 `--infinite`**：防止调试误调用占住设备
- **长任务必须 `--detach`**：否则阻塞工具调用，任务被判卡死
- **一轮一条命令**：用 `{round}` 占位，项目只实现「跑一轮」，循环交给引擎

### 参数由智能体填写（强制）

长跑参数不是固定的，**由你（智能体）根据任务目标填写**，规则如下：

| 参数 | 怎么填 | 禁止 |
|---|---|---|
| `--rounds` | 目标次数只能来自 Issue 描述或用户明确指令 | 不得自行编造；缺失时先问，不要猜 |
| `--duration` | 用户给时长时用（如 `4h`），与 rounds 二选一 | 不得同时给 rounds 和 duration |
| `--infinite` | 只有用户明确要求“持续监控/不要停”才用 | 不得默认无限 |
| `--milestone-every` | `max(10, 目标次数/10)`，让里程碑有节奏 | 不得省略（默认 50 可能整场只有一次） |
| `--issue` | 必填本任务 Issue ID，里程碑回到任务 | 不得留空 |
| `--detach` | 长任务必须加，立刻返回 pid | 不得省略（会阻塞工具调用） |
| `--work-dir` | 固定任务目录下的 `work` | 不得写临时目录 |

三档参考：

```bash
# 调试：1 轮，确认流程通
--rounds 1

# 短测：2-5 轮，可前台跑完
--rounds 3

# 压测：按目标次数，必须 detach + 里程碑 + issue
--rounds 500 --milestone-every 50 --issue <issue-id> --detach
```

启动后必须做三件事：

1. 立刻 `status` 回读，确认 `status=running` 且 `completed` 在增长
2. 把实际参数写进 `plan.md` 与 `task.json` 的 `inputs`
3. 收尾时汇总：总轮次、PASS/FAIL、每轮均耗时、异常次数

反例（都会出问题）：省略 `--rounds` → 默认 1 轮，任务被误判完成；省略 `--issue` → 里程碑没人看见；
省略 `--detach` → 工具调用阻塞，被判卡死；自己改目标次数 → 与 Issue 要求不符。

## 阶段性标记位复查（强制）

每个阶段结束（首轮调试完成、每轮压测结束、任务收尾前）必须执行一次：

1. 运行 `python -m lstest.scripts.marker_discovery --logs result/<时间戳>/serial_logs --catalog markers/catalog.json --profile <项目 profile>`
2. 读三张表：
   - `[可新增]` 日志里有、profile 未配置 → 确认后补 `event_rules`；`catalog.json` 没有对应 code 时先加 code
   - `[疑似失效]` profile 配了但日志从未命中 → 查正则是否多了行首锚点或假设了不存在的前缀，或换命令词重试
   - `[未认领]` 没有任何规则匹配的日志行（按次数排序）→ 逐条判断是否有判定价值，有价值就纳入
3. 复查结论写进 `tool.log`：`[MARK] 复查 新增=n 失效=n 未认领=n`
4. 项目固定信息（必抓标记、串口与波特率、协议帧方向、资产路径）同步沉淀到知识库的项目画像条目

禁止：未验证的正则直接进 profile；把噪声行当标记；只看单轮日志就断定“设备不输出该标记”（须换命令词或换场景再试）。

## 严格照 lstest 框架执行（强制）

- 结果目录：`result\<YYYYmmddHHMM>\` 时间戳运行目录，内含六项 `serial_logs/`、`burn_logs/`、`tool.log`、`cases.csv`、`results.csv`、`task.json`
- `tool.log` 由 lstest 渲染器生成，禁止手写或自拼字段；设备动作走 `artifacts.emit_action()`
- 串口日志名固定：`YYYYmmddHHMM_<被测设备名>_<COM口>_<csk|hisi|other>_<a|b|c|d>.log`
- 时间口径：记录字段与文件名秒级，仅日志流（`tool.log`、串口行）允许毫秒
- 串口生命周期：默认不断开，只有 `TASK_DONE` / `INTERRUPT` 两种合法断开
- 禁止自创：不得自建 `snapshot_*`、`summary_latest.md`、`analysis.*`、`manifest.json`、`monitor/`、`prev_result_*`、`runs/`、`archive_*`
- 框架缺能力时报 `NEEDS_REVIEW` 并说明缺口，由体系侧补；不得现场发明自己的结构


## 基础能力清单（6 项，2026-12 更新）

> 本清单是智能体指令里「基础能力」段的真源；指令同步时以此为准。

1. **设备识别（板卡/USB/串口/声卡）**
   - 端口与角色来自 `device-io` 或 USB 树，**禁止用 `Win32_SerialPort` 直接判定**（CH344 的 B/D 口可能不出现，会误判"端口变了/板子掉了"）；
   - 生成当次 `port-map.json`，跨节点不复用 COM；识别结果写 `plan.md`。
2. **VCOM 控制与上下电/复位**
   - 归动作层：`[ACTION]` 只记动作 + 参数 + 回执码（如 `switch1.on rc=0`）；
   - 回执必须校验并落账，失败分类重试，连续失败 `BLOCKED`；
   - **不设授权门禁**：任务需要就执行，授权由任务侧决定。
3. **串口采集、解析与结构化事件**
   - 单进程独占、常驻不重开（`--hours 0`）；只有 `logs/STOP` 才停；
   - **内部容灾**：循环 `try/except/finally: continue`；异常三分（skip / 有限重连 / 致命）；设备时间戳越界降级为采集时间并标 `ts_source=collector`；
   - 单实例 PID 锁 + 心跳；watchdog 只在进程真死时拉起。
4. **烧录与版本验收**
   - 资产优先级：任务固件包内自带工具 > 任务 material 明确声明 > 公共 OSS；
   - CSK6 `strap_release=after_burn`（boot 保持到烧录结束）、CSK7 `before_burn`；hex 镜像去 `-a`；成功标记兼容 hex/img 措辞；
   - 判定：WRITE SIZE 匹配 + 设备 MD5 匹配 + 标记齐全 + exit 0，缺一即 FAIL。
5. **播报/录音/唤醒/命令词判定**
   - 播放类别名映射：`miniplayer status: PLAYING/COMPLETE` = start/stop，`plays::`/`toneid` = playId，`offline_tts_callback tts:` = 播报内容；
   - 唤醒成功四类证据（识别结果 / 状态变化 / 响应播报 / 协议帧），不能只看识别；
   - **「OTA 期间唤醒」与「OTA 成功后唤醒」分开判**；重启静默窗内无响应不算失败；
   - 失败分类：`wake_timeout` / `wake_error` / 静默窗排除。
6. **并行、隔离、降级、恢复与证据**
   - 六层汇总：按 `unit_id` 聚合轮次/成功率/耗时/版本对照/并行动作关联；
   - **8090 四类上传**：`01-task` / `02-plan` / `03-scripts` / `04-artifacts`（04 抽取：异常前后 50 行、正常头尾 20 行、必留 tool.log+summary+manifest）；
   - **提取以 plan_item 为主键**，正常用例必须沉淀；候选含 claim+evidence+scope+价值分+去重，状态 `READY_FOR_MIKA`；
   - 每 5 轮自报；一次任务执行 = 一个结果目录，重启复用不新建。

## 知识包上传主链（替代旧 objects/batches 入口）

新建知识或补传证据时，必须走 `knowledge-groups`，一次上传一个不可变 batch，最终封存完整 snapshot：

```text
resolve group
  -> read current snapshot
  -> HEAD blobs / PUT only missing
  -> POST group batches (changes + execution_context)
  -> POST /storage/v1/batches/{batch_id}/seal
  -> verify snapshot_id + snapshot_sha256 + coverage
```

- 回执至少包含：`group_id`、`batch_id`、`trace_id`、`snapshot_id`、`snapshot_sha256`、file_count、total_bytes、add/replace/reuse、`state=SEALED`。
- `trace_id` 可省略并由 8090 生成 `trc-<32 hex>`；如自行提交，必须匹配 `^trc-[0-9a-f]{16,64}$`，禁止使用 `trace-*`、任务号或自由文本。
- 同一任务后续只补少量文件时，仍写入同一 group，并以 `base_snapshot_id=当前 snapshot` 提交；不得另开一个孤立 group。
- `execution-evidence` 必须有 task/run/node、checks 和 log_sample；`document/plan/reference/skill` 允许没有设备执行证据，但仍必须有文件本体 bytes/SHA 和来源说明。
- 缺失字段统一 `NA-*`（见 `contracts/naming/absence-registry.json`），禁止 `null` / 空串 / `unknown` / `未归属`。
- 上传完成只回报 `SEALED / 等待提炼`；不得回报已提炼、已审核或已入库，除非 8091 trace 明确出现对应状态。
- 8091 intake 消费失败会保留重试和死信；若回执显示 `legacy_no_snapshot`，说明调用方仍在走旧 batch 路径，必须改用 knowledge-group 重传。
