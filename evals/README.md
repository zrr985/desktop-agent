# 最小 Agent 评测：先采集证据

## 引用裁判独立复核练习

H21～H24 使用四份新编的模拟报告，每份有两个需要核对的事实。先做单人独立标注，再对照级联裁判。题集内有事实参考答案，标注前请只看命令行展示的内容。

1. 在项目目录用 `python -X utf8 -m evals.blind_review --label` 逐题标注。第一位判事实，先忽略引用编号。第二位核对每项陈述紧邻的来源和原文。任一核心事实漏引、错引或未获支持，引用项记 0。直接比较已引用的数据无需另加引用。每位 1 表示通过，0 表示未通过。输入 q 可取消。本步骤离线运行，完成后打印独立保存的 JSON 路径。
2. 标注完成后，用 `python -X utf8 -m evals.blind_review --run 标注文件路径` 请求裁判。最多 8 次真实模型请求，可能计费，无自动重试。保持标注文件名、内容和题集不变。脚本会检查内容摘要。原始标注与新报告均保存在忽略提交的 reports 目录中。
3. 每题先检查两个必需 ID。缺少或出现无效编号时只请求事实分支，最终引用按规则判为不通过。其余两分支可并发，复用 split_judge 的提示词、输入分离和结果解析。事实分支可读参考答案。人工标签只在判完后做比对，不发给模型。
4. 统计有效判定覆盖率与两项同时一致率。裁判异常单列待判。只在首次运行后分析分歧，保留原始记录。这四条用于检查评分器与单人标注是否一致，不能代表真实用户任务成功率或独立第三方测试。

## 已有评测入口


