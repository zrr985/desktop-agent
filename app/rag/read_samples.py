from pathlib import Path
import argparse
import json
import re
from app.rag.chunks import load_text_chunks

def search_chunks(chunks, keywords):
    results = []

    for chunk in chunks:
        searchable_text = " ".join([
            chunk["title"],
            chunk["section"],
            chunk["text"],
        ])
        matched = [word for word in keywords if word in searchable_text]

        if matched:
            results.append({
                "score": len(matched),
                "matched": matched,
                "chunk": chunk,
            })

    results.sort(key=lambda result: result["score"], reverse=True)
    return results

def answer_with_evidence(question, chunk):
    from openai import OpenAI
    from app.core.config import load_client_config

    client = OpenAI(**load_client_config())
    return answer_from_chunks(client, question, [chunk])


def answer_from_chunks(client, question, chunks):
    from app.core.config import MODEL_NAME

    evidence = "\n\n".join(
        f"片段 ID：{chunk['chunk_id']}\n原文：\n{chunk['text']}"
        for chunk in chunks
    )

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {
                "role": "system",
                "content": (
    "请根据提供的原文回答问题。"
    "如果用户问数值或当前状态，而原文写明尚未统计或待确认，请如实复述这个状态，并引用片段 ID。"
"如果用户问是否达标或满足某个条件，而判断所需的数据尚未统计或待确认，"
"请先说明目前无法判断，再说明原因，并引用片段 ID。"
    "如果原文给出了该项的数值，请回答该数值，并引用片段 ID。"
    "只有原文没有提供与所问事项相关的信息时，才回答「资料未提供」。"

                ),
            },
            {
                "role": "user",
                "content": f"问题：{question}\n\n{evidence}",
            },
        ],
    )
    return response.choices[0].message.content

project_dir = Path(__file__).resolve().parents[2]
samples_dir = project_dir / "data" / "rag_samples"

parser = argparse.ArgumentParser()
parser.add_argument("--answer", action="store_true")
parser.add_argument("--eval-retrieval", action="store_true")
parser.add_argument("--eval-rag", action="store_true")
parser.add_argument("--include-pdf", action="store_true")
parser.add_argument("--bm25", action="store_true", help="使用 BM25 对片段排序")
comparison = parser.add_mutually_exclusive_group()
comparison.add_argument("--compare-retrieval", action="store_true", help="用同一题集对比 BM25 和向量检索")
comparison.add_argument("--compare-rewrite", action="store_true", help="对比自动改写前后的证据排名")
comparison.add_argument("--compare-decomposition", action="store_true", help="对比查询拆解和改写前后的证据覆盖")
parser.add_argument("--challenge", action="store_true", help="为查询拆解与改写实验使用挑战集")
parser.add_argument("--eval-evidence", action="store_true", help="评测第八周开发集的证据检索")
parser.add_argument("--eval-answers", nargs="+", metavar="CASE_ID", help="保存指定开发题的输入证据和模型回答")
args = parser.parse_args()
if args.challenge and not args.compare_decomposition:
    parser.error("--challenge 需与 --compare-decomposition 一起使用")

filenames = ("ppo_navigation.md", "sac_navigation.txt")
if args.eval_evidence or args.eval_answers or args.compare_decomposition:
    filenames += ("nav_071_report.md", "nav_072_report.md", "nav_073_report.md")

sample_paths = [samples_dir / filename for filename in filenames]
challenge_dir = project_dir / "data" / "rag_decomposition_challenge"
if args.challenge:
    sample_paths.extend(challenge_dir / name for name in ("nav_084_corridor.md", "nav_085_warehouse.md"))

all_chunks = load_text_chunks(sample_paths)

search = search_chunks
if args.bm25:
    from app.rag.bm25 import search_bm25

    search = search_bm25

if args.include_pdf:
    from app.rag.read_pdf import DEFAULT_PDF, read_pdf_pages

    for record in read_pdf_pages(DEFAULT_PDF):
        if record["text"]:
            all_chunks.append({
                "chunk_id": f"{record['source']}#p{record['page']}",
                "source": record["source"],
                "title": DEFAULT_PDF.stem,
                "section": f"第 {record['page']} 页",
                "page": record["page"],
                "text": record["text"],
            })


if args.compare_decomposition:
    from app.rag.decomposition_eval import compare_decomposition

    if args.challenge:
        cases = json.loads((challenge_dir / "cases.json").read_text(encoding="utf-8"))
        compare_decomposition(all_chunks, cases)
        raise SystemExit(0)

    data_dir = project_dir / "data"
    evaluation_cases = json.loads((data_dir / "rag_eval_cases.json").read_text(encoding="utf-8"))
    examples = json.loads((data_dir / "rag_decomposition_cases.json").read_text(encoding="utf-8"))
    controls = {
        case["id"]: case
        for case in evaluation_cases
        if case["split"] == "dev" and case["id"] in {"D05", "Q03", "Q09"}
    }
    compare_decomposition(all_chunks, [controls["D05"], *examples, controls["Q03"], controls["Q09"]])
    raise SystemExit(0)


