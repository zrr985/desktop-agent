# 报告问答方案对照

## 三方案对照

加 `--include-direct` 选择三方案协议 `report-comparison-three-way-v1`。默认保留原来的两方案入口。四题来自同一份开发题集 `report-comparison-v1.json`，参考信息留在评测端。无需启动 Uvicorn。

| mode | 模型看到什么 | 一题最多请求 |
| --- | --- | ---: |
| direct | 一条固定系统指令和用户原问题。无工具、无报告、无历史 | 1 |
| fixed_report | Python 先检索，再给模型问题与检索证据 | 1 |
| agent | 首次提供问题和工具说明，模型选工具后由程序校验执行，结果回传 | 4 |

先在 desktop-agent 目录预览。预览不加载密钥，不发请求，不写报告。

```powershell
..\.venv\Scripts\python.exe -X utf8 -m evals.compare_reports --include-direct --dry-run
```

真实运行会消耗模型额度。保持 Git 工作区干净，生成专用于本题集的条件清单，再使用本次路径启动。单轮共 12 次任务，若每题 Agent 请求两次则共 16 次模型请求，最多 24 次。总费用随实际用量变化。不自动重试，Ctrl+C 会停止后续任务。首次对照仅跑一轮。

```powershell
..\.venv\Scripts\python.exe -X utf8 -m evals.manifest --case-file .\evals\report-comparison-v1.json
$manifest = (Read-Host '粘贴本次条件清单路径').Trim().Trim('"')
..\.venv\Scripts\python.exe -X utf8 -m evals.compare_reports --include-direct --manifest $manifest
```

题与题之间轮换三种方案的起始位置。每轮每题各跑一次，各自新建客户端。以 `batch_id`、`repeat_index` 和 `case_id` 对齐，三方案用 `group_index` 标记同一组，原双方案继续用 `pair_index`。题集里的 `expected.comparison_protocol` 保留原题集标识，以记录顶层 `comparison_protocol` 区分本轮协议。失败记录和成功记录一样保留。每次输入、输出与使用量都保存在本地 JSONL 中。

### 怎样核对三方案结果

1. 先检查输入隔离。direct 的 `model_requests[0].input.messages` 应只有 system 和 user，用户消息与原问题完全一致。成功时 `response.tool_results` 和 `evidence_ids` 均为空列表。异常工具请求要报错，不能执行。
2. 参考[四题标准](report-comparison-protocol.md)分别看事实、引用、任务完成以及有没有猜测。direct 的工具与必需引用记为不适用。若无法确定，记为信息不足，不把它算成已答出数值。即使碰巧猜对也要单独记录无依据的断言。Q05 区分“我没看到报告”与“查过的片段未提及型号”，直接回答没有证据确认报告缺项。
3. 运行 `python -m evals.check_report_citations 原始报告.jsonl` 离线检查。direct 未引用时为 `not_required`，虚构可识别的编号仍会触发 `failed`。三组均需复核语义，`completed` 只表示函数返回了回答。
4. 限于同批四题比较。模型可见证据、调用预算和消息形式存在差异，不将分数变化归因于单一模块。若需统计重复成功率，另建多轮批次。

## 原有双方案对照

目标是先在同一条件下取得可比较的证据，再按[预定判据](report-comparison-protocol.md)复核质量，最后比较开销。当前脚本仅采集，不把“完成请求”自动判成“回答正确”。此前固定流程Q01单题观察不计入这批。

默认是一轮八次任务。首批之后新增的小规模重复使用`--repeats 2`，共16次任务，第二轮对调每题先后顺序；安排、字段和复核范围见[重复计划](report-comparison-repeat-plan.md)。它另存新批次，不覆盖首批失败。

## 一、先看整体框架

```text
读取四题（参考答案留在评测端）
  → 核对本题集的新清单与干净Git版本
  → 读取一次配置，两边使用同一份配置
  → 按预定顺序执行八次任务
      固定流程：原问题 → 本地检索 → 一次模型生成
      Agent：原问题 → 模型选择工具 → 本地执行 → 模型回答
  → 每次完成/失败立即保存一行报告
  → 人工核对事实、证据、引用与编造
  → 再比较请求次数、Token和耗时
```

两边在同一CLI进程直接调用应用函数，不经过FastAPI/Uvicorn，不要求先启动网页服务。SDK仍然通过HTTPS请求百炼。它比较应用流程，不测试HTTP路由、网页或并发。

## 二、怎样运行

在desktop-agent根目录执行。第一条只预览，不加载模型配置、不调用模型、不保存报告：

```powershell
..\.venv\Scripts\python.exe -X utf8 -m evals.compare_reports --dry-run
```

正式运行前，提交代码并保持工作区干净，为四题生成新清单：

```powershell
..\.venv\Scripts\python.exe -X utf8 -m evals.manifest --case-file .\evals\report-comparison-v1.json
```

复制输出中“条件清单”后面的完整JSON路径，再执行：

