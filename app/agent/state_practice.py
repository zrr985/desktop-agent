"""用消息角色观察 LangGraph 如何覆盖或追加状态。"""

import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph


class OverwriteState(TypedDict):
    messages: list[str]


class AppendState(TypedDict):
    messages: Annotated[list[str], operator.add]


def show_case(label: str, state_schema: type, return_history: bool) -> None:
    def append_role(state, role: str) -> dict:
        update = [role]
        if return_history:
            update = state["messages"] + update
        return {"messages": update}

    def model_node(state) -> dict:
        return append_role(state, "assistant")

    def tool_node(state) -> dict:
        return append_role(state, "tool")

    builder = StateGraph(state_schema)
    builder.add_node("model", model_node)
    builder.add_node("tools", tool_node)
    builder.add_edge(START, "model")
    builder.add_edge("model", "tools")
    builder.add_edge("tools", END)
    graph = builder.compile()

    print(f"\n{label}")
    states = graph.stream({"messages": ["system", "user"]}, stream_mode="values")
    steps = ("初始状态", "模型节点后", "工具节点后")
    for step, state in zip(steps, states, strict=True):
        messages = state["messages"]
        print(f"  {step}，{len(messages)} 条 {messages}")


def main() -> None:
    show_case("A · 默认覆盖，节点只返回新消息", OverwriteState, return_history=False)
    show_case("B · 默认覆盖，节点返回完整历史", OverwriteState, return_history=True)
    show_case("C · 追加 reducer，节点只返回新消息", AppendState, return_history=False)
    show_case("D · 追加 reducer，节点仍返回完整历史", AppendState, return_history=True)


if __name__ == "__main__":
    main()
