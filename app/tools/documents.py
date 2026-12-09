import json

from .preview import DEMO_DIR


# 文档 ID → 样例目录中的文件名
DOCUMENTS = {
    "DOC-001": "实验记录.pdf",
}


def get_demo_document_info(document_id: str) -> dict:
    # 1. 检查类型与空输入
    if not isinstance(document_id, str):
        raise ValueError("document_id 必须是字符串")

    document_id = document_id.strip()

    if not document_id:
        raise ValueError("document_id 不能为空")

    # 2. 根据 ID 查找登记的文件名
    filename = DOCUMENTS.get(document_id)

    if filename is None:
        return {
            "document_id": document_id,
            "found": False,
            "record": None,
        }

    # 3. 获取真实文件的元数据
    path = DEMO_DIR / filename

    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError("样例文件不可用")

        size_bytes = path.stat().st_size
    except OSError as error:
        raise ValueError("无法读取样例文件信息") from error

    # 4. 返回结构化结果
    return {
        "document_id": document_id,
        "found": True,
        "record": {
            "filename": path.name,
            "extension": path.suffix.lower(),
            "size_bytes": size_bytes,
        },
    }


if __name__ == "__main__":
    for document_id in ["DOC-001", "DOC-999"]:
        result = get_demo_document_info(document_id)
        print(json.dumps(result, ensure_ascii=False, indent=2))