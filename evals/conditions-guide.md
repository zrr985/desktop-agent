# 评测条件记录：冻结之前先知道当前是什么

本阶段不请求模型、不改变文件权限、不修改环境，也不保存密钥。生成器代码为 `evals/manifest.py`。

## 为什么需要

同一题前后成绩不同，可能是代码、资料、题集、模型配置或环境变化。没有记录，就很难说明提升来自哪项改动。Git提交号只能代表提交过的文件；工作区有改动时，还需记录当前文件状态。

清单先记录条件，真正可复现的版本还需要保存代码/资料、依赖及相应运行步骤。文件摘要不能还原文件，版本清单不是备份，也不自动锁定远程模型。

## 运行

在项目根目录执行，不需要服务运行：

```powershell
..\.venv\Scripts\python.exe -X utf8 -m evals.manifest --case-file .\evals\rephrase-dev-v1.json
```

会在 `reports/manifests/` 新建JSON，终端只显示摘要信息和文件路径，不调用千问、不消耗Token。

## 字段含义

| 字段 | 用途与边界 |
|---|---|
| manifest_id / created_at | 当前清单标识和UTC生成时间 |
| git.commit | 当前本地HEAD提交号，不包含未提交文件 |
| git.working_tree_dirty | true表示有已跟踪修改或未跟踪文件；null表示Git状态无法读取，不是假定干净 |
| files | 项目代码、评测脚本/题集/说明、测试、固定样例及部分根文件的路径到SHA256映射 |
| case_file / case_file_sha256 | 本次选择的题集路径与字节摘要 |
| python_version / os | 执行本命令的Python版本、操作系统 |
| packages | 指定核心依赖的已安装版本，缺包为null；不是完整依赖锁文件 |
| model_config | 本机CLI配置是否通过本地检查、请求模型名、timeout、max_retries；不含Key或Base URL |
| server_state_verified | 当前固定false，未检查运行中的服务进程 |
| skipped_links | 跳过的链接/越界项目；清单并非任意路径扫描器 |
| scope_note | 当前采集范围及限制 |

SHA256是按文件字节算出的摘要。可用来检查两次内容是否相同，不能用来还原内容；即使只是LF/CRLF变化，字节摘要也会变化，不等于业务语义一定变了。

`.env`、其变体和运行输出不进入文件清单；配置只选取非敏感字段，不对密钥做摘要，也不保存地址。清单在Git忽略的reports中本地保存。

## 看到 true 怎么理解

当前正在学习和修改评测程序，工作区很可能是dirty。它不表示代码不能运行，只表示当前HEAD不能独自代表你正在运行的全部磁盘文件。

本工具没有保存工作区文件副本，因此只靠本清单和旧HEAD，不能保证还原当前代码。下一步应审查并提交需要保存的源文件，保留依赖与资料版本，再生成用于下一批次的清单。

## 还没有解决什么

- 同一台电脑的运行器进程与服务端可能继承不同环境，服务端也可能尚未重启加载新代码。本清单描述本机命令所见状态，不证明服务器实际状态。
- 没有记录全部请求采样参数、完整工具消息或远程模型权重版本。requested_model是请求的名称，实际服务返回的模型名仍应看运行日志。
- `run_agent --manifest` 现在可以核对并关联清单；未传参数则仍可运行，但 condition_manifest 为null。不提供自动版本恢复。
- 生成清单本身不会更改过去的运行记录，不能把现在的配置倒填为过去实验的已知配置。

建议顺序：记录当前状态 → 审查/提交源码并保存依赖资料 → 重启目标服务 → 生成新清单 → 关联新批次 → 保持条件运行。不能把“生成了JSON文件”说成“已经完成全部环境冻结”。

## 关联到新运行报告

代码修改后先生成新的清单。下面使用默认首版题集，只运行本地健康检查验证关联，不请求模型：

```powershell
..\.venv\Scripts\python.exe -X utf8 -m evals.manifest
# 将下面的路径换成本次生成的清单：
$manifest = '.\reports\manifests\conditions-本次时间-标识.json'
..\.venv\Scripts\python.exe -X utf8 -m evals.run_agent H01 --manifest $manifest
```

需要服务已启动；双击启动器请追加 `--base-url http://127.0.0.1:8014`。验证健康检查不等于Agent能力评分。改用其他题集时，生成与运行都要指定同一份 `--case-file`。

批次开始前核对：当前文件集合及字节摘要、题集路径与摘要、Git提交及dirty状态、Python/OS、指定核心依赖版本，以及非敏感CLI配置。Git状态未知或清单存在未覆盖链接时拒绝核对；不匹配会退出，不发HTTP请求。不要为绕过检查直接改旧清单，应查明原因并为新的实验条件生成新清单。

每条报告的 `condition_manifest` 包含：

| 字段 | 含义 |
|---|---|
| manifest_id / path / sha256 | 来源清单的标识、文件路径和文件字节摘要 |
| git_commit / working_tree_dirty | 本次核对一致的本地Git状态 |
| case_file_sha256 | 本题集字节摘要，与运行器实际读取的题目文件核对 |
| local_conditions_match | true仅表示批次开始前本地已覆盖条件匹配 |
| checked_at / validation_scope | 核对时间及范围，当前为batch_start_only |
| server_state_verified | 固定false，没有确认目标服务器的代码或进程环境 |

只在批次开始前检查一次，运行过程中不持续监控修改；运行期间仍应保持条件不变。没有比较Key或Base URL，也不能确定远程模型服务版本。报告保存清单的引用和摘要，不复制密钥、URL或.env。原始清单请一起保留在本地，SHA不是文件备份。

如果更改了运行器等源码，上一版清单应被拒绝。旧基线标签仍指向旧快照，不要移动标签或用新清单倒填旧实验。工作区为dirty时也允许记录与核对开发状态，但必须在报告中明确，不把它称为已完整固化的环境。