```powershell
$manifest = (Read-Host '粘贴刚生成的条件清单完整路径').Trim().Trim('"')
..\.venv\Scripts\python.exe -X utf8 -m evals.compare_reports --manifest $manifest
```

这一步会计费：四题各两种方案，共八次任务；通常固定流程四次模型请求、Agent约八次，共约十二次模型请求。实际次数取决于Agent行为，当前每道Agent题最多四次请求，固定流程最多一次。单次SDK超时配置相同，不代表任务总预算相同。

顺序固定为Q01固定→Agent，Q03 Agent→固定，Q05固定→Agent，D05 Agent→固定。题号只用于评测标记，应用函数只接收原问题。不会把参考答案或参考片段ID发给模型。固定流程自行选出证据，Agent自行提出工具调用。

脚本打印每次结果与本地报告路径，报告位于reports/report-comparison-dev-*.jsonl。不自动重试，失败也保存；不要只挑成功题重新拼成一批。Ctrl+C会尽量保存当前中断尝试、返回130并停止后续任务；强制终止进程/断电无法保证写入，已经逐行保存的前面尝试仍可读取。报告写入失败会停止运行，避免继续付费却丢失报告。

## 三、正常时报告保存什么

JSONL表示每行是一个完整JSON对象。一个完整批次八行，每行对应“一题在一种方案下的一次尝试”。

| 字段 | 含义和用途 |
|---|---|
| batch_id | 本批八次任务的共同编号，避免拼接不同批次 |
| pair_index / order_index | 第几对、批次内第几次尝试；核对运行顺序 |
| case_id / mode | 题号；fixed_report为固定流程，agent为原Agent |
| attempt_id | 这次评测尝试的唯一编号，不是文件摘要 |
| request_id | 本次应用调用的关联编号，同一任务的阶段日志共用它 |
| condition_manifest | 条件清单引用及批次前核对结果 |
| case_file / case_file_sha256 | 使用的题集文件及内容指纹 |
| expected | 参考题目与答案，仅用于后续评分，不作为模型输入 |
| question | 实际传给应用函数的完整原问题 |
| transport | 固定为in_process，表示直接调用函数 |
| http_status | null，此处没有本机HTTP响应，不伪造200 |
| run_status | completed为应用函数正常返回；error为已知异常；internal_error为其他程序异常；interrupted为主动中断 |
| response | 正常返回的answer与tool_results；失败时为null |
| observed_results / result_capture_scope | 成功时保留函数返回的结果；失败时仅能从已记录的模型输入取回部分结果，不声称是所有执行状态 |
| evidence_ids | 已观察到的证据片段ID，方便核对检索；有片段不等于片段能支持答案 |
| model_requests | 每次生成调用的实际输入参数副本、返回内容、usage、状态和耗时 |
| model_call_count | 本任务观察到的SDK生成调用次数，包含失败调用；不是工具次数或任务次数 |
| total_tokens | 所有生成调用的total_tokens之和；任意一次usage未知则整体为null，不能当0 |
| elapsed_seconds / timing_scope | 从新建SDK客户端前到关闭完成后的任务耗时及计时范围，两边相同；不含清单核对和报告写入 |
| model_config | 请求模型、单次超时、SDK重试数和本方案调用上限；不含Key或Base URL |
| error_type / error_http_status | 异常类名及上游异常携带的HTTP状态；不是本地接口状态，不保存异常原文 |
| trace / trace_status / notes | 按request_id关联的阶段日志及可用性说明；complete仅指找到结束记录，不代表答案通过 |
| review_status | pending，等待事实、引用与编造的复核 |

model_requests中的input保存model、messages，以及实际存在的tools、tool_choice、extra_body，不记录API Key、Base URL或鉴权头。messages使用副本，后续追加工具消息不会篡改第一次请求的记录。保存的是SDK可见的生成参数，不是TLS报文抓包，也不证明远端模型权重没有更新。

报告包含完整输入和回答，仅留本地并由.gitignore排除，不自动推送GitHub。两边提示词结构不同，均完整记录；本轮是工程方案比较，不声称严格单变量消融。清单在批次开始前核对，不持续监控文件或远端服务。

## 四、怎样解释异常与结果

- 新清单不匹配、版本有改动、缺模型配置：发送请求前停止，不把它当模型回答失败。
- 模型超时：该次任务记error，保留已发出的输入与已观察到的结果，usage未知时总Token为null。其余题继续，不删除失败尝试。
- 模型空choices：记error；若服务确实返回usage则仍保留用量，失败不表示免费。
- Agent直接回答而没有检索：记录真实行为，不自动算通过，后续按题目的证据与引用要求复核。
- 结束日志写入失败：报告尽量保留输入和响应，明确轨迹不完整。不能把缺日志解释为没有调用工具。
- completed：只表示函数返回了答案；即使数字错误、引用对应错误，也可能completed。下一步仍要评分。

先对照每题回答与证据，记录两边质量是否通过，再看调用次数、Token和时间。四题一次运行只能给出这一小批观察，不能宣称稳定速度提升或长期成功率。
