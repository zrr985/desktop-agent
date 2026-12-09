"""逐页提取 PDF 文本并保留来源和页码。"""

import argparse
from collections.abc import Iterator
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError


DEFAULT_PDF = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "rag_samples"
    / "nav_052_report.pdf"
)


def read_pdf_pages(pdf_path: Path) -> Iterator[dict]:
    reader = PdfReader(pdf_path)

    for page_number, page in enumerate(reader.pages, start=1):
        yield {
            "source": pdf_path.name,
            "page": page_number,
            "text": page.extract_text().strip(),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "pdf_path",
        nargs="?",
        type=Path,
        default=DEFAULT_PDF,
        help="PDF 文件路径，省略时读取 NAV-052 样例。",
    )
    args = parser.parse_args()

    try:
        for record in read_pdf_pages(args.pdf_path):
            print(f"\n--- {record['source']} 第 {record['page']} 页 ---")
            print(record["text"] or "（未提取到文本）")
    except (OSError, PdfReadError) as error:
        parser.exit(1, f"读取 PDF 失败：{error}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
