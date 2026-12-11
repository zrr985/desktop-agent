"""对比原问题检索与按指标拆解、改写后的证据覆盖。"""

import re

from app.rag.evidence_eval import (
    EXPERIMENT_ID_PATTERN,
    index_experiment_ids,
    rank_evidence,
)
from app.rag.query_rewrite import normalize_single_metric_query


# 受限的指标同义表达，只帮助识别比较意图；不改用户原问题或写死证据编号。
TARGET_TERMS = ("目标成功率", "目标值", "计划值", "达标线", "计划标准", "原本要达到的比例")
ACTUAL_TERMS = ("实际成功率", "实际值", "实测值", "实测成功率", "复核值", "最后确认的比例")
GAP_TERMS = ("差多少个百分点", "差了多少个百分点", "高多少个百分点", "低多少个百分点")
REQUEST_LIMIT = re.compile(
    r"(?<!不)(?:只|仅)(?:告诉我|想知道|需要(?:知道)?|查(?:一下)?|问|看)"
)
GIVEN_PERCENTAGE = re.compile(r"\d+(?:\.\d+)?\s*[%％]")


def split_comparison_query(question):
    experiment_ids = set(EXPERIMENT_ID_PATTERN.findall(question.upper()))
    if len(experiment_ids) != 1:
        return []

    # 用户明确限定所问内容时，只检查限定语之后的需求。
    requested = REQUEST_LIMIT.split(question, maxsplit=1)[-1]
    has_target = any(term in requested for term in TARGET_TERMS)
    has_actual = any(term in requested for term in ACTUAL_TERMS)
    # 没给出比较基准的差值题，需要从资料补查另一项指标。
    asks_for_gap = (
        (has_target or has_actual)
        and any(term in requested for term in GAP_TERMS)
        and not GIVEN_PERCENTAGE.search(question)
    )
    if not ((has_target and has_actual) or asks_for_gap):
        return []

    experiment_id = next(iter(experiment_ids))
    return [f"{experiment_id} 目标成功率", f"{experiment_id} 实际成功率"]


def select_comparison_evidence(chunks, subqueries, ids_by_chunk):
    """各取一个指标的首选片段，同一片段只回传一次。"""
    selected = {}
    for query in subqueries:
        ranked = rank_evidence(chunks, query, ids_by_chunk)
        if ranked:
            first = ranked[0]
            selected[first["chunk_id"]] = first
    return list(selected.values())


def compare_decomposition(chunks, cases):
    ids_by_chunk = index_experiment_ids(chunks)
    answerable_count = 0
    baseline_complete = 0
    experiment_complete = 0

    for case in cases:
        question = case["question"]
        reference = set(case["evidence_ids"])
        baseline = rank_evidence(chunks, question, ids_by_chunk)[:2]
        baseline_ids = [chunk["chunk_id"] for chunk in baseline]
        subqueries = split_comparison_query(question)
        selected_ids = baseline_ids
        query_display = "沿用原问题"

        if subqueries:
            query_display = f"拆成两条 {subqueries}"
            selected = select_comparison_evidence(chunks, subqueries, ids_by_chunk)
            selected_ids = [chunk["chunk_id"] for chunk in selected]
        else:
            retrieval_query = normalize_single_metric_query(question)
            if retrieval_query != question:
                query_display = f"单指标改写 {retrieval_query}"
                ranked = rank_evidence(chunks, retrieval_query, ids_by_chunk)
                selected_ids = [chunk["chunk_id"] for chunk in ranked[:2]]

        print(f"{case['id']} · {question}")
        print(f"  检索查询：{query_display}")
        if not reference:
            print(f"  原问题 Top-2：{baseline_ids}")
            print(f"  实验入选：{selected_ids} · 资料不足，仅记录候选")
            continue

        answerable_count += 1
        before = len(reference.intersection(baseline_ids))
        after = len(reference.intersection(selected_ids))
        baseline_complete += before == len(reference)
        experiment_complete += after == len(reference)

        print(f"  原问题 Top-2：{baseline_ids} · 命中 {before}/{len(reference)}")
        print(f"  实验入选：{selected_ids} · 命中 {after}/{len(reference)}")
        print(f"  参考证据：{case['evidence_ids']}")

    print(f"可答题证据全部找齐 · 原问题 {baseline_complete}/{answerable_count}"
          f" · 拆解与改写 {experiment_complete}/{answerable_count}")
