# Desktop Agent · 桌面资料助手

在本机网页上用中文查询文档大小、预览目录分类、核对实验报告。应用只读取项目自带的样例，预览不会移动或删除文件。在线提问时，千问可以选择三个本地工具，回答下方可展开检索到的原文。

**Windows · Python 3.11+ · FastAPI · 千问 · 可选 LangGraph**

[首次安装](#运行环境) · [配置模型](#模型配置) · [网页评测中心](#网页评测中心) · [离线测试](#离线测试) · [评测结果与复现](docs/evaluation-summary.md) · [v0.2.0 版本说明](docs/releases/v0.2.0.md)

## 先试离线预览

在带有 Tkinter 的 Windows Python 环境中打开 PowerShell。已下载项目时，直接进入项目根目录，从创建虚拟环境开始。

```powershell
git clone https://github.com/zrr985/desktop-agent.git
Set-Location .\desktop-agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\启动桌面资料助手.cmd
```

浏览器打开后点击 **查看样例目录预览（无需模型）**。默认样例应显示可整理 4 项、冲突 1 项、跳过 3 项。以后双击根目录的 **启动桌面资料助手.cmd** 即可再次打开。退出时关闭启动器窗口。

在线提问需要自己的百炼 API Key 和对应地域的完整 Base URL。按[模型配置](#模型配置)填写本地 `.env` 后点击“重新检查”。发送问题时模型服务可能计费。

![v0.2 首页及实际离线预览，未请求模型](docs/assets/home-v0.2.png)

<p align="center">
  <img src="docs/assets/report-question.png" width="460" alt="真实网页问答截图，NAV-048 最初登记的成功率为 78%，下方可展开候选原文">
</p>

截图来自一次实际千问请求。当前首版使用项目内固定样例，支持 Windows 双击启动。在线问答需要配置自己的百炼 API Key，模型服务按账号规则计费。

## 先试这三个问题

| 输入 | 可以观察到什么 |
| --- | --- |
| NAV-048 最初登记的实际成功率是多少？ | 回答 78%，展开 `ppo_navigation.md#2` 查看更正记录 |
| 请查 DOC-001 的大小。 | 文档工具从样例文件读取字节数，默认样例为 19 字节 |
| NAV-048 使用的激光雷达是什么型号？ | 现有资料没有型号，回答说明资料未提供 |

## 网页评测中心

[从第一次问答到网页评测的完整实战记录](docs/publishing/csdn-article.md) · [查看三方案对比图](docs/assets/evaluation-comparison.png)

![网页评测中心的选题和运行方案](docs/assets/evaluation-center.png)

双击启动器后，从顶部 **评测中心** 选择题集和题目。更新代码后如果还在旧页面，先点启动器的“退出助手”，重新双击启动，再按 Ctrl + F5 刷新。使用默认启动器时可以直达[评测中心](http://127.0.0.1:8014/#evaluate)或[评测报告](http://127.0.0.1:8014/#reports)。

第一次可以选择 **检索回归 → 开始评测**。这四题会实际调用本地检索，零模型请求。点开 D05，对照 `nav_071_report.md#1` 中的目标成功率 88% 和 `#2` 中的实际成功率 90%。找齐两个片段才算这一题检索通过。离线结果无法说明模型是否能引用正确、答对问题。

| 题集 | 想验证的能力 | 请求模型 |
| --- | --- | --- |
| 检索回归 | 找齐每题必需的报告片段 | 否 |
| 报告问答 | 比较直接回答、固定检索、动态 Agent，也可以单跑一种 | 是 |
| 工具选择 | 预览、查文档、追问、拒答和多片段比较 | 是 |
| 换种问法 | 同义问法下选择的工具和证据 | 是 |
| 留出题回放 | 回看已用过的留出题，不能当作全新盲测 | 是 |
| 引用裁判 | 对 H21–H24 预写答案分别判事实和引用，缺必要编号时跳过引用模型 | 是 |

在线评测在确认后才发送题目和相关样例资料，可能产生费用。四题三方案共 12 次任务，最多 24 次模型请求。网页只运行固定题集，在本地服务进程内调用应用函数，不测 HTTP 链路。每个服务进程只运行一批，逐题保存，不自动重试。点击“停止后续题目”会等当前任务完成。关闭网页后任务继续，退出助手可能中断任务，重启后还能查看已经保存的条目。请使用默认的单进程本机服务。

### 查看结果和复核

- 在 **评测报告** 中切换历史记录，按状态筛选，点击题目查看原问题、回答、工具、原文和判定原因。问答的自动检查覆盖工具轨迹、部分结构化字段和引用编号。可复核的题目由你判断回答事实与必要引用，保存后更新汇总。人工通过无法抵消自动检查失败，缺少工具轨迹可能继续待复核。P02 只评价预览问答，未验证文件前后状态。
- 问答任务成功率为通过数 ÷ 已判数。已判包括未通过和运行异常，排除待复核和未运行的任务。多方案总览合并各组，图表可切换到各自成功率。工具、事实、引用与标签一致率各用有对应判断的记录作分母。候选答案满分率与裁判和人工标签的一致率衡量不同问题。
- Token 与模型请求只合计已知值。P50 为耗时中位数，P95 为第 95 百分位数，两者对已有耗时做线性插值。几道题的耗时只能作为本轮参考。
- 网页报告保存在 `reports/web-*.json`，人工复核单独保存在 `reviews-*.json`。也能读取本机支持格式的 `agent-dev`、`report-comparison-dev`、`judge-v2` 和 `citation-split-cascade` 原始 JSONL 报告。网页不会覆盖原始报告。报告、日志和本机密钥不提交到 Git。需要固定条件清单、重复轮次或 HTTP 测试时，继续使用下方的命令行评测。

## Agent 与评测

```text
网页 POST /ask → FastAPI 校验问题 → 千问根据问题和工具说明决定下一步
  ├─ 信息不足 → 追问，例如要求提供文档 ID
  └─ 需要工具 → Python 校验参数并执行
       ├─ preview_demo             样例目录统计
       ├─ get_demo_document_info   文档元数据
       └─ search_reports           检索实验报告
     → 回传工具结果 → 千问继续决策或生成回答 → 网页显示回答和候选原文
```

**想了解什么时候值得用 Agent？** 在四道报告开发题上，固定检索和动态 Agent 都完成了四题，分别使用 1482 和 6505 Token。该结果只适用于本批单轮实验。参见[三方案对照、评分器实验与局限](docs/evaluation-summary.md)。

| 想试什么 | 从哪里开始 |
| --- | --- |
| 不调用模型，查看测试题和运行顺序 | [三方案预览](evals/report-comparison-guide.md#三方案对照) |
| 查找工具调用、检索、引用的失败原因 | [早期评测报告](docs/agent-evaluation-stage-1.md) · [开发评测基线](docs/eval-baseline.md) |
| 比较直接回答、固定检索和模型选工具 | [固定流程](evals/report-workflow-guide.md) · [配对运行](evals/report-comparison-guide.md) · [重复实验](evals/report-comparison-repeat-plan.md) |
| 检查引用是否存在、是否支持相应说法 | [引用回归](evals/citation-regression-guide.md) · [联合、拆分、并发与级联评判](evals/judge-citations-guide.md) |
| 先独立标注，再对照模型裁判 | [盲标与评测入口](evals/README.md) |

## 运行中遇到问题

多道题连续出现 `APITimeoutError` 时，先看 `client_requests.jsonl` 中同一个请求 ID 的模型与工具记录。若当前网络允许直连百炼，可以在原启动器点“退出助手”，改用 **直连启动桌面资料助手.cmd**（或 `python -m app.launcher --direct`），看到“模型直连”后单独复测一题。该入口仅在助手进程内把启动时已配置的模型主机加入 `NO_PROXY`，保留原来的超时、重试及 TLS 设置。不会改系统代理、密钥或旧报告。若网络必须走代理，退出后再用默认入口。模型超时且没有 Token 数据时，用量未知。

欢迎提交 [Issue](https://github.com/zrr985/desktop-agent/issues)，说明操作步骤、预期结果和实际结果。接口响应中的请求 ID 可帮助定位日志。排查时分享错误信息与相关片段即可，API Key 应保留在自己的配置中。

## 当前功能

- 按扩展名统计图片、文档、压缩包、音视频和其他文件。
- 识别计划目标的同名冲突。
- 跳过子目录、快捷方式、隐藏项和特殊路径。
- 通过命令行或 HTTP 接口查看预览。
- 调用千问解释样例目录的预览统计。
- 按文档编号查询文件名、扩展名和字节数。
- 按实验问题检索样例报告，在网页展开候选片段并核对原文。
- 首页检查配置状态，提供配置说明和手动重新检查。
- 支持项目根目录 `.env`，重启 VS Code 后无需反复在终端填写配置。
- 无需模型即可在网页预览样例目录；常用问题按钮只填入问题，点击发送才请求模型。
- 回答支持粗体、行内代码和换行；展示文档元数据、目录统计及去重后的候选原文。
- 成功或失败后显示总耗时与 `/ask` 请求 ID；失败保留问题，便于核对日志和手动重试。

## 双击打开提问页面（Windows）

完成首次安装后即可离线预览。在线问答可按“模型配置”在项目根目录填写 `.env`。程序也支持进程环境变量，且其优先级高于 `.env`。只在某个 PowerShell 窗口设置的变量由该窗口启动的进程继承。

1. 双击项目根目录的 **启动桌面资料助手.cmd**。启动器优先使用项目内的 `.venv`，其次使用父目录的 `.venv`。
2. 本机服务准备好后，默认浏览器会打开 [提问页面](http://127.0.0.1:8014/)。点“填入实验报告示例”，再点“发送问题”。样例问的是 NAV-048 最初登记的实际成功率，预期为 **78%**，可以展开 `ppo_navigation.md#2` 核对原文。
3. 关闭网页后，可在启动器窗口点“打开提问页面”，也可以再次双击启动文件。点击“退出助手”或关闭启动器窗口，会停止它启动的服务。

没有 Key 时也可以点击“查看样例目录预览（无需模型）”。首页的配置检查通过仅说明配置项存在且地址格式符合要求，不代表 Key 有效或上游网络正常。

## 项目结构

```text
desktop-agent/
├── app/
│   ├── api/
│   │   └── main.py        # FastAPI 路由
│   ├── agent/
│   │   ├── loop.py        # 原生模型与工具循环
│   │   ├── graph.py       # LangGraph 模型节点、工具节点与路由
│   │   ├── state.py       # 状态字段
│   │   └── prompts.py     # 提示词
│   ├── tools/
│   │   ├── preview.py     # 文件分类、冲突检查和预览统计
│   │   ├── documents.py   # 文档元数据
│   │   └── reports.py     # 实验报告检索工具
│   ├── core/             # 模型配置和请求日志
│   ├── mcp/              # 文档工具服务端与客户端练习
│   ├── rag/              # 文档切分、检索与评测
│   └── launcher.py       # Windows 本机服务启动器
├── frontend/             # 提问与证据展示页面
├── tests/                # 离线测试
├── evals/                # 题集、采集、方案比较与引用评判
├── docs/                 # 首版范围、评测与实验记录
├── data/
│   ├── demo/             # 合成文件样例
│   └── rag_samples/      # 实验报告样例
├── 启动桌面资料助手.cmd
├── .env.example
├── pyproject.toml
└── README.md
```

## 运行环境

- Windows + PowerShell。
- Python 至少为 3.11，当前使用 3.13.9。
- 使用带有 Tkinter 的 Python 安装，双击启动器用它显示控制窗口。

首次准备环境时，在包含本 README 和 `pyproject.toml` 的项目根目录打开 PowerShell，执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

依赖检查应显示 `No broken requirements found.`。

以下命令均从该目录运行。已有学习环境的用户也可以继续使用父目录的虚拟环境，将命令开头的 `.\.venv` 换成 `..\.venv`。

## 本地预览

无需配置模型密钥即可运行这条命令，先核对样例文件和 Python 环境：

```powershell
.\.venv\Scripts\python.exe -m app.agent.loop
```

默认样例的预期统计如下：

```json
{
  "planned": 4,
  "conflicts": 1,
  "skipped": 3,
  "categories": {
    "其他": 1,
    "压缩包": 1,
    "文档": 1,
    "音视频": 1,
    "图片": 1
  }
}
```

`planned` 是可列入整理计划的数量，`conflicts` 是冲突数量，`skipped` 是跳过数量。分类数量包含冲突项，因此五类共 5 项，其中可整理 4 项。

预览只扫描样例目录第一层。样例文件是用于验证扩展名分类的合成数据。

## 模型配置

推荐将 `.env.example` 复制为同目录下的 `.env`，用 UTF-8 编码保存。下面的命令不会覆盖已有文件：

```powershell
if (-not (Test-Path -LiteralPath .\.env)) {
    Copy-Item -LiteralPath .\.env.example -Destination .\.env
}
notepad .\.env
```

在文件里填写（将说明文字替换为自己的实际值）：

```dotenv
DASHSCOPE_API_KEY=你的完整APIKey
DASHSCOPE_BASE_URL=与你的账号地域对应的完整OpenAI兼容BaseURL
```

Base URL 应为完整 `https://...` 地址，不能填业务空间编号。不要将密钥放入 URL。`.env` 已由 Git 忽略；程序不会通过配置状态接口返回配置值。也支持带 BOM 的 UTF-8 文件。

每次检查或问答时重新读取 `.env`，保存后点首页“重新检查”即可。进程环境变量优先，包含显式设置为空的变量；若旧环境变量遮盖文件内容，应在启动服务的终端移除或修改该变量，再重启服务。程序只读取项目根目录文件，与启动时所在目录无关。[python-dotenv 配置读取说明](https://bbc2.github.io/python-dotenv/)

## 千问预览问答

也可以沿用当前 PowerShell 的百炼环境变量：

```powershell
$env:DASHSCOPE_API_KEY = "<你的 API Key>"
$env:DASHSCOPE_BASE_URL = "<对应业务空间的 OpenAI 兼容 Base URL>"
```

不要把真实 Key 写进 `.env.example`，也不要放入提问内容。在线问答将用户问题、工具说明和工具返回的数据发送给百炼，可能产生费用。

运行默认问题或指定自己的问题：

```powershell
.\.venv\Scripts\python.exe -m app.agent.loop --ask
.\.venv\Scripts\python.exe -m app.agent.loop --ask "样例目录里有哪些分类，有几个冲突？"
```

终端会分别显示工具结果和模型回答。百炼接收用户问题、工具说明，以及所调用工具返回的目录汇总、文档元数据或检索片段。

执行过程为发送工具描述 → 模型返回 `tool_calls` → Python 校验参数并执行 `preview_demo()` → 用匹配的 `tool_call_id` 回传结果 → 模型生成回答。

## LangGraph 预览问答

在 `desktop-agent` 目录，用同一个 Python 环境安装 LangGraph，再复用上面的百炼配置运行。

```powershell
.\.venv\Scripts\python.exe -m pip install "langgraph==1.2.24"
.\.venv\Scripts\python.exe -m app.agent.loop --graph --ask "样例目录有几个冲突？"
.\.venv\Scripts\python.exe -m app.agent.loop --graph --trace --ask "样例目录有几个冲突？"
```

`--graph` 选择图版。模型节点请求千问，工具节点执行已注册的本地工具，条件边根据待执行请求决定去工具节点还是结束。和原生循环一样，最多执行三批工具，达到上限后请求模型收尾。

`--trace` 显示节点执行顺序、更新的字段和合并后的状态摘要，便于检查消息条数、错误分支和结束条件。

## HTTP 服务

启动服务，并保持该终端运行：

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

服务启动后，在浏览器打开 [桌面资料助手](http://127.0.0.1:8000/)，填写问题并点击“发送问题”。“填入实验报告示例”会填入 NAV-048 的问题，回答下方可展开候选片段，核对原文。在线提问使用服务进程中的百炼配置。

双击启动器使用 `8014`，上述手动命令使用 `8000`，请访问自己实际启动的端口。升级后先退出旧启动器或在旧服务终端按 Ctrl+C，再启动新服务；浏览器按 Ctrl+F5 重新读取页面。仅修改 `.env` 时不用重启；修改进程环境变量或 Python 代码需要重启。

在第二个终端验证：

```powershell
curl.exe -i http://127.0.0.1:8000/health
curl.exe -i http://127.0.0.1:8000/model-status
curl.exe -i http://127.0.0.1:8000/preview
```

| 方法和路径 | 预期响应 |
| --- | --- |
| `GET /` | 打开桌面资料助手提问页面 |
| `POST /ask` | 提交 `{"question":"…"}`，返回回答和本轮工具结果 |
| `GET /health` | `200 OK`，响应体为 `{"status":"ok"}` |
| `GET /model-status` | `200 OK`，返回 `configured` 布尔值和 `message`；不请求模型、不返回密钥。缺配置时 `configured=false`，HTTP 查询仍然成功 |
| `GET /preview` | `200 OK`，返回样例目录的预览统计 |
| `GET /api/evals` | 查看题集、方案、进行中的任务和本机报告列表 |
| `POST /api/evals` | 提交选题和方案，在线任务需要明确确认，返回批次 ID |
| `GET /api/evals/{id}` | 查看进度、逐题详情和统计结果 |
| `POST /api/evals/{id}/stop` | 当前任务结束后停止后续任务 |
| `POST /api/evals/{id}/review` | 保存某条记录的人工判断 |

数据流为 curl 发请求 → Uvicorn 接收 → FastAPI 匹配路由 → Python 函数返回字典 → FastAPI 生成 JSON 响应。

服务在启动它的终端用 `Ctrl+C` 停止。修改代码后，重新启动服务使修改生效。

## 离线测试

在项目根目录运行以下命令，测试依赖包含基础运行环境、HTTP 测试客户端和 LangGraph。自动化测试使用模拟模型响应或本地数据，无需配置模型 Key。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -X utf8 -m evals.compare_reports --include-direct --dry-run
```

本次 Windows、Python 3.13.9 环境验证通过 169 项测试。最后一条只预览 4 道题的 12 次任务安排。首版验收题集有 30 条任务，未进行全量在线验收。运行指南中使用 `..\.venv` 的示例适用于父目录已有环境的情况，本页安装方式使用 `.\.venv`。

### 可选的练习模块

网页和默认预览使用内置样例。要单独体验 PDF 读取，在基础环境中执行以下命令。LangChain、MCP 和 SQLite 检查点练习的附加依赖见 [pyproject.toml](pyproject.toml)。

```powershell
.\.venv\Scripts\python.exe -m pip install "pypdf==7.2.0"
.\.venv\Scripts\python.exe -X utf8 -m app.rag.read_samples --include-pdf --bm25
```

### 可选：浏览器检查（开发者）

先按上文启动服务，下面使用已经安装的 Microsoft Edge，以临时目录的 Playwright 驱动验证页面，不增加应用运行依赖，也不调用真实模型：

```powershell
$browserCheckDir = Join-Path $env:TEMP 'desktop-agent-browser-check'
npm install --prefix $browserCheckDir playwright-core --ignore-scripts --no-audit --no-fund
$env:PLAYWRIGHT_MODULE = Join-Path $browserCheckDir 'node_modules/playwright-core'
$env:BASE_URL = 'http://127.0.0.1:8000/'
node tests/browser_smoke.cjs
```

可另在隔离测试环境运行 `node tests/evaluation_smoke.cjs`。该检查会生成一份本地离线评测报告，并取消在线确认弹窗。

此开发者检查需要 Node.js/npm 和 Microsoft Edge。正常双击使用助手不需要它们。

## 用请求 ID 定位问题

页面中的“本次总耗时”包含本地接口、工具和全部模型请求的等待，并非单次模型生成时间。`POST /ask` 的成功、失败都会在页面尽可能展示服务返回的请求 ID，网络连接失败时可能没有 ID。

在项目目录打开 PowerShell，把下面的值换成页面显示的纯 ID：

```powershell
$rid = '页面显示的请求ID'
Select-String -LiteralPath .\client_requests.jsonl -SimpleMatch $rid |
    ForEach-Object { $_.Line | ConvertFrom-Json } |
    Format-Table stage, status, finish_reason, tool_name, http_status, elapsed_seconds
```

典型过程为 `received → model(tool_calls) → tool → model(stop) → finished(200)`。缺字段时可能只有 `received → finished(422)`；上游超时的模型日志含 `APITimeoutError`，当前接口返回 502。配置检查与离线预览不走模型请求，也没有这条 `/ask` 请求日志链。

## 常见问题

| 现象 | 排查方向 |
| --- | --- |
| `No module named app` | 检查当前目录是否为 `desktop-agent` |
| 缺少百炼环境变量 | 在运行 `--ask` 的同一个终端配置两个变量 |
| `.env` 填好了仍显示缺配置 | 确认文件名不是 `.env.txt`，位于项目根目录；检查进程环境中是否有旧值覆盖文件 |
| 配置齐全但模型失败 | 齐全不等于鉴权/网络成功，查看页面请求 ID 对应的模型错误日志；不要反复自动重试 |
| 重启 VS Code 后无法访问页面 | 重新启动 Uvicorn，或双击启动器；保持服务进程运行 |
| `404 Not Found` | 检查请求路径 |
| `405 Method Not Allowed` | 检查 HTTP 方法，提问使用 `POST /ask` |
| 端口 `8000` 被占用 | 找到正在运行的旧服务，在其终端按 `Ctrl+C` |

## 当前边界与后续学习

当前是本机单用户、固定样例、只读的学习应用。每次网页提问独立处理，没有接入聊天历史或跨请求记忆。不支持个人文件上传、实际移动/删除、OCR、完整 Markdown/数学公式渲染或流式回答。展示的候选片段不等于每个片段都被最终答案采用，引用与事实仍需核对。

本阶段保留 v0.2.0 应用和配套评测代码。会话、检查点与 MCP 以练习模块提供。未验证 Linux 桌面启动、生产并发容量或真实用户环境下的任务成功率。请勿提交个人资料、密钥、请求日志或本地评测报告。
