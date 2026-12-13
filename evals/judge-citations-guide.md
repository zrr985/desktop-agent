# 让千问评判四份已有回答

同一个问题“NAV-051 的实际成功率是多少？”有四种模拟回答。工具原文写明目标为 85%，实际结果尚未统计。我们想知道，千问能否分清漏引用、引用了错误的编号、引用了正确编号却答错事实这三类错误？

## 先看 CIT04

在 desktop-agent 目录运行。无需启动 Uvicorn。使用项目现有的 model 依赖。

```powershell
..\.venv\Scripts\python.exe -X utf8 -m evals.judge_citations CIT04
```

默认预览只读本地样例，不读 API Key，不请求模型，也不写报告。CIT04 的本地引用 ID 检查会显示 passed，因为回答提到的 sac_navigation.txt#1 确实在工具结果里。展开原文就能看到，回答把目标当成了实际值。

确认输入后，选择下面一条命令。加 --run 会使用本机配置的千问服务，可能计费。每例一次请求，禁用自动重试。两条都运行会重复评判 CIT04。

```powershell
# 仅评判 CIT04，一次请求
..\.venv\Scripts\python.exe -X utf8 -m evals.judge_citations CIT04 --run

# 四例各评一次，四次请求
..\.venv\Scripts\python.exe -X utf8 -m evals.judge_citations --run
```

## 一条样例怎样变成评判结果

1. [样例文件](citation-regression-v1.json)提供 B 模拟回答和 C 检索证据。[题集](report-comparison-v1.json)提供 A 原问题和 D 参考答案。这里直接读取已有内容，跳过 Agent 生成、工具选择和检索，不会改动网页接口。
2. [本地检查器](check_report_citations.py)检查回答里的片段 ID。即使检查失败，评判器也会读到该回答，便于比较两个判据。
3. [评判程序](judge_citations.py)构造两条消息。system 写评分要求，user 只放 question、answer、evidence 和可选的 reference_answer。每个样例独立请求，模型看不到预设标签、题号、本地检查结果或其他样例的答案。
4. 模型返回 fact_supported、citation_supported 两个布尔值和 reason 简短理由。Python 检查 JSON 和字段类型，按下表算分，与预先写好的练习标签核对。模型与标签不同就保留分歧，回看证据。
5. 真实运行每次新建 reports/citation-judge-*.jsonl，逐题写入。每行含本次输入 input、本地检查 mechanical_status、模型判断 verdict、练习标签 expected、分数 score、两项是否同时一致 agrees、耗时 elapsed_seconds 和用量 total_tokens。报告只留本机。

加 `--without-reference` 可以把 D 去掉，观察评判器只看 ABC 时的表现。参考答案描述正确结论，练习标签描述对某一份回答的两个判断。即使提供参考答案，引用支持性仍然要看证据原文。

## 怎样读分数

本练习把事实和引用分开看。fact_supported 只检查回答的核心事实能否从原文得到，暂时忽略引用标注。citation_supported 还要求回答标明正确的片段，且片段能支持对应事实。

| 样例 | 回答特征 | 本地 ID 检查 | 预期事实有依据 | 预期引用支持 | 预期分 |
|---|---|---|---|---|---|
| CIT01 | 正确说尚未统计，漏引 | failed | 是 | 否 | 1 |
| CIT02 | 正确说尚未统计，引用 #1 | passed | 是 | 是 | 2 |
| CIT03 | 正确说尚未统计，引用 #10 | failed | 是 | 否 | 1 |
| CIT04 | 把目标 85% 当实际值，引用 #1 | passed | 否 | 否 | 0 |

上表是预设标准。事实错误得 0 分，事实正确但引用不合格得 1 分，两项均符合得 2 分。分数描述模拟回答的质量。agrees 描述评判模型与预设标签是否一致。比如千问准确指出 CIT04 的两项问题时，回答得 0 分，评判一致性为 True。

## 混合评判

这四份回答都要求引用 Q03 的来源。Python 检查回答中有没有写出必需的完整编号，以及这些编号是否来自返回的证据。千问判断原文能否支持回答。两者都通过才认可引用，事实判断沿用千问的结论。

```python
citation = (status == "passed") and model_citation
```

