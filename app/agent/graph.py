"""用 LangGraph 编排现有桌面预览工具循环。"""

from collections.abc import Callable
import json
from typing import Literal

from langgraph.graph import END, START, StateGraph

from . import loop
from .prompts import SYSTEM_PROMPT
from .state import PreviewState


def build_preview_graph(client):
    def model_node(state: PreviewState) -> dict:
        can_call_tools = state["tool_batches"] < loop.MAX_TOOL_BATCHES
        tool_choice = "auto" if can_call_tools else "none"
        message = loop._request(client, state["messages"], tool_choice=tool_choice)

        if can_call_tools and message.tool_calls:
            return {
                "messages": state["messages"] + [message.model_dump(exclude_none=True)],
                "pending_calls": message.tool_calls,
            }
        return {"answer": message.content, "pending_calls": []}

    def tools_node(state: PreviewState) -> dict:
        batch_results = []
        tool_messages = []
        for call in state["pending_calls"]:
            result = loop.execute_tool(call)
            batch_results.append(result)
            tool_messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(result, ensure_ascii=False),
            })

        return {
            "messages": state["messages"] + tool_messages,
            "pending_calls": [],
            "tool_results": state["tool_results"] + batch_results,
            "tool_batches": state["tool_batches"] + 1,
            "batch_has_error": any("error" in result for result in batch_results),
        }

    def after_model(state: PreviewState) -> Literal["tools", "finish"]:
        return "tools" if state["pending_calls"] else "finish"

    def after_tools(state: PreviewState) -> Literal["model", "tool_error"]:
        return "tool_error" if state["batch_has_error"] else "model"

    def finish_tool_error(state: PreviewState) -> dict:
        message = loop._request(client, state["messages"], tool_choice="none")
        return {"answer": message.content}

    graph = StateGraph(PreviewState)
    graph.add_node("model", model_node)
    graph.add_node("tools", tools_node)
    graph.add_node("tool_error", finish_tool_error)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_model, {"tools": "tools", "finish": END})
    graph.add_conditional_edges("tools", after_tools, {"model": "model", "tool_error": "tool_error"})
    graph.add_edge("tool_error", END)
    return graph.compile()


def _run_with_trace(graph, initial_state: PreviewState, trace: Callable[[str], None]) -> PreviewState:
    state = initial_state
    events = graph.stream(initial_state, stream_mode=["updates", "values"], version="v2")
    for event in events:
        if event["type"] == "updates":
            for node, fields in event["data"].items():
                trace(f"[轨迹] 节点 {node} 更新 {', '.join(fields)}")
        elif event["type"] == "values":
            state = event["data"]
            roles = ",".join(message["role"] for message in state["messages"])
            trace(
                f"[状态] messages={len(state['messages'])} roles={roles} "
                f"pending_calls={len(state['pending_calls'])} "
                f"tool_batches={state['tool_batches']} "
                f"batch_has_error={state['batch_has_error']} "
                f"answer_ready={bool(state['answer'])}"
            )
    return state


def ask_preview_graph(
    client, question: str, *, trace: Callable[[str], None] | None = None,
) -> tuple[str, list[dict]]:
    initial_state: PreviewState = {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ],
        "pending_calls": [],
        "tool_results": [],
        "tool_batches": 0,
        "batch_has_error": False,
        "answer": None,
    }
    graph = build_preview_graph(client)
    if trace is None:
        final_state = graph.invoke(initial_state)
    else:
        final_state = _run_with_trace(graph, initial_state, trace)
    answer = final_state["answer"]
    if not answer:
        raise ValueError("模型没有生成预览说明")
    return answer, final_state["tool_results"]
