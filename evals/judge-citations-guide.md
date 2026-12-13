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

## 遇到异常时

- api_error 表示评判请求异常。根据 error_type 检查连接、超时或配置。
- invalid_output 表示返回内容无法可靠解析，例如生成中断、缺字段、用字符串代替布尔值。
- 两种情况都保留本次记录，score 和 agrees 为 null。先看有效条数，再看有效评判里有多少条与预设标签一致。若有无效评判，命令处理完其余样例后以非零状态退出。
- 四例都围绕同一题，预设标签用于课堂练习。即使四次判断都一致，也无法估计通用评判准确率或正式 Agent 成功率。正式评测还需独立、多样的标注样本及人工复核。
