"""分两次运行，观察文档查询前后的 SQLite 检查点。"""

import argparse
from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from app.tools.documents import get_demo_document_info


class PracticeState(TypedDict):
    pending_calls: list[dict]
    result: dict | None
    answer: str


def model(state: PracticeState) -> dict:
    # 模拟一个固定问题的两次模型回复，使每次实验都停在同一位置。
    result = state["result"]
    if result is None:
        print("[model] 请求查询 DOC-001")
        return {"pending_calls": [{"name": "get_demo_document_info",
                                   "arguments": {"document_id": "DOC-001"}}]}

    print("[model] 读取工具结果")
    if result["found"]:
        return {"answer": f'{result["document_id"]} 的大小是 {result["record"]["size_bytes"]} 字节。'}
    return {"answer": f'未找到 {result["document_id"]}。'}


def tools(state: PracticeState) -> dict:
    call = state["pending_calls"][0]
    print("[tools] 执行", call["name"], call["arguments"])
    result = get_demo_document_info(**call["arguments"])
    return {"result": result, "pending_calls": []}


def after_model(state: PracticeState):
    return "tools" if state["pending_calls"] else END


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "resume"])
    parser.add_argument("--after-tools", action="store_true", help="启动任务时在工具写回结果后暂停")
    args = parser.parse_args()
    if args.after_tools and args.action != "start":
        parser.error("--after-tools 用于 start；resume 自动读取已保存的执行位置")
    path = Path("reports/checkpoint-practice.sqlite3")
    path.parent.mkdir(exist_ok=True)
    config = {"configurable": {"thread_id": "doc-size-practice"}}

    builder = StateGraph(PracticeState)
    builder.add_node("model", model)
    builder.add_node("tools", tools)
    builder.add_edge(START, "model")
    builder.add_conditional_edges("model", after_model, ["tools", END])
    builder.add_edge("tools", "model")
    with SqliteSaver.from_conn_string(str(path)) as saver:
        graph = builder.compile(checkpointer=saver)
        snapshot = graph.get_state(config)
        if args.action == "start":
            if snapshot.next:
                print("已有暂停的任务，请运行 resume。")
                return
            initial_state = {"pending_calls": [], "result": None, "answer": ""}
            if args.after_tools:
                graph.invoke(initial_state, config, interrupt_after=["tools"])
            else:
                graph.invoke(initial_state, config, interrupt_before=["tools"])
        else:
            if not snapshot.next:
                print("没有待恢复的任务，请先运行 start。")
                return
            print("从 SQLite 读到 next =", snapshot.next)
            graph.invoke(None, config)

        snapshot = graph.get_state(config)
        print("pending_calls =", snapshot.values["pending_calls"])
        print("result =", snapshot.values["result"])
        print("next =", snapshot.next)
        if snapshot.values["answer"]:
            print("回答：", snapshot.values["answer"])


if __name__ == "__main__":
    main()
