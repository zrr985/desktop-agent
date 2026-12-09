"""让千问通过 LangChain 查询样例文档，并查看一次问答的消息记录。"""

import argparse

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langchain_openai import ChatOpenAI
from openai import APIError

from app.core.config import MODEL_NAME, load_client_config
from app.tools.documents import get_demo_document_info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", help="想向样例文档助手提出的问题")
    args = parser.parse_args()
    try:
        config = load_client_config()
    except ValueError as error:
        parser.exit(1, f"配置错误：{error}\n")

    doc_tool = StructuredTool.from_function(
        func=get_demo_document_info,
        description="按文档 ID 查询样例文件的名称和字节数。",
    )
    agent = create_agent(
        model=ChatOpenAI(model=MODEL_NAME, **config),
        tools=[doc_tool],
        system_prompt="用户查询具体文档时请调用工具，根据工具结果简洁回答。缺少文档 ID 时先询问。",
    )
    try:
        result = agent.invoke(
            {"messages": [{"role": "user", "content": args.question}]},
            config={"recursion_limit": 10},
        )
    except APIError as error:
        parser.exit(1, f"模型请求失败（{type(error).__name__}）。\n")
    for message in result["messages"]:
        if isinstance(message, ToolMessage):
            print("本地工具返回：", message.content)
        elif isinstance(message, AIMessage):
            if message.tool_calls:
                for call in message.tool_calls:
                    print("模型请求工具：", call["name"], call["args"])
            else:
                print("千问回答：", message.text)


if __name__ == "__main__":
    main()