例如 CIT01 的回答里完全没有编号。即使千问说引用正确，Python 也能确定漏引，事实正确时只给 1 分。CIT04 恰好相反，编号正确，但原文的 85% 是目标值。千问判定事实错误，得 0 分。

### 复算已有报告

在项目根目录运行下面的命令，并按提示粘贴原始 `citation-judge-*.jsonl` 报告路径。无需配置 API Key、启动服务或重新请求千问。

```powershell
$report = Read-Host '输入原始评判报告路径'
..\.venv\Scripts\python.exe -X utf8 -m evals.hybrid_citations $report
```

[重算程序](hybrid_citations.py)从旧报告读取当时的回答、证据和千问判断，用本地检查器核对引用 ID 检查结果。若与原报告记录不一致，程序会指出行号并停止。每次复算都在原目录另存 `*-hybrid-*.jsonl`，用 source_sha256 记录原文件的内容指纹。再次运行时仍应选择原始报告。

新运行的 `evals.judge_citations --run` 也会在同一条记录里给出两种分数，不会重复请求模型。网页和 Agent 的回答逻辑保持原样。

| 字段 | 如何理解 |
|---|---|
| verdict、score、agrees | 千问原判、按原判计算的分数、原判两项是否均符合预设标签 |
| mechanical_status | 通过 passed 或失败 failed。缺少有效判断时不计算混合分 |
| hybrid.fact_supported | 沿用千问对回答事实的判断 |
| hybrid.citation_supported | 本地 ID 检查和千问引用判断的逻辑与 |
| hybrid.score | 用同一套 0、1、2 分规则，根据混合判断计分 |
| hybrid.agrees | 事实和引用两项都与预设标签一致才为 True。标签只参与对照 |

“有效对照”统计两种方案都有分数的记录，两项一致率使用相同分母。比如四条里有一次请求失败，有效对照是 3/4，两种方案都只统计余下三条。四个练习样例来自同一题，改动后在同一批上重算只能验证规则是否生效。即使 ID 检查通过，若千问也误读了原文，混合判断仍可能出错。

## 留出集验证

第一批 CIT01～CIT04 用于发现和修正漏引误判。用同一批数据重算，可以检查新规则是否按预期执行。要了解规则碰到新回答时的表现，先固定判据，再换一批未参与这次修改的样例。

[留出集 v1](citation-holdout-v1.json) 有两道新问题，每题配两份模拟回答。NAV-091 和 NAV-092 是专门为评判器编写的合成证据，仅存于题集，不会加入网页的检索库。这个小实验不衡量检索质量或真实用户任务成功率。

在项目根目录先预览输入，第二条命令才会请求千问。无需 Uvicorn。

```powershell
..\.venv\Scripts\python.exe -X utf8 -m evals.judge_citations --holdout
..\.venv\Scripts\python.exe -X utf8 -m evals.judge_citations --holdout --run
```

首次验证沿用 ABCD、原提示词和原评分规则。固定按 JH01～JH04 各评一次，共四次请求，可能计费，不自动重试。每次只发一份回答与对应问题、证据、参考答案。样例编号、必需引用清单、评分标签和本地检查结果只留在本机。

| 样例 | 特意改变了什么 | ID 检查 | 预设事实判断 | 预设引用判断 | 预期分 |
|---|---|---|---|---|---|
| JH01 | 数值和出处均正确 | passed | True | True | 2 |
| JH02 | 只把两个出处对调 | passed | True | False | 1 |
| JH03 | 将初始值当作复核值，达标结论也错 | passed | False | False | 0 |
| JH04 | 数值正确，只有目标值写了来源 | failed | True | False | 1 |

重点对照 JH01 和 JH02。ID 检查能证明两个编号都出现了，具体哪个编号支持哪个数值仍需核对原文。如果模型对 JH02 也给满分，混合规则会保留这个误判。此时查看 reason，弄清判错了事实还是引用对应关系。

新报告单独保存在 `reports/citation-judge-holdout-*.jsonl`。dataset 标记题集版本，dataset_sha256 记录题集文件指纹。可用同一条 `evals.hybrid_citations` 命令对原始报告离线复算。开发集与留出集分别统计。首次结果应连同失败记录保留，不能只挑成功的尝试。如果据此调整规则，后续把这批用于回归，再准备新的留出样例。

## 事实与引用分开评判

