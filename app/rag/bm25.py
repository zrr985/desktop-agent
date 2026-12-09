"""对文档片段做 BM25 关键词排序。"""

import re
from collections import Counter
from math import log

TOKEN_PATTERN = r"NAV-\d+|实际成功率|目标成功率|[A-Za-z]+|\d+%?|[\u4e00-\u9fff]"


def tokenize(text):
    return re.findall(TOKEN_PATTERN, text.upper())


def idf(total_chunks, matched_chunks):
    ratio = (total_chunks - matched_chunks + 0.5) / (matched_chunks + 0.5)
    return log(1 + ratio)


def bm25_term_score(idf_value, frequency, length, avg_length):
    k1 = 1.2
    b = 0.75
    length_factor = 1 - b + b * length / avg_length
    return idf_value * (frequency * (k1 + 1)) / (frequency + k1 * length_factor)


def search_bm25(chunks, keywords):
    documents = [
        tokenize(" ".join([chunk["title"], chunk["section"], chunk["text"]]))
        for chunk in chunks
    ]
    total_length = sum(len(tokens) for tokens in documents)
    if total_length == 0:
        return []

    avg_length = total_length / len(documents)
    query_terms = list(dict.fromkeys(tokenize(" ".join(keywords))))
    weights = {
        term: idf(len(documents), sum(term in tokens for tokens in documents))
        for term in query_terms
    }

    results = []
    for chunk, tokens in zip(chunks, documents):
        counts = Counter(tokens)
        matched = [term for term in query_terms if counts[term]]
        if matched:
            score = sum(
                bm25_term_score(weights[term], counts[term], len(tokens), avg_length)
                for term in matched
            )
            results.append({"score": score, "matched": matched, "chunk": chunk})

    results.sort(key=lambda result: result["score"], reverse=True)
    return results
