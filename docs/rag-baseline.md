# 第六周 RAG 基线

## 可复现条件

- 语料是两份自编实验资料 [PPO Markdown](../data/rag_samples/ppo_navigation.md) 和 [SAC TXT](../data/rag_samples/sac_navigation.txt)。Markdown 按二级标题切成两段，TXT 整份作为一段。
- 题集是 [rag_cases.json](../data/rag_cases.json)，包含 8 道可答题和 2 道不可答题。每道可答题都标注了参考证据 ID。
- 关键词由人工按题目指定。片段的标题、章节和正文共同参与匹配，每个命中词加 1 分。按分数排序，只传第一名给模型。
- 生成用百炼的 `qwen-plus`，输入是问题、第一名的片段 ID 和该片段原文。评测参考答案在生成之后打印供人工核对。

在项目根目录执行：

```powershell
..\.venv\Scripts\python.exe -m app.rag.read_samples --eval-retrieval
..\.venv\Scripts\python.exe -m app.rag.read_samples --eval-rag
```

## 10 题实测基线

结果来自两轮真实千问请求的终端输出。第一列是调整 `Q09` 回答规则前的整套评测，第二列为改后复跑。

| 指标 | 修改前 | 修改后 |
| --- | ---: | ---: |
| 可答题 Top-1 证据命中 | 8/8 | 8/8 |
| 可答题引用正确 | 8/8 | 8/8 |
| 不可答题正确说明资料不足 | 2/2 | 2/2 |
| 最终回答完整 | 9/10 | 10/10 |

**Q09 的失败发生在生成阶段。** 题目问 NAV-051 是否达到 85% 的目标。检索选中的 `sac_navigation.txt#1` 同时写有目标值和「实际成功率：尚未统计」。第一轮只复述了「尚未统计」，遗漏了「目前无法判断是否达标」的结论。提示词补充条件判断规则后，复跑给出了结论和原因，引用仍指向同一片段。`Q03` 同时确认直接询问实际成功率时，「尚未统计」依然是完整答案。

这组数字对应两份文档、固定题集和人工关键词。Top-1 的分母是有参考证据的八道题。两道不可答题可以命中实验编号，验收依据是模型能否发现候选正文缺少所问事实。回答完整度由人工按语义、结论和引用核对。

## PDF 单题验收

[两页中文样例](../data/rag_samples/nav_052_report.pdf) 为自编练习语料。第 1 页是实验设置和 80% 的目标值，第 2 页是实验结果和 84% 的实际值。使用 `--include-pdf` 时把两页分别加入片段列表，保留页码和片段 ID。

```powershell
..\.venv\Scripts\python.exe -m app.rag.read_pdf
..\.venv\Scripts\python.exe -m app.rag.read_samples --include-pdf --answer
```

问「NAV-052 的实际成功率是多少？」时，第 2 页同时命中 `NAV-052` 和「实际成功率」，得 2 分排第一。真实模型答 **84%**，引用 `nav_052_report.pdf#p2`。此项是独立的 PDF 问答验收。

还用 [Navi-Agent 论文 arXiv v1](https://arxiv.org/pdf/2609.20388v1) 做了 8 页的本地文本解析测试。第 1 页可提取摘要，但有行末断词。第 6 页的表头和数据能读出，输出为文本行。论文用于观察复杂 PDF 的解析表现。

## 下一轮比较

第七周先固定上面的原文、题集和证据 ID。保留人工关键词得分作为对照，再测试 BM25 和向量检索，分别记录 Top-k 中的证据位置。比较时一次改变一个因素。
