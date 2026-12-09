"""保存开发题的模型输入、回答和待人工填写的评审栏。"""

import json

from openai import APIError

from app.rag.evidence_eval import index_experiment_ids, rank_evidence


def record_dev_answers(chunks, cases, selected_ids, ask, report_path):
    cases_by_id = {case["id"]: case for case in cases if case["split"] == "dev"}
    selected_ids = list(dict.fromkeys(selected_ids))
    invalid_ids = [case_id for case_id in selected_ids if case_id not in cases_by_id]
    if invalid_ids:
        raise ValueError(f"以下题目不在开发集：{', '.join(invalid_ids)}")

    ids_by_chunk = index_experiment_ids(chunks)
    report_path.parent.mkdir(parents=True, exist_ok=True)

    with report_path.open("x", encoding="utf-8", newline="\n") as stream:
        for case_id in selected_ids:
            case = cases_by_id[case_id]
            evidence = rank_evidence(chunks, case["question"], ids_by_chunk)[:2]
            record = {
                "case_id": case_id,
                "split": case["split"],
                "question": case["question"],
                "answerable": case["answerable"],
                "expected_answer": case["expected_answer"],
                "reference_evidence_ids": case["evidence_ids"],
                "supplied_evidence": [
                    {"chunk_id": chunk["chunk_id"], "text": chunk["text"]}
                    for chunk in evidence
                ],
                "status": "answered",
                "answer": None,
                "request_error": None,
                "review": {
                    "fact_correct": None,
                    "completeness": None,
                    "citation_support": None,
                    "notes": None,
                },
            }
            if evidence:
                try:
                    record["answer"] = ask(case["question"], evidence)
                    if not record["answer"]:
                        record["status"] = "empty_answer"
                except APIError as error:
                    record["status"] = "request_error"
                    record["request_error"] = {
                        "type": type(error).__name__,
                        "http_status": getattr(error, "status_code", None),
                    }
            else:
                record["status"] = "no_candidates"
                record["answer"] = "资料未提供"

            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            stream.flush()
            evidence_ids = [chunk["chunk_id"] for chunk in evidence]
            print(f"{case_id} · {record['status']} · 输入 {evidence_ids}")
