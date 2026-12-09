"""发现本地 MCP 工具；给出文档编号时再执行查询。"""

import argparse
import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run(document_id, *, missing_id=False):
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "app.mcp.document_server"]
    )
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            catalog = await session.list_tools()
            for tool in catalog.tools:
                print("tools/list →", tool.name, tool.description)
                print("参数约定：", json.dumps(tool.inputSchema, ensure_ascii=False))

            if document_id is None and not missing_id:
                return
            arguments = {} if missing_id else {"document_id": document_id}
            print("tools/call → get_demo_document_info", arguments, flush=True)
            result = await session.call_tool("get_demo_document_info", arguments)
            print("工具错误：", result.isError)
            for item in result.content:
                if item.type == "text":
                    print("Server 返回：", item.text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("document_id", nargs="?", help="例如 DOC-001；省略时只发现工具")
    group.add_argument("--missing-id", action="store_true", help="用空参数调用工具，观察必填字段校验")
    args = parser.parse_args()
    asyncio.run(run(args.document_id, missing_id=args.missing_id))
