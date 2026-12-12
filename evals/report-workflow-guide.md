# 固定报告流程：先观察一次数据流

本步实现程序直接检索、模型生成一次的CLI入口。它使用原Agent的同一个search_reports和模型请求日志函数，检索算法没有另写一套。当前不替换网页的POST /ask，也没有运行真实模型对照。

## 运行

在项目根目录desktop-agent打开PowerShell，配置使用现有.env或进程环境变量，不需要另外启动Uvicorn：

```powershell
..\.venv\Scripts\python.exe -X utf8 -m app.agent.report_workflow "NAV-048 复核后的实际成功率是多少？"
```

命令会直接请求真实模型，可能计费。预期观察：检索结果包含ppo_navigation.md#2；回答为81%，引用该片段。这里的预期是人工核对标准，并非预写入模型的答案。

## 正常数据流

1. CLI生成本次request_id，记录received；读取与现有Agent相同的配置。
2. ask_report校验问题非空，直接调用search_reports(完整原问题)。这是程序规定的步骤，不需要模型先选择工具。
3. search_reports读取登记样例，沿用编号筛选、必要的查询拆解、检索与证据选择，返回evidence列表。最多两个入选片段的规则沿用原实现，重复证据按原逻辑合并。
4. 记录retrieval日志，source为program，记录片段ID。没有模型提出的工具请求，所以没有tool_call_id。
5. build_report_messages组装两条消息：system为报告回答规则；user的content是JSON字符串，包含原question与evidence。原问题仍保留最初登记/复核后等限定。检索片段作为资料，不作为程序指令。
6. 通过SDK向相同模型发送一次生成请求，不发送tools或tool_choice。温度、输出长度沿用现有未显式指定的设置，关闭思考模式。不会进入Agent的工具循环。
7. 打印检索结果和回答，记录finished和总耗时，恢复原请求ID上下文。模型的用量在model日志中。

这里不经过FastAPI和本机HTTP服务。CLI内部仍会由SDK通过HTTPS请求百炼；“无需本地服务器”不表示离线生成。

## 查看本次日志

从屏幕复制请求ID的值，不包含“请求ID：”字样，然后执行：

```powershell
$rid = (Read-Host '粘贴本次请求 ID 的值').Trim()
Select-String -LiteralPath .\client_requests.jsonl -SimpleMatch $rid |
    ForEach-Object { $_.Line | ConvertFrom-Json } |
    Format-Table stage, source, status, tool_name, tool_choice, total_tokens, elapsed_seconds
```

正常顺序为received → retrieval → model → finished。model的tool_choice为null表示本入口没有发送该参数，不等于Agent发送字符串"none"。总耗时包括本地配置、检索、SDK请求和输出等；模型请求elapsed_seconds只计该请求过程，retrieval的耗时只计检索阶段。CLI日志不生成HTTP状态码。success仅表示流程完成，不代表答案已通过语义和引用评测。

## 异常在哪里停止

- 空白问题：入口拒绝，不请求模型。
- 缺配置：received → config(error) → finished(error)，尚未检索。
- 读取报告失败：received → retrieval(error) → finished(error)，不请求模型。
- 模型超时：retrieval(success)之后model(error)，最后finished(error)。不重复检索或自动重试；沿用当前SDK的max_retries=0配置。
- 模型返回空choices：model(error)，整体失败；返回空白回答或意外工具调用时，响应本身可能已收到并记为model(success)，但业务结果仍以finished(error)为准，不执行额外工具。

## 验证范围与下一步

离线测试使用真实检索和模拟SDK，检查原问题及证据是否传入、只有一次生成且不发送工具列表、空输入/读取失败/超时不继续执行、异常工具调用不被执行，以及CLI日志关联和上下文清理。它不能证明千问真实回答一定正确。

本命令暂不保存完整问题、证据和回答到逐题JSONL报告，也不关联比较清单；先用于看懂固定流程。正式对照将按[比较协议](report-comparison-protocol.md)实现统一配对采集，并保存两边实际输入。不要把旧HTTP报告与这次CLI耗时直接当成同一条件的性能比较。新增文件和代码会改变条件清单，应在正式比较前生成新的清单，旧报告继续保留原关联。