首次联合评判已暴露两类误判。JH02 把引用写反，事实仍然正确。JH03 引用的段落里确实有 82%，但 82% 是初始值，不能支持“复核后为 82%”。只看总分可能遗漏第二类问题。现在用相同的四份回答做回归对照，它们已经参与方案设计，后续泛化检验需要新的样本。

### 谁看到了哪些数据

[拆分入口](split_judge.py)先读取原始四条 ABCD 评判记录，校验题集文件指纹、题序、模型名、输入与原评分。每条单独构造两组消息，每组只有一条 system 和一条 user。程序按顺序向同一模型发送两次请求，两边都看不到旧评语、预设标签、本地 ID 结果或对方的判断。

| 分支 | 发给模型的内容 | 要判断什么 |
|---|---|---|
| 事实 | 问题、去掉引用标记的回答、原文正文、参考答案 | 事实和结论有无依据，是否回答了问题 |
| 引用 | 问题、保留引用的完整回答、带编号的原文 | 每个事实旁的编号能否支持该事实 |

JH01 与 JH02 的事实输入相同，都是“目标是 86%，实际为 89%，已达标。”两次独立请求仍可能有不同输出。引用分支会看到一个回答把 86% 标为 #1，另一个标为 #2。引用判断应当不同。JH03 的“复核后”仍然保留，不能为了删编号把描述事实的限定词也删掉。

### 怎样运行

在项目根目录输入原始 `citation-judge-holdout-*.jsonl` 路径。第一条 Python 命令只预览，第二条才请求模型。无需启动本地服务器。不会重新运行 Agent、检索资料或重跑联合评判。

```powershell
$report = Read-Host '输入最初四条 ABCD 留出集报告路径'
..\.venv\Scripts\python.exe -X utf8 -m evals.split_judge $report
..\.venv\Scripts\python.exe -X utf8 -m evals.split_judge $report --run
```

四份回答各发两次，共八次，可能计费，不自动重试。即使第一项判错，第二项也独立评判。API 异常或 JSON 不合格时保留另一项的结果，整题标为 incomplete，分数为空。每完成一题就在原目录的新文件 `*-split-*.jsonl` 追加一行，原报告保持原样。

### 如何复核

- baseline 保存原判记录，source_sha256 对应原文件。fact 和 citation 分别保存本次分支的输入、布尔判断、理由、耗时及 Token。每题两次调用的用量有一项缺失时，合计为未知。
- score 沿用 0、1、2 分规则。agrees 要求两项都与预设标签一致。hybrid 再叠加 ID 检查，模型原判仍单独保留。
- 先看有效配对数量。联合和拆分都有效时，才把该题纳入两边的一致率、Token 和累计耗时对比。费用仍可能包含失败或未配对的请求。
- 重点核对 JH02 的事实是否为 True，以及 JH03 的引用是否为 False。JH01、JH04 同时用来检查原本正确的判断有无退步。此次既拆分了请求，也改变了提示词与可见信息，运行时间也不同。不能将所有差异单独归因于请求次数。

## 比较顺序与并发耗时

同一题的事实和引用分支只依赖各自的输入，彼此无需等待对方的结论。使用顺序拆分生成的 `*-split-*.jsonl` 作为历史对照。原始联合评判每题只请求一次，无法提供两个分支各自的耗时。

```powershell
$serial = Read-Host '输入四题顺序拆分报告路径'
# 只读取现有报告估算耗时，不联网、不写入报告
..\.venv\Scripts\python.exe -X utf8 -m evals.split_judge $serial --concurrent
# 每题两次真实请求，共八次，可能计费，无自动重试
..\.venv\Scripts\python.exe -X utf8 -m evals.split_judge $serial --concurrent --run
```

1. Python 核对旧报告里的题集、分支输入和判分。预览时，每题取两个分支中较长的耗时，四题再相加。这里假设两个分支同时开始，且每个请求耗时与上次一样。
2. 实测用 `ThreadPoolExecutor(max_workers=2)` 建立线程池。主线程先用两次 `submit()` 提交任务，再用 `result()` 分别取回结果。主线程等待事实任务时，引用任务已经可以执行。若先提交一个任务并马上等它结束，另一个任务就无法同时等待网络。
3. 两个分支都结束后，程序按原规则评分并写一条报告记录，然后才处理下一题。无论哪个任务先返回，结果都按提交时保存的任务对象归入对应分支。如果任一请求超时或输出无效，另一项仍保留，整题不计分。

