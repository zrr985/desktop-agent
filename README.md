# Desktop Agent · 桌面资料助手

用中文查询文档、预览目录和阅读实验报告，回答可以展开原文核对。

在本机网页里查看样例目录的整理情况、查询文档信息或向实验报告提问。Python 工具读取样例资料，千问根据工具结果组织回答，FastAPI 提供网页和 HTTP 接口。

当前版本 **v0.2.0**：完善首次配置、离线预览和问答反馈，详见 [版本说明](docs/releases/v0.2.0.md)。

评测学习代码与检索修复另保存为 [开发评测基线](docs/eval-baseline.md)，使用标签 `eval-baseline-2026-12-11` 定位；这不改变产品版本号，也不代表正式全量评测完成。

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

基础运行与完整测试已在 Windows、Python 3.13.9 上验证。当前 148 项离线测试通过，含 35 项评判器与混合评分测试。此前用真实 Edge 浏览器通过 8 组界面检查（在线问答使用模拟响应）。首版验收题集包含 30 条任务，另有 3 条新表达开发题。部分真实问答已实测，30 条首版题集的全量真实模型评测仍待后续完成。界面检查和离线测试不代表真实模型任务成功率。

评测学习新增[固定报告流程CLI](evals/report-workflow-guide.md)：程序先检索报告，再请求模型生成一次。与原Agent的[统一配对采集](evals/report-comparison-guide.md)已实现，支持只预览运行安排、绑定新条件清单和保存两边实际输入；后续按[两轮重复计划](evals/report-comparison-repeat-plan.md)观察波动，真实结果需单独复核，不能用离线测试代替。

[引用回归检查](evals/citation-regression-guide.md)可离线识别缺少的片段 ID。想了解为什么 ID 正确的回答也可能答错，可以运行 `python -m evals.judge_citations CIT04` 免费预览[大模型评判练习](evals/judge-citations-guide.md)。加 `--run` 才请求千问，可能计费。

已有原始评判报告时，运行 `python -m evals.hybrid_citations 原报告.jsonl` 即可离线对比模型原分和混合分。新评判会同时记录这两项，不增加模型请求。

用 `python -m evals.judge_citations --holdout` 预览[四份新回答](evals/judge-citations-guide.md#留出集验证)，观察“两个来源都写了，位置却写反了”为什么能通过 ID 检查。

有原始四题 ABCD 留出集报告后，可以[把事实和引用分开评判](evals/judge-citations-guide.md#事实与引用分开评判)。预览不联网，加 `--run` 后每份回答发两次独立请求，可能计费。

已有顺序拆分报告时，可以[比较顺序与并发耗时](evals/judge-citations-guide.md#比较顺序与并发耗时)。`--concurrent` 允许同一题的两个请求重叠，四题仍按顺序执行。

已有并发报告时，可用[级联评判](evals/judge-citations-guide.md#级联评判)预览哪些引用请求可以跳过。本地规则确认缺少必需引用时，只请求事实判断。

## 运行中遇到问题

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

首次按下方“运行环境”安装依赖，并按“模型配置”在项目根目录填写 `.env`。程序也支持进程环境变量，且其优先级高于 `.env`。只在某个 PowerShell 窗口设置的变量由该窗口启动的进程继承。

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
├── evals/                # 首版验收题集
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
.\.venv\Scripts\python.exe -m pip install "openai==3.46.0" "python-dotenv==1.2.4" "fastapi==0.162.2" "uvicorn==0.54.0"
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

数据流为 curl 发请求 → Uvicorn 接收 → FastAPI 匹配路由 → Python 函数返回字典 → FastAPI 生成 JSON 响应。

服务在启动它的终端用 `Ctrl+C` 停止。修改代码后，重新启动服务使修改生效。

## 离线测试

已有开发批次、重复观察、改述失败与修复回归，见[阶段评测报告](docs/agent-evaluation-stage-1.md)。报告分别列出各批成绩及局限，不将混合版本和重复任务合成“总体成功率”。

之后的小规模留出检查见[holdout-v1 的预先标准](evals/holdout-v1-protocol.md)：三个新输入，沿用固定样例资料，先保存题目与条件再由操作者运行；还没有据此形成成绩。

开发阶段的真实任务证据采集见 [最小评测运行器](evals/README.md)。保持本机服务运行后，可用 `..\.venv\Scripts\python.exe -m evals.run_agent P02` 运行一题，保存原始响应、工具结果和关联日志；这会请求真实模型，结果仍需人工复核，脚本不自动评分。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试覆盖文件预览、工具调用、HTTP 接口、检索规则和图路由。模型回复使用模拟对象验证。仅安装基础依赖时图路由测试会显示 `skipped`；安装上节的 LangGraph 后再运行即可覆盖这些测试。

### 可选：浏览器检查（开发者）

先按上文启动服务，下面使用已经安装的 Microsoft Edge，以临时目录的 Playwright 驱动验证页面，不增加应用运行依赖，也不调用真实模型：

```powershell
$browserCheckDir = Join-Path $env:TEMP 'desktop-agent-browser-check'
npm install --prefix $browserCheckDir playwright-core --ignore-scripts --no-audit --no-fund
$env:PLAYWRIGHT_MODULE = Join-Path $browserCheckDir 'node_modules/playwright-core'
$env:BASE_URL = 'http://127.0.0.1:8000/'
node tests/browser_smoke.cjs
```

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

后续单独学习与验证：正式 Agent 评测、会话与检查点接入、Linux 环境复现、流式输出。v0.2 的体验完善不代表这些主题已经完成，也不代表全部 W13/W14 验收已通过。