if args.eval_answers:
    from datetime import datetime

    from openai import OpenAI

    from app.core.config import load_client_config
    from app.rag.answer_eval import record_dev_answers

    cases_path = project_dir / "data" / "rag_eval_cases.json"
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    report_path = project_dir / "reports" / f"rag-answers-dev-{timestamp}.jsonl"
    try:
        with OpenAI(**load_client_config()) as client:
            record_dev_answers(
                all_chunks, cases, args.eval_answers,
                lambda question, evidence: answer_from_chunks(client, question, evidence),
                report_path,
            )
    except ValueError as error:
        parser.exit(1, f"答案记录失败：{error}\n")
    print("逐题报告：", report_path)
    raise SystemExit(0)


if args.eval_evidence:
    from app.rag.evidence_eval import evaluate_dev_evidence

    cases_path = project_dir / "data" / "rag_eval_cases.json"
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    try:
        evaluate_dev_evidence(all_chunks, cases)
    except ValueError as error:
        parser.exit(1, f"证据评测失败：{error}\n")
    raise SystemExit(0)


if args.compare_retrieval or args.compare_rewrite:
    from openai import APIError, OpenAI

    from app.core.config import load_client_config
    from app.rag.bm25 import search_bm25
    from app.rag.embedding_practice import cosine_similarity, embed_texts
    from app.rag.query_rewrite import rewrite_retrieval_query

    cases_name = "rag_rewrite_cases.json" if args.compare_rewrite else "rag_cases.json"
    cases_path = project_dir / "data" / cases_name
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    doc_texts = [
        " ".join([chunk["title"], chunk["section"], chunk["text"]])
        for chunk in all_chunks
    ]
    questions = [case["question"] for case in cases]
    retrieval_questions = (
        [rewrite_retrieval_query(question) for question in questions]
        if args.compare_rewrite else questions
    )
    unique_queries = list(dict.fromkeys(questions + retrieval_questions))

    try:
        client_config = load_client_config()
    except ValueError as error:
        parser.exit(1, f"配置错误：{error}\n")

    try:
        with OpenAI(**client_config) as client:
            doc_vectors = embed_texts(client, doc_texts)
            query_vectors = embed_texts(client, unique_queries)
    except APIError as error:
        parser.exit(1, f"向量请求失败：{type(error).__name__}\n")

    index = list(zip(all_chunks, doc_vectors, strict=True))
    vectors_by_query = dict(zip(unique_queries, query_vectors, strict=True))
    id_pattern = re.compile(r"NAV-\d+")
    texts_by_id = {
        chunk["chunk_id"]: text
        for chunk, text in zip(all_chunks, doc_texts, strict=True)
    }
    ids_by_chunk = {
        chunk_id: set(id_pattern.findall(text.upper()))
        for chunk_id, text in texts_by_id.items()
    }

    def rank_vector_evidence(original_question, retrieval_question):
        query_vector = vectors_by_query[retrieval_question]
        ranking = [
            (chunk["chunk_id"], cosine_similarity(query_vector, vector))
            for chunk, vector in index
        ]
        ranking.sort(key=lambda item: item[1], reverse=True)
        vector_id = ranking[0][0]

        requested_ids = set(id_pattern.findall(original_question.upper()))
        filtered_ids = [
            chunk_id for chunk_id, _ in ranking
            if requested_ids.issubset(ids_by_chunk[chunk_id])
        ]
        filtered_top2 = filtered_ids[:2]

        metric_terms = [
            term for term in ("目标成功率", "实际成功率")
            if term in retrieval_question
        ]
        reranked_ids = filtered_top2
        if len(metric_terms) == 1:
            metric = metric_terms[0]
            reranked_ids = sorted(
                filtered_top2,
                key=lambda chunk_id: metric in texts_by_id[chunk_id],
                reverse=True,
            )
        reranked_id = reranked_ids[0] if reranked_ids else None
        return vector_id, filtered_top2, reranked_id

    if args.compare_rewrite:
        before_hits = after_hits = total = 0

        for case, retrieval_question in zip(cases, retrieval_questions, strict=True):
            original_question = case["question"]
            _, _, before_id = rank_vector_evidence(original_question, original_question)
            _, _, after_id = rank_vector_evidence(original_question, retrieval_question)
            evidence_ids = case["evidence_ids"]
            if case["answerable"]:
                total += 1
                before_hits += int(before_id in evidence_ids)
                after_hits += int(after_id in evidence_ids)

            print(case["id"])
            print("原问题：", original_question)
            print("检索问题：", retrieval_question)
            print("改写前 Top-1：", before_id)
            print("改写后 Top-1：", after_id)
            print("参考证据：", evidence_ids)
            print()

        print(f"Top-1 证据命中 · 改写前 {before_hits}/{total} · 改写后 {after_hits}/{total}")
        raise SystemExit(0)

    bm25_hits = vector_hits = filtered_hits = total = 0
    filtered_top2_hits = reranked_hits = 0

    for case in cases:
        question = case["question"]
        bm25_results = search_bm25(all_chunks, [question])
        bm25_id = bm25_results[0]["chunk"]["chunk_id"] if bm25_results else None
        vector_id, filtered_top2, reranked_id = rank_vector_evidence(question, question)
        filtered_id = filtered_top2[0] if filtered_top2 else None

        evidence_ids = case["evidence_ids"]
        if case["answerable"]:
            total += 1
            bm25_hits += int(bm25_id in evidence_ids)
            vector_hits += int(vector_id in evidence_ids)
            filtered_hits += int(filtered_id in evidence_ids)
            filtered_top2_hits += int(
                any(chunk_id in evidence_ids for chunk_id in filtered_top2)
            )
            reranked_hits += int(reranked_id in evidence_ids)

        print(
            case["id"], "BM25", bm25_id, "向量", vector_id,
            "向量+编号", filtered_id, "向量+编号 Top-2", filtered_top2,
            "指标重排", reranked_id, "参考", evidence_ids,
        )

    print(
        f"Top-1 证据命中 · BM25 {bm25_hits}/{total} · 向量 {vector_hits}/{total}"
        f" · 向量+编号 {filtered_hits}/{total}"
        f" · 向量+编号 Top-2 {filtered_top2_hits}/{total}"
        f" · 重排 Top-1 {reranked_hits}/{total}"
    )
    raise SystemExit(0)