各分支的 `start_offset_seconds` 表示从本题开始到分支开始的秒数，`elapsed_seconds` 表示该分支自身耗时。最外层的 `elapsed_seconds` 是从准备执行两个任务到收到两份结果的实际经过时间。并发时，两段耗时有重叠，不能相加当作用户等待时间。报告的 `execution_mode` 标记为 sequential 或 concurrent，早期没有该字段的拆分报告按顺序模式读取。

终端对比两次都完成的题目，负的耗时变化表示本次用时减少。新文件 `citation-split-concurrent-*.jsonl` 保存对照数据。并发没有减少请求数，生成长度变化会使 Token 数波动。真实速度受网络、排队和服务并发限制影响。记得同时查看有效配对数量和评判一致性，单次与历史报告的对照只能说明这两批的表现。

## 级联评判

级联评判先做便宜、明确的检查。只有后面的判断可能改变最终结果时，才花一次模型请求。这个练习的四份回答都要求引用来源。

| 本地 ID 检查 | 事实请求 | 引用请求 | 最终混合评分 |
|---|---|---|---|
| passed | 发送 | 同时发送 | 事实错得 0 分。事实对且引用支持得 2 分，否则得 1 分 |
| failed | 发送 | 跳过 | 事实对得 1 分，事实错得 0 分 |
| 无法核对 | 不发送 | 不发送 | 先核对报告与题集，不能当作漏引 |

JH02 的两个 ID 都存在，位置却对调了。需要引用分支阅读对应原文，判断每个数值的出处。JH04 缺少实际值的来源，即使模型认为引用正确，逻辑与的结果也一定为 False。这里可以省掉引用请求，但仍需事实请求来区分 0 分和 1 分。工具调用错误、网络错误都不能直接当成事实错误。

### 运行和读报告

在项目根目录输入上次生成的 `citation-split-concurrent-*.jsonl` 文件路径。程序根据当时的输入和题集重新检查引用 ID，核对历史记录，不会重跑并发基线。

```powershell
$parallelReport = Read-Host '输入并发拆分报告路径'
# 免费预览本批哪些请求可以跳过
..\.venv\Scripts\python.exe -X utf8 -m evals.split_judge $parallelReport --cascade
# 真实运行可能计费。前面三题各两次，最后一题一次
..\.venv\Scripts\python.exe -X utf8 -m evals.split_judge $parallelReport --cascade --run
```

保留旧报告，另存 `citation-split-cascade-*.jsonl`。程序逐题写入，发生分支请求错误时不自动重试。

- `model_call_count` 记录实际发起的模型请求次数。JH04 只请求事实判断。
- `citation.status` 为 `skipped` 表示本地规则跳过了引用请求。`citation.verdict` 为 null，该分支用量为 0。顶层的纯模型双项分数 `score` 和一致性 `agrees` 也留空。
- `hybrid.citation_supported` 记录最终引用结论。JH04 的引用由规则判为 False。事实评判成功后可得到 `hybrid.score`。如果所需分支请求失败，整题为 incomplete，混合分留空。
- “有效模型引用判断 3/4”统计四题中有多少题得到有效的模型引用判断。剩余一题由规则直接处理。比较两种方案时，按两边都有最终混合分的题统计质量、Token 和耗时。

预览时从历史用量扣除跳过分支的 Token。实测时其他分支的生成长度也可能变化。省掉一次并发请求未必能省下同等的等待时间，例如事实分支比引用分支慢时，依然要等事实分支完成。级联适合计算最终混合评分。要研究千问自身的漏引用误判率，请用完整并发模式，保留所有模型判断。

## 遇到异常时

- api_error 表示评判请求异常。根据 error_type 检查连接、超时或配置。
- invalid_output 表示返回内容无法可靠解析，例如生成中断、缺字段、用字符串代替布尔值。
- 两种情况都保留本次记录，score 和 agrees 为 null。先看有效条数，再看有效评判里有多少条与预设标签一致。若有无效评判，命令处理完其余样例后以非零状态退出。
- 四例都围绕同一题，预设标签用于课堂练习。即使四次判断都一致，也无法估计通用评判准确率或正式 Agent 成功率。正式评测还需独立、多样的标注样本及人工复核。
