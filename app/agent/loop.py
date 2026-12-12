"""示例桌面预览与原生 Function Calling 问答。"""

import argparse
from functools import partial
import json
import sys
from ..tools.documents import get_demo_document_info
from ..tools.preview import preview_demo
from ..tools.reports import search_reports
from .prompts import DEFAULT_QUESTION, SYSTEM_PROMPT
from app.core.config import MODEL_NAME, load_client_config
import time
from app.core.request_log import current_request_id, save_request_log


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "preview_demo",
            "description": "预览示例目录，返回可整理、冲突、跳过和各分类的数量。无需参数。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
        {
        "type": "function",
        "function": {
            "name": "get_demo_document_info",
            "description": "按文档 ID 查询样例文件的文件名、扩展名和字节数。",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {
                        "type": "string",
                        "description": "样例文档 ID，例如 DOC-001。",
                    },
                },
                "required": ["document_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_reports",
            "description": "按用户原问题检索导航实验报告正文，返回片段 ID 和原文。",
            "parameters": {
                "type": "object",
                "properties": {"question": {"type": "string", "description": "完整用户问题，保留实验编号和时间限定。"}},
                "required": ["question"],
                "additionalProperties": False,
            },
        },
    },
]

def execute_tool(call) -> dict:
    name = call.function.name
    if name not in ("preview_demo", "get_demo_document_info", "search_reports"):
        return {"error": "未知工具"}

    try:
        arguments = json.loads(call.function.arguments)
    except (TypeError, json.JSONDecodeError):
        return {"error": "工具参数必须是有效 JSON"}

    if name == "preview_demo":
        if arguments != {}:
            return {"error": "preview_demo 只接受空对象 {}"}
        try:
            return preview_demo()
        except ValueError:
            return {"error": "无法读取示例目录"}

    if name == "search_reports":
        if not isinstance(arguments, dict) or set(arguments) != {"question"}:
            return {"error": "检索报告需要且只接受 question"}
        try:
            return search_reports(arguments["question"])
        except (OSError, UnicodeError):
            return {"error": "无法读取样例报告"}
        except ValueError as error:
            return {"error": str(error)}

    if not isinstance(arguments, dict) or set(arguments) != {"document_id"}:
        return {"error": "查询工具需要且只接受 document_id"}

    try:
        return get_demo_document_info(document_id=arguments["document_id"])
    except ValueError as error:
        return {"error": str(error)}


def _request(client, messages, tool_choice, *, use_tools=True):
    from openai import APIError

    start = time.perf_counter()
    try:
        format_options = {"tools": TOOLS, "tool_choice": tool_choice} if use_tools else {}
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=messages,
            extra_body={"enable_thinking": False},
            **format_options,
        )
        if not response.choices:
            raise ValueError("模型没有返回可用结果")
    except (APIError, ValueError) as error:
        save_request_log({
            "stage": "model",
            "status": "error",
            "model": MODEL_NAME,
            "tool_choice": tool_choice,
            "elapsed_seconds": round(time.perf_counter() - start, 2),
            "error_type": type(error).__name__,
            "http_status": getattr(error, "status_code", None),
        })
        raise

    save_data = {
        "stage": "model",
        "status": "success",
        "model": response.model,
        "tool_choice": tool_choice,
        "elapsed_seconds": round(time.perf_counter() - start, 2),
        "finish_reason": response.choices[0].finish_reason,
    }
    if response.usage is not None:
        save_data["input_tokens"] = response.usage.prompt_tokens
        save_data["output_tokens"] = response.usage.completion_tokens
        save_data["total_tokens"] = response.usage.total_tokens

    save_request_log(save_data)
    return response.choices[0].message


MAX_TOOL_BATCHES = 3


def ask_preview(client, question: str) -> tuple[str, list[dict]]:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    results = []

    for batch_index in range(MAX_TOOL_BATCHES + 1):
        can_call_tools = batch_index < MAX_TOOL_BATCHES
        tool_choice = "auto" if can_call_tools else "none"
        message = _request(client, messages, tool_choice=tool_choice)

        if not can_call_tools or not message.tool_calls:
            break

        messages.append(message.model_dump(exclude_none=True))
        for call in message.tool_calls:
            result = execute_tool(call)
            if current_request_id.get() is not None:
                save_request_log({
                    "stage": "tool",
                    "tool_name": call.function.name,
                    "tool_call_id": call.id,
                    "status": "error" if "error" in result else "success",
                })
            results.append(result)
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(result, ensure_ascii=False),
            })

    if not message.content:
        raise ValueError("模型没有生成预览说明")
    return message.content, results


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ask",
        nargs="?",
        const=DEFAULT_QUESTION,
        help="调用百炼解释样例预览，可传入自己的问题",
    )
    parser.add_argument("--graph", action="store_true", help="用 LangGraph 运行问答循环")
    parser.add_argument("--trace", action="store_true", help="显示 LangGraph 节点与状态变更")
    args = parser.parse_args(argv)
    if args.trace and not args.graph:
        parser.error("--trace 需要与 --graph 和 --ask 一起使用")
    if args.graph and args.ask is None:
        parser.error("--graph 需要与 --ask 一起使用")

    if args.ask is None:
        try:
            print(json.dumps(preview_demo(), ensure_ascii=False, indent=2))
        except ValueError as error:
            print(error, file=sys.stderr)
            return 1
        return 0

    ask = ask_preview
    if args.graph:
        try:
            from .graph import ask_preview_graph
        except ModuleNotFoundError as error:
            if error.name != "langgraph":
                raise
            print("缺少可选依赖 langgraph，请参考 README 的 LangGraph 运行方式。", file=sys.stderr)
            return 1
        ask = ask_preview_graph
        if args.trace:
            ask = partial(ask, trace=print)

    try:
        config = load_client_config()
    except ValueError as error:
        print(f"配置错误：{error}", file=sys.stderr)
        return 1

    from openai import APIError, OpenAI

    client = OpenAI(**config)
    try:
        answer, results = ask(client, args.ask)
    except APIError as error:
        print(f"百炼请求失败（{type(error).__name__}）。", file=sys.stderr)
        return 1
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1

    for result in results:
        print("工具结果：", json.dumps(result, ensure_ascii=False))
    print("模型回答：" if results else "模型直接回复：", answer)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