用 `python -m evals.compare_reports --include-direct --dry-run` 预览[三方案对照](report-comparison-guide.md#三方案对照)。同一批四题交错运行无资料直接回答、固定检索和动态 Agent。一轮 12 次任务，真实运行最多发出 24 次模型请求。

两轮对照发现的“Q03事实正确但漏引用”已纳入[引用回归说明](citation-regression-guide.md)。可用`python -m evals.check_report_citations 原报告.jsonl`离线检查四道报告题的引用出现情况，不请求模型、不改原报告。passed 只表示 ID 检查通过。

[大模型评判练习](judge-citations-guide.md)用四份模拟回答比较 ID 检查、事实一致性和引用支持性。运行 `python -m evals.judge_citations` 可预览输入。加 `--run` 后每例请求一次千问，可能计费。

运行 `python -m evals.hybrid_citations 原始评判报告.jsonl` 可离线复算 CIT01～CIT04。它保留原判，另存带混合评分的新报告。[评分说明](judge-citations-guide.md#混合评判)解释了比较的分母与适用范围。

[引用评判留出集](judge-citations-guide.md#留出集验证)用两道题的四份模拟回答检查错引、漏引和复核值混淆。运行 `python -m evals.judge_citations --holdout` 先看输入，加 `--run` 后进行四次真实评判。与 Agent 端到端的 HO01～HO03 分开记录。

用 `python -m evals.split_judge 原始四题报告.jsonl` 预览[拆分评判](judge-citations-guide.md#事实与引用分开评判)。加 `--run` 发出八次真实请求，与历史联合评判按题比较。

用 `python -m evals.split_judge 顺序拆分报告.jsonl --concurrent` 进行[离线耗时估算](judge-citations-guide.md#比较顺序与并发耗时)。加 `--run` 发出八次真实请求，最多两个同时执行，与顺序拆分报告按题比较。

用 `python -m evals.split_judge 并发拆分报告.jsonl --cascade` 预览[级联评判](judge-citations-guide.md#级联评判)的请求安排和预计用量。加 `--run` 后，本批共七次真实模型请求，可能计费。

当前进入报告问答方案对照，先定[比较协议](report-comparison-protocol.md)：相同的四道开发报告题，比较固定检索后生成与Agent选择工具。[固定流程CLI](report-workflow-guide.md)用于单题观察，[统一配对入口](report-comparison-guide.md)用于两边八次任务采集，保存实际模型输入、证据、回答、用量和清单引用。首批采集已完成，结果逐批单独复核，原始报告仅留本地。

首批之后的小规模重复另定[两轮计划](report-comparison-repeat-plan.md)：使用`--repeats 2`，四题全部保留，共16次独立任务，相邻轮对调每题的两方案先后顺序。先定次数再运行，保留连接失败，不自动补跑。

新一轮小规模留出题与预先判据见 [holdout-v1](holdout-v1-protocol.md)。先固定标准和条件，再由本人一次运行三题；本轮不根据预跑结果调整Agent，初次失败保留。

评测条件记录与 `--manifest` 绑定见[清单说明](conditions-guide.md)：批次前核对Git、文件/题集、核心依赖和非敏感CLI配置，再将引用写入每条报告；不是环境备份或运行中服务器校验。

总体开展顺序和六题的新批次判据见 [dev-six-v1](dev-six-rubric.md)：明确标准 → 采集六题 → 分项检查与复核 → 汇总 → 定位失败 → 改进回归。旧 P02 单题脚本是入门演示，不能当成六题通用评分器。

新表达检查见 [rephrase-dev-v1](rephrase-rubric.md)。运行器可用 `--case-file` 选择另一份题集，原始题集不修改；报告会保存题集路径与 SHA256。参考答案保存在评测端，只有题目的 body 发给 Agent。

RE02 的失败、两项同义词扩展与回归步骤见 [修复记录](rephrase-fix-notes.md)。修改 Python 后先重启服务，再由本人运行真实模型回归；旧失败报告保留。

当前实现运行器，不自动评分。使用 `first-release-v1.json`，默认只运行 P02。正常 `/ask` 会调用真实千问并可能计费；脚本不自动重试。

另提供 `score_agent`，只对 P02 已保存的报告做三项结构化检查，语义和整题结论仍待人工复核。运行器与评分器分开，评分不会重新请求模型。

## 第一次运行

保留已经启动的服务，在项目根目录另开 PowerShell：

```powershell
..\.venv\Scripts\python.exe -m evals.run_agent P02
```

默认访问 8000。双击启动器使用 8014，需要指定地址：

```powershell
..\.venv\Scripts\python.exe -m evals.run_agent P02 --base-url http://127.0.0.1:8014
```

项目内虚拟环境的用户将 `..\.venv` 换成 `.\.venv`。脚本不读取模型 Key，模型配置由服务进程读取。仅支持本机 HTTP 根地址。

报告写入项目 `reports/agent-dev-时间-随机标识.jsonl`，UTF-8 编码，一行一个尝试。每次运行生成新文件，HTTP 错误和连接失败也保存。终端显示回答、工具结果、请求 ID 及报告路径。

之后可显式选择小批次，按顺序运行，不默认跑全量：

```powershell
..\.venv\Scripts\python.exe -m evals.run_agent P02 M03 Q05
```

当前服务每次问答独立，这不是一段多轮聊天。

## 数据流

```text
读取题集 P02 → 组装 POST /ask
→ 本地服务执行真实 Agent
→ 保存 HTTP 原始正文与解析后的 answer/tool_results
→ 取响应头请求 ID，关联本项目日志
→ 保存本次轨迹、耗时和可用 Token 数据
→ review_status=pending，留给人工复核
```

服务日志不存完整工具结果，运行器从 HTTP 响应的 tool_results 保存数据。工具名从匹配 ID 的日志中读取，不按结果形状猜测。日志不匹配时不会使用“最近一条”冒充本次运行。

trace 是现有阶段日志，不包含完整 messages 或每项工具的原始参数。当前能采集响应与调用阶段，完整工具参数审计和环境版本冻结属于后续步骤。

## 字段说明

| 字段 | 含义与作用 |
|---|---|
| attempt_id | 一次任务尝试的标识，不同于题号/请求 ID |
| started_at | UTC、ISO 格式的开始时间 |
| case_id / expected | 题号与本次使用的题目预期快照 |
| request | 实际 URL、方法、请求正文 |
| http_status | HTTP 状态，没拿到时为 null |
| request_id | 响应头 X-Request-ID，没拿到时为 null |
| raw_response | JSON 解析之前的原始响应文本 |
| response | 解析后的 JSON；正常含 answer/tool_results，错误可含 detail |
| run_status | 采集状态，不是评分，见下表 |
| error_type / error_message | 请求或读取异常的类别和说明 |
| elapsed_seconds | 客户端请求到响应/失败的耗时，不是单次模型时间 |
| trace / trace_status | 本次 ID 对应日志，状态为 complete/incomplete/unavailable |
| observed_tool_names | 日志里观察到的工具名；缺日志时空列表不证明没有调用 |
| total_tokens | 完整日志中每条模型请求都有用量时求和，否则 null；不把未知当 0 |
| review_status | 当前为 pending，表示等待人工复核 |
| notes / scope_note | 日志缺失提示和采集范围 |

| run_status | 含义 |
|---|---|
| response_received | 收到 2xx 和合法 JSON，仍须核对字段、事实、工具与引用 |
| http_error | 收到非 2xx 和合法 JSON，保留错误信息 |
| invalid_response | 正文不是合法 JSON，原文与状态仍保留 |
| request_error | 连接、超时、读取或解码异常，可能没有完整响应 |

trace_status=complete 仅表示找到 finished，不等于任务正确。如果服务运行于另一份检出目录，当前脚本可能找不到对应日志，先核对路径。

## 人工核对 P02

固定样例参考值 conflicts=1。检查 HTTP 200、实际 preview_demo 轨迹、tool_results 中的 conflicts、答案是否忠实、有无编造冲突细节或声称执行整理。不要仅因回答包含数字 1 就判通过。

当前未自动评分，也未保存文件前后快照。工具只读设计及原有只读测试可作旁证，不能冒充此次运行的文件状态独立验证。无隐藏推理采集。

默认 HTTP 等待配置 120 秒，可通过 `--timeout` 修改；它不是模型参数或整个批次的严格墙钟截止时间。客户端超时后，服务端可能仍在执行，应先查日志，避免连续重跑。

报告可能包含问题与资料原文，只留本机；reports 已被 Git 忽略。正式代码/数据版本冻结、完整任务评分、重复运行统计与状态快照仍待后续学习，不把本脚本称为完整评测系统。

## 检查已保存的 P02

服务可以关闭。在项目根目录运行，将文件名替换为自己的原始报告：

```powershell
..\.venv\Scripts\python.exe -X utf8 -m evals.score_agent .\reports\agent-dev-20261210T120352Z-9132472c.jsonl
```

原始 JSONL 不修改，同目录生成 `原文件名-checks-时间-随机标识.jsonl`。

三项自动检查：HTTP 是否 200；完整同请求 ID 的日志里是否有 preview_demo 成功；预览汇总 conflicts 是否为整数 1。参考值来自固定样例人工核对，独立于本次实际输出以及报告中的 expected 文案。当前不审计全部工具参数，不检查所有预览字段，也不判断答案措辞。

| 输出 | 含义 |
|---|---|
| automatic_status=passed | 上述三项自动检查通过，不表示整题成功 |
| automatic_status=failed | 至少一个可确定的自动条件不满足 |
| automatic_status=needs_evidence | 已有条件未失败，但工具日志不完整或不能关联，需补证据 |
| automatic_status=unsupported | 当前不是 P02，评分器暂未支持，不判失败 |
| checks 中 unverified | 该项证据不足，不等同于工具确实未执行 |
| review_status / task_status=pending | 答案忠实性、额外编造及只读证据仍待复核，没有整题通过结论 |

检查报告保留源报告路径、attempt_id、request_id、三项检查理由、待复核答案与人工判据。不会生成整体成功率；不要把三项自动条件的通过数当成 Agent 任务成功率。

## 保存一条人工复核

使用 `review_agent` 读取 score_agent 的检查报告，不请求服务或模型。一次只处理一条 P02 检查记录，避免把同一人工判断批量套给不同答案。

```powershell
$report = '.\reports\agent-dev-20261210T120352Z-9132472c-checks-20261210T121853Z-8095e128.jsonl'
..\.venv\Scripts\python.exe -X utf8 -m evals.review_agent $report --answer passed --claims passed --readonly unverified --note "回答为1，与工具一致；没有编造冲突细节；未采集文件前后快照。"
```

这是本次 P02 已知证据的示例，不要不看答案就套用。`--claims passed` 表示“无额外编造/执行声称”这项检查通过，不是表示答案中存在编造。

三项值必须显式填写 passed（证据支持通过）、failed（明确不满足）或 unverified（证据不足），理由不能为空。

| 字段 | 作用 |
|---|---|
| manual_checks | 保存三个分项：answer_faithfulness、unsupported_claims、read_only_evidence |
| review_id / reviewed_at | 本次复核的标识及 UTC 时间 |
| review_method | manual_cli，说明由操作者通过命令声明结论，不是模型或规则自动判断语义 |
| review_note | 复核理由及证据缺口 |
| source_checks / source_checks_sha256 | 来源检查报告的路径及文件摘要，便于核对对应版本；不是数字签名或身份认证 |
| review_status=partial | 有人工项证据不足，但已保存当前意见 |
| review_status=completed | 三个人工项都有通过/失败判断；不表示任务一定成功 |
| task_status | failed：任一确定条件失败；passed：自动与所有人工条件均通过；其余 pending |

本次只读项 unverified，因此复核记录为 partial、整题 pending。这是对已知证据的诚实记录，不是脚本失败；旧请求没有保存文件快照，不能事后补造。后续若安排新的带状态核验尝试，应保存为新的运行记录。

原始运行报告和检查报告都保留，生成新的 `检查文件名-review-标识.jsonl`。流程为：运行证据 → 自动检查 → 人工声明与理由 → 复核报告。工具只保存声明及按条件合并结论，不会证明操作者确实完成了所有观察，也不会生成总体成功率。

## 运行离线验证

```powershell
..\.venv\Scripts\python.exe -m unittest discover -s tests -p test_eval_runner.py -v
..\.venv\Scripts\python.exe -m unittest discover -s tests -p test_eval_scorer.py -v
..\.venv\Scripts\python.exe -m unittest discover -s tests -p test_eval_review.py -v
```

测试使用临时目录与模拟 HTTP 服务，不请求千问。
