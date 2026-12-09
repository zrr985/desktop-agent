# Desktop Agent · 桌面资料助手

用中文查询文档、预览目录和阅读实验报告，回答可以展开原文核对。

在本机网页里查看样例目录的整理情况、查询文档信息或向实验报告提问。Python 工具读取样例资料，千问根据工具结果组织回答，FastAPI 提供网页和 HTTP 接口。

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

基础运行与完整测试已在 Windows、Python 3.13.9 上验证。28 项离线测试通过，验收题集包含 30 条任务，代表真实问答已实测。30 条题集的全量真实模型评测仍待后续完成。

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

## 双击打开提问页面（Windows）

首次按下方“运行环境”安装依赖。模型问答读取 Windows 用户环境变量 `DASHSCOPE_API_KEY` 和 `DASHSCOPE_BASE_URL`，请确保从资源管理器启动的程序也能读取它们。只在某个 PowerShell 窗口设置的变量由该窗口启动的进程继承。

1. 双击项目根目录的 **启动桌面资料助手.cmd**。启动器优先使用项目内的 `.venv`，其次使用父目录的 `.venv`。
2. 本机服务准备好后，默认浏览器会打开 [提问页面](http://127.0.0.1:8014/)。点“填入实验报告示例”，再点“发送问题”。样例问的是 NAV-048 最初登记的实际成功率，预期为 **78%**，可以展开 `ppo_navigation.md#2` 核对原文。
3. 关闭网页后，可在启动器窗口点“打开提问页面”，也可以再次双击启动文件。点击“退出助手”或关闭启动器窗口，会停止它启动的服务。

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
.\.venv\Scripts\python.exe -m pip install "openai==3.46.0" "fastapi==0.162.2" "uvicorn==0.54.0"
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

## 千问预览问答

在当前 PowerShell 中配置百炼环境变量：

```powershell
$env:DASHSCOPE_API_KEY = "<你的 API Key>"
$env:DASHSCOPE_BASE_URL = "<对应业务空间的 OpenAI 兼容 Base URL>"
```

`.env.example` 用于说明变量名，程序从终端环境读取实际配置。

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

在第二个终端验证：

```powershell
curl.exe -i http://127.0.0.1:8000/health
curl.exe -i http://127.0.0.1:8000/preview
```

| 方法和路径 | 预期响应 |
| --- | --- |
| `GET /` | 打开桌面资料助手提问页面 |
| `POST /ask` | 提交 `{"question":"…"}`，返回回答和本轮工具结果 |
| `GET /health` | `200 OK`，响应体为 `{"status":"ok"}` |
| `GET /preview` | `200 OK`，返回样例目录的预览统计 |

数据流为 curl 发请求 → Uvicorn 接收 → FastAPI 匹配路由 → Python 函数返回字典 → FastAPI 生成 JSON 响应。

服务在启动它的终端用 `Ctrl+C` 停止。修改代码后，重新启动服务使修改生效。

## 离线测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试覆盖文件预览、工具调用、HTTP 接口、检索规则和图路由。模型回复使用模拟对象验证。仅安装基础依赖时图路由测试会显示 `skipped`；安装上节的 LangGraph 后再运行即可覆盖这些测试。

## 常见问题

| 现象 | 排查方向 |
| --- | --- |
| `No module named app` | 检查当前目录是否为 `desktop-agent` |
| 缺少百炼环境变量 | 在运行 `--ask` 的同一个终端配置两个变量 |
| `404 Not Found` | 检查请求路径 |
| `405 Method Not Allowed` | 检查 HTTP 方法，提问使用 `POST /ask` |
| 端口 `8000` 被占用 | 找到正在运行的旧服务，在其终端按 `Ctrl+C` |
