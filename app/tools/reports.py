"""在项目登记的只读样例报告中查找可引用的原文。"""

from pathlib import Path

from app.rag.chunks import load_text_chunks
from app.rag.decomposition_eval import select_comparison_evidence, split_comparison_query
from app.rag.evidence_eval import index_experiment_ids, rank_evidence


SAMPLES_DIR = Path(__file__).resolve().parents[2] / "data" / "rag_samples"
REPORT_NAMES = (
    "ppo_navigation.md", "sac_navigation.txt",
    "nav_071_report.md", "nav_072_report.md", "nav_073_report.md",
)


def search_reports(question: str) -> dict:
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question 必须是非空字符串")
    chunks = load_text_chunks(SAMPLES_DIR / name for name in REPORT_NAMES)
    ids_by_chunk = index_experiment_ids(chunks)
    subqueries = split_comparison_query(question)
    if subqueries:
        selected = select_comparison_evidence(chunks, subqueries, ids_by_chunk)
    else:
        selected = rank_evidence(chunks, question, ids_by_chunk)[:2]
    return {"evidence": [
        {"chunk_id": chunk["chunk_id"], "text": chunk["text"]}
        for chunk in selected
    ]}
