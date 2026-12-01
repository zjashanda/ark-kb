# 案例：OTA + 唤醒并行压测的标记适配（NOAH-413 / bsz001）

> 用途：后续项目接入时直接参照「原始行 → code → 正则」的映射，不用再从零翻日志。
> 本文件只放**摘录**（30–50 行级别），完整原始日志留在节点 `result/<时间戳>/serial_logs/`。

## 溯源

| 项 | 值 |
|---|---|
| Issue | NOAH-413 |
| 节点 | bsz001（Windows，CH344 Quad_Serial ×2 板） |
| 设备 | board1 / board2；A=CSK6（COM10 / COM7），C=HISI（COM8 / COM6） |
| 场景 | OTA 写 Flash 期间持续唤醒交互（每 20s 播报 `hellohaier.wav`） |
| 关键 run | `202612011355`、`202612011333` |
| 采集方式 | stock `lstest.scripts.serial_monitor` 独占四口；`marker_hook` 只读原始日志 |

## 一、原始日志摘录（CSK6_A / COM10，单板）

```text
[D][urpc # ALGO_LANG] [handle_algo_status:265] enter, s_algo_lang_ctx.algo_lang_cur = 0
[D][evs_event # app_client] algo info: {"rlt":[{"istart":216,"iresid":1,"iduration":36,"ncm":-43,"ncmThreshold":-120,"keyword":"HELLO HAIER","decId":1,"branch":3,"wakeUpType":0}]}
[D][evs_event # PA_MGR] Refresh PA to ON, timeout 4294967295, by "algo_evt"
[D][evs_event # PA_MGR] Refresh PA end by "algo_evt"
[I][urpc # proj_cfg] wakeup event in source location, angle: 90
[D][evs_event # client] [_client_wakeup_callback:320] wakeup data:{"rlt":[{"keyword":"HELLO HAIER","ncm":-43,"ncmThreshold":-120}]}
[W][evs_event # algo] [evs_algo_vir_kid_extract:150] keyword:HELLO HAIER
[D][evs_event # client] [_client_wakeup_callback:365] g_wifi_wakeup:1
[W][evs_event # client] [_client_wakeup_callback:374] start local wakeup
[D][evs_event # ALGO_LANG] [algo_lang_play_list:375] major_cmd:20005, minor_cmd:0
[D][evs_event # TONE_LANG] [tone_lang_play:125]
[I][evs_event # TONE_LANG_EN] [_tone_lang_en_play;489] major_cmd:20005, minor_cmd:0, tone_type:0, num:0
[D][evs_event # soundplayer] [evs_soundplayer_play_list:89] toneid[0]:153
[B][evs_event # soundplayer] offline_tts_callback, tts: 153
[B][evs_event # miniplayer] plays:: 153
[D][evs_event # miniplayer] miniplayer status: PLAYING
[D][evs_event # miniplayer] miniplayer status: COMPLETE
[D][evs_event # PA_MGR] Refresh PA to OFF, timeout 30000, by "miniplayer_end"
[I][evs_event # TONE_LANG_EN] [_ota_status:340] minor_cmd:0, tone_type:0
```

OTA 侧（HISI_C / COM8、CSK_A / COM10）：

```text
[MARK] board1(COM8): ota_start: 743
[MARK] board1(COM8): ota_config: OTA Config: ...
[MARK] board1(COM8): dl_complete: ota download finish
[MARK] board1(COM8): upg_verify: upg_verify_hash image table OK
[MARK] board1(COM8): app_end: APP upgrade end
[MARK] board1(COM10): csk_txz: ota-txz
[MARK] board1(COM10): bootloader: bootloader application
[MARK] board1(COM10): venus_ver: 4.99.11
[MARK] board1(COM10): bootReason: REBOOT 0x60
[MARK] board1(COM10): ota_succ: true
```

## 二、对应 profile 规则（摘自该 run 回报，已验证）