if args.eval_retrieval or args.eval_rag:
    if args.eval_rag:
        from openai import APIError

    keywords_by_case = {
        "Q01": ["NAV-048", "实际成功率", "复核"],
        "Q02": ["NAV-048", "目标成功率"],
        "Q03": ["NAV-051", "实际成功率"],
        "Q04": ["NAV-051", "目标成功率"],
        "Q05": ["NAV-048", "激光雷达"],
        "Q06": ["NAV-048", "算法"],
        "Q07": ["NAV-048", "最初", "实际成功率"],
        "Q08": ["NAV-051", "算法"],
        "Q09": ["NAV-051", "目标", "85%"],
        "Q10": ["NAV-051", "训练"],
    }

    cases_path = project_dir / "data" / "rag_cases.json"
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    hits = 0
    total = 0

    for case in cases:
        ranked = search(all_chunks, keywords_by_case[case["id"]])
        best_chunk = ranked[0]["chunk"] if ranked else None
        first_id = best_chunk["chunk_id"] if best_chunk is not None else None

        if case["answerable"]:
            total += 1
            if first_id in case["evidence_ids"]:
                hits += 1

        print(case["id"], "第一名：", first_id, "参考证据：", case["evidence_ids"])

        if args.eval_rag:
            print("问题：", case["question"])
            if best_chunk is None:
                print("实际回答： 资料未提供")
            else:
                print("送给模型的原文：", best_chunk["text"])
                try:
                    answer = answer_with_evidence(case["question"], best_chunk)
                except APIError as error:
                    print(f"模型请求失败：{type(error).__name__}")
                else:
                    print("实际回答：", answer)
            print("参考答案：", case["expected_answer"])
            print()

    print(f"Top-1 证据命中：{hits}/{total}")
    raise SystemExit(0)

question = "NAV-048 用了什么型号的激光雷达？"
keywords = ["NAV-048", "激光雷达"]
if args.include_pdf:
    question = "NAV-052 的实际成功率是多少？"
    keywords = ["NAV-052", "实际成功率"]

results = search(all_chunks, keywords)

for result in results:
    chunk = result["chunk"]
    score = round(result["score"], 3) if args.bm25 else result["score"]
    print("分数：", score, "命中：", result["matched"])
    print("片段 ID：", chunk["chunk_id"])
    print("证据：", chunk["text"])

if args.answer:
    if results:
        best_chunk = results[0]["chunk"]
        print("\n送给模型的片段：", best_chunk["chunk_id"])
        print("模型回答：", answer_with_evidence(question, best_chunk))
    else:
        print("资料未提供")
