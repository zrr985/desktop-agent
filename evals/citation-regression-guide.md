# 漏引用：从评测发现到回归检查

## 问题与定位

两轮报告对照中，第1轮Q03的Agent回答事实正确，但最终答案没有引用sac_navigation.txt#1。工具选择正确、检索结果正确，原文和ID已进入第二次模型输入，所以缺陷位于生成回答时没有遵循引用要求。原报告及单独助手复核继续保留，不因修改代码而回填成绩。

正常流程应当是：原问题 → 模型选择search_reports → 本地检索 → 将原文及chunk_id回传模型 → 最终答案给出事实及支持它的ID。本次缺陷在最后一步。

## 本步做了什么

1. evals/citation-regression-v1.json保存五个合成样例：漏引用、正确引用、错写成#10、引用正确但事实错误、两个引用对应反了。它们用于离线验证检查器的范围，不是新的模型评测成绩，也不复制完整真实日志。
2. evals.check_report_citations读取已经保存的配对报告，对四道已知开发题检查必需ID是否出现在最终回答中、预期证据是否返回、回答提到的ID是否在返回结果里。参考ID来自原协议，不信任运行报告内可修改的expected字段。
3. app.agent.prompts定义共享REPORT_CITATION_RULES，明确所有来自报告的事实或状态都应引用支持它的完整chunk_id，“尚未统计”也属于有证据的状态。原Agent与固定流程使用同一条新规则；没有写死NAV编号、答案或具体片段ID，也没有修改检索。

这里的提示词是给模型的生成指令，检查器是本地Python的确定性规则。当前检查器只在评测端读报告，不介入/改写网页答案、不自动补引用、不自动请求模型重答。因此不增加应用的模型调用次数；提示词增加可能改变后续输入Token。

## 运行已有报告的本地检查

在desktop-agent目录运行，无需服务器、API Key或模型请求：

```powershell
..\.venv\Scripts\python.exe -X utf8 -m evals.check_report_citations .\reports\report-comparison-dev-20261212T094616Z-f190a0df.jsonl
```

它会另存*-citations-*.jsonl，原报告不变。对该历史批次，预期出现一次failed（第1轮Q03 Agent）、四次not_required（两种方案各两次Q05），其余十一次passed；所有整题状态仍为pending。这个检查不替代已经做过的语义复核，也不改变其单独保存的结论。

## 检查的数据流和字段

```text
读取原始JSONL
 → 取得最终response.answer与返回的tool_results
 → 根据case_id读取预定必需引用
 → 从回答提取完整片段ID，避免#10误当成#1
 → 比较缺少的ID与未返回的引用
 → 保存新的检查报告，等待人工复核
```

| 字段 | 代表什么 |
|---|---|
| required_ids | 原协议要求该题必须引用的片段，不从实际答案反推 |
| mentioned_ids | 最终自然语言答案里实际出现的ID |
| returned_ids | 函数返回证据中的ID；本检查不证明每个原文都被模型使用 |
| missing_ids | required_ids中未在最终回答找到的ID |
| unavailable_ids | 回答提到但返回证据里没有的ID |
| automatic_status | 引用出现与返回可用性的机械结果 |
| review_status / task_status | 保留pending，事实和引用支持关系仍待复核 |
| source_report / source_sha256 | 被检查原报告的路径及内容指纹，便于追溯 |

automatic_status的含义：passed表示本检查的必需ID已出现且返回可用性检查通过；failed表示缺少必需引用、缺预期证据或引用了未返回ID；not_required表示原协议不强制该题列出ID（Q05）；needs_evidence表示任务没有有效回答或缺少检查所需数据；unsupported表示不支持该题。它不是通用的所有RAG任务评分器。

## 为什么出现ID不代表引用正确

回答“实际成功率85%（sac_navigation.txt#1）”虽然有ID，但原文写的是目标85%、实际尚未统计，事实错误。回答“目标88%（#2），实际90%（#1）”即使两个完整ID都写出，也把支持关系颠倒了。当前机械检查可能passed，人工仍应判失败。

所以要区分：程序完成、事实准确、引用出现、引用支持、整题通过。不能因为checker返回passed就把整题pending改成passed。工具结果中有ID也不等于最终答案已经引用了它。

## 验证与后续

离线测试验证检查器能重现漏引用、拒绝ID前缀混淆、不从可篡改expected取标准、不覆盖原文件，并验证两种方案实际组装的system消息都包含新规则。这些测试没有请求千问，不能证明千问后续一定遵循引用要求。

2026-12-13 使用新提示词完成一次真实回归。Q03 的两种方案都写出了尚未统计并引用 sac_navigation.txt#1。八次任务中，六次必需 ID 检查通过，两次 Q05 按原协议不强制引用。各版报告分开保留，本轮结果不足以证明漏引用已稳定消除。

复现时请为当前提交和题集生成新条件清单，执行`python -m evals.compare_reports --manifest 清单路径 --repeats 1`，无需 Uvicorn。四题、两种方案各一次，共 8 次任务，通常约 12 次真实模型请求，可能计费，不自动重试。保存后运行本地引用检查，人工核对事实与引用对应关系。也可用[评判器练习](judge-citations-guide.md)单独检查四份构造的回答。