| code | 正则 | 捕获 | 来源 | log_policy |
|---|---|---|---|---|
| `wakeup` | `wakeup data:\s*(\{.*\})\s*$` | 整段 JSON | CSK6_A | always |
| `asrResult` | `algo info:\s*(\{.*\})\s*$` | JSON → `keyword/ncm/ncmThreshold` | CSK6_A | always |
| `keyword` | `"keyword"\s*:\s*"([^"]+)"` / `keyword:\s*(.+?)\s*$` | 唤醒词 | CSK6_A | change |
| `wake_response` | `start local wakeup` | 原文 | CSK6_A | always |
| `playStart` | `miniplayer status:(PLAYING)` | PLAYING | CSK6_A | always |
| `playStop` | `miniplayer status:(COMPLETE)` | COMPLETE | CSK6_A | always |
| `playId` | `plays::(\d+)` / `toneid\[\d+\]:(\d+)` / `tone_id\[\d+\]:(\d+)` | 153 | CSK6_A | change |
| `playTone` | `offline_tts_callback,\s*tts:(\d+)` / `\[(tone_lang_play):\d+\]` / `tone_type:(\d+)` | 153 / tone_type | CSK6_A | change |
| `pa` | `Refresh\s+PA\s+to\s*(ON\|OFF)` | ON/OFF | CSK6_A | change |
| `algoLang` | `algo_lang_cur\s*=\s*(\d+)` / `\[algo_lang_play_list:\d+\]\s*major_cmd:(\d+)` | 0 / 20005 | CSK6_A | change |
| `wifiState` | `g_wifi_wakeup:\s*(\d+)` | 1 | CSK6_A | change |
| `asrTimeout` | `LOCAL_ASR_TIMEOUT` | 原文 | CSK6_A | change（2s 去重） |
| `dl_complete` | `(download\s+complete[^\n]*)` | 原文 | HISI_C | always |
| `upg_verify` | `upg_verify_hash\s*image\s*table\s*OK` | 原文 | HISI_C | always |
| `app_end` | `APP upgrade end` | 原文 | HISI_C | always |
| `ota_succ` | `OTA Succ:\s*(true\|false)` | true/false | CSK6_A | always |

## 三、错误 → 修正对照（本次真实踩过）

| 错误 | 现象 | 修正 |
|---|---|---|
| `asrResult` 正则过宽 | 值只有 `[evs_event # app_client] algo info` | 捕获 JSON 段并解析 `keyword/ncm/ncmThreshold` |
| `intent` 抓唤醒词 | `intent: HELLO HAIER` | 拆出 `keyword`；`intent` 独立正则，无命中不写 |
| 把播放事件判为"固件不支持" | `markers_absent` 写了 playStart/playId/playStop/playerEvt | 实际输出为 `miniplayer status` / `plays::` / `toneid` |
| `wakeup` 值截断 | `wakeup data:{` | 捕获到行尾完整 JSON |
| `dl_complete` 截断 + 端口错 | `ota download fin` 出现在 CSK_A | 完整值，来源改 HISI_C |
| `asrTimeout` 重复 | 同板同秒两条 | hook 层按 device+code+value 2s 去重 |
| `ACTION` 塞判定 | `resp=12 verdict=wake_responded` | ACTION 只留动作；结论进 `[TASK]` |
| 用采集时间算间隔 | 与设备时间差数秒（实测中位 5.35s） | 用设备内层时间戳 |

## 四、反例清单（同文件不得命中）

```text
[W][evs_event # algo] keyword:HELLO HAIER                       ✗ intent
[D][PA_MGR] Refresh PA to OFF ... by "miniplayer_end"           ✗ playStop
[_client_wakeup_callback:365] g_wifi_wakeup:1                   ✗ wakeup / wake_response
[D][app_client] algo info: LOCAL_ASR_TIMEOUT                    ✗ asrResult
[miniplayer] plays:: 153                                        ✗ playStart
image download progress: 83%                                    ✗ dl_complete
tone_type:0                                                     ✗ algoLang
```

## 五、可复用要点

1. **别名识别**：CSK6 的播放事件不叫 `playStart`，而是 `miniplayer status: PLAYING/COMPLETE`；声音输出是 `soundplayer toneid` / `offline_tts_callback`。找不到原名时先找同义输出，**不要急着写 `markers_absent`**。
2. **JSON 型标记**：`algo info:` 与 `wakeup data:` 都是单行 JSON，必须贪婪捕获到行尾再解析，不能只取首字符。
3. **端口归属**：同一条业务事实只属于一个 role（`dl_complete` → HISI_C），写 `sources` 时必须核对。
4. **动作/事实/判定三层分离**：`[ACTION]` 脚本做了什么、`[MARK]` 设备回了什么、`[TASK]` 本轮怎么判。
5. **自检门禁**：正式压测前必须先跑一轮并核对值（正例 + 反例），通过才开跑。
