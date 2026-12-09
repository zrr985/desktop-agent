"""第八周开发集的本地检索评测。"""

import re

from app.rag.bm25 import search_bm25


EXPERIMENT_ID_PATTERN = re.compile(r"NAV-\d+")


def evidence_coverage(ranked_ids, evidence_ids, k):
    """计算该题前 k 条中找齐了多少参考证据。"""
    return len(set(ranked_ids[:k]) & evidence_ids) / len(evidence_ids)


def index_experiment_ids(chunks):
    return {
        chunk["chunk_id"]: set(EXPERIMENT_ID_PATTERN.findall(
            " ".join([chunk["title"], chunk["section"], chunk["text"]]).upper()
        ))
        for chunk in chunks
    }


def rank_evidence(chunks, question, ids_by_chunk):
    requested_ids = set(EXPERIMENT_ID_PATTERN.findall(question.upper()))
    return [
        row["chunk"]
        for row in search_bm25(chunks, [question])
        if requested_ids.issubset(ids_by_chunk[row["chunk"]["chunk_id"]])
    ]


def evaluate_dev_evidence(chunks, cases):
    dev_cases = [case for case in cases if case["split"] == "dev"]
    answerable = [case for case in dev_cases if case["answerable"]]
    if not answerable:
        raise ValueError("开发集需要至少一道带参考证据的可答题。")

    ids_by_chunk = index_experiment_ids(chunks)
    for case in answerable:
        evidence_ids = set(case["evidence_ids"])
        if not evidence_ids or not evidence_ids.issubset(ids_by_chunk):
            raise ValueError(f"开发题 {case['id']} 的参考证据缺失或不在语料中。")

    coverage_by_k = {1: [], 2: []}
    print(f"开发集：{len(dev_cases)} 题 · 语料：{len(chunks)} 个片段")

    for case in dev_cases:
        question = case["question"]
        ranked_ids = [
            chunk["chunk_id"] for chunk in rank_evidence(chunks, question, ids_by_chunk)
        ]
        evidence_ids = case["evidence_ids"]
        line = f"{case['id']} · Top-2 {ranked_ids[:2]} · 参考 {evidence_ids}"
        if not case["answerable"]:
            print(f"{line} · 资料不足，记录候选")
            continue

        required_ids = set(evidence_ids)
        for k, values in coverage_by_k.items():
            values.append(evidence_coverage(ranked_ids, required_ids, k))
        found_at_1 = len(required_ids.intersection(ranked_ids[:1]))
        found_at_2 = len(required_ids.intersection(ranked_ids[:2]))
        print(f"{line} · 找到证据 Top-1 {found_at_1}/{len(required_ids)} · Top-2 {found_at_2}/{len(required_ids)}")

    total = len(answerable)
    for k, values in coverage_by_k.items():
        hit = sum(value > 0 for value in values)
        complete = sum(value == 1 for value in values)
        average_recall = sum(values) / total
        print(
            f"Top-{k} · 任一证据命中 {hit}/{total}"
            f" · 全部证据找齐 {complete}/{total}"
            f" · 平均证据召回率 {average_recall:.1%}"
        )
