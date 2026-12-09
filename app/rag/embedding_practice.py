from math import sqrt

from openai import OpenAI

from app.core.config import load_client_config


def cosine_similarity(left, right):
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = sqrt(sum(value * value for value in left))
    right_norm = sqrt(sum(value * value for value in right))
    return dot / (left_norm * right_norm)


def embed_texts(client, texts):
    response = client.embeddings.create(
        model="text-embedding-v4",
        input=texts,
        dimensions=1024,
        encoding_format="float",
    )
    vectors = {item.index: item.embedding for item in response.data}
    return [vectors[index] for index in range(len(texts))]


def main():
    from app.rag.bm25 import search_bm25
    from app.rag.read_pdf import DEFAULT_PDF, read_pdf_pages

    client = OpenAI(**load_client_config())
    pages = [
        dict(page, title="", section="")
        for page in read_pdf_pages(DEFAULT_PDF)
    ]

    # 两页正文一起向量化，之后的两个问题都复用这份索引。
    page_vectors = embed_texts(client, [page["text"] for page in pages])
    index = list(zip(pages, page_vectors, strict=True))
    print("索引中的页数：", len(index))

    questions = [
        "NAV-052 的实际成功率是多少？",
        "NAV-052 实际有多少比例到达终点？",
    ]

    for question in questions:
        query_vector = embed_texts(client, [question])[0]
        ranking = [
            (page["page"], cosine_similarity(query_vector, vector))
            for page, vector in index
        ]
        ranking.sort(key=lambda item: item[1], reverse=True)

        bm25_results = search_bm25(pages, [question])

        print("\n问题：", question)
        print("BM25 第一名：第", bm25_results[0]["chunk"]["page"], "页")
        for page_number, score in ranking:
            print(f"向量检索：第 {page_number} 页，相似度 {score:.4f}")


if __name__ == "__main__":
    main()
