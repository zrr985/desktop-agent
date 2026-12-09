"""通过标准输入输出提供一个只读文档工具。"""

from mcp.server.fastmcp import FastMCP

from app.tools.documents import get_demo_document_info


server = FastMCP("sample-documents")
server.add_tool(
    get_demo_document_info,
    description="按文档 ID 查询样例文件的名称、扩展名和大小。",
)

if __name__ == "__main__":
    server.run(transport="stdio")
