"""离线重算引用练习开发集或留出集的混合评分。保留原始模型判断和分数。"""

import argparse
from datetime import datetime, timezone
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

from .check_report_citations import check_citations


# 仅用于计分后的对照。顺序为事实有依据、引用支持。
LABELS = {
    "CIT01": (True, False),
    "CIT02": (True, True),
    "CIT03": (True, False),
    "CIT04": (False, False),
}
HOLDOUT = "citation-holdout-v1"


@cache
def holdout_cases():
    raw = Path(__file__).with_name(HOLDOUT + ".json").read_bytes()
    dataset = json.loads(raw.decode("utf-8-sig"))
    cases = {}
    for group in dataset["groups"]:
        evidence = [{"chunk_id": e["chunk_id"], "text": e["text"]} for e in group["evidence"]]
        required = group["required_ids"]
        if not required or not set(required) <= {e["chunk_id"] for e in evidence}:
            raise ValueError("留出集缺少必要证据")
        for case in group["cases"]:
            name = case["id"]
            labels = (case["fact_supported"], case["citation_supported"])
            if name in cases or not all(isinstance(v, bool) for v in labels):
                raise ValueError("留出集编号或标签错误")
            data = {"question": group["question"], "answer": case["answer"],
                    "evidence": evidence, "reference_answer": group["reference_answer"]}
            cases[name] = (data, required, labels)
    if dataset["dataset"] != HOLDOUT or list(cases) != ["JH01", "JH02", "JH03", "JH04"]:
        raise ValueError("留出集版本或顺序错误")
    return cases, sha256(raw).hexdigest()


def labels_for(name):
    if name in LABELS:
        return LABELS[name]
    cases, _ = holdout_cases()
    return cases[name][2]


def holdout_status(name, data):
    cases, _ = holdout_cases()
    expected_input, required, _ = cases[name]
    expected_input = expected_input.copy()
    if "reference_answer" not in data:
        expected_input.pop("reference_answer")
    if data != expected_input:
        raise ValueError("留出集输入与题集不一致")
    record = {"case_id": name, "run_status": "completed",
              "response": {"answer": data["answer"], "tool_results": [{"evidence": data["evidence"]}]}}
    return check_citations(record, requirements={name: required})["automatic_status"]


def score(fact, citation):
    if not fact:
        return 0
    return 2 if citation else 1


def combine(row):
    result = {"version": "citation-hybrid-v1", "fact_supported": None,
              "citation_supported": None, "score": None, "agrees": None}
    status = row["mechanical_status"]
    if row["status"] != "ok" or status not in ("passed", "failed"):
        return result

    verdict = row["verdict"]
    fact = verdict["fact_supported"]
    model_citation = verdict["citation_supported"]
    if not isinstance(fact, bool) or not isinstance(model_citation, bool):
        raise ValueError("判断值必须为布尔类型")

    citation = (status == "passed") and model_citation
    result.update(fact_supported=fact, citation_supported=citation,
                  score=score(fact, citation), agrees=(fact, citation) == labels_for(row["id"]))
    return result


def replay(row):
    if (row["rubric_version"] != "citation-judge-v1"
            or row["status"] not in ("ok", "api_error", "invalid_output")
            or "source_sha256" in row):
        raise ValueError("需要原始评判记录")
    data = row["input"]
    if row.get("dataset") == HOLDOUT:
        if row["dataset_sha256"] != holdout_cases()[1]:
            raise ValueError("留出集文件已变化")
        mechanical = holdout_status(row["id"], data)
    elif row["id"] in LABELS and "dataset" not in row:
        # 兼容第一版 Q03 的四条开发样例。
        record = {"case_id": "Q03", "run_status": "completed",
                  "response": {"answer": data["answer"], "tool_results": [{"evidence": data["evidence"]}]}}
        mechanical = check_citations(record)["automatic_status"]
    else:
        raise ValueError("题集或样例编号错误")
    if mechanical != row["mechanical_status"]:
        raise ValueError("原报告与当前引用 ID 检查不一致")
    result = combine(row)
    if row["status"] == "ok":
        fact = row["verdict"]["fact_supported"]
        citation = row["verdict"]["citation_supported"]
        if (type(row["score"]) is not int or row["score"] != score(fact, citation)
                or row["agrees"] is not ((fact, citation) == labels_for(row["id"]))):
            raise ValueError("原判分或标签与当前版本不一致")
    return {**row, "hybrid": result}


def print_summary(rows):
    paired = [row for row in rows if row["hybrid"]["score"] is not None]
    valid = len(paired)
    print(f"有效对照 {valid}/{len(rows)}")
    if valid:
        original = sum(row["agrees"] for row in paired)
        combined = sum(row["hybrid"]["agrees"] for row in paired)
        print(f"两项均与预设标签一致 | 仅模型 {original}/{valid} | 混合评判 {combined}/{valid}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="evals.judge_citations 生成的原始 JSONL")
    source = parser.parse_args(argv).report.resolve()
    try:
        raw = source.read_bytes()
        rows = []
        for number, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
            if not line.strip():
                continue
            try:
                rows.append(replay(json.loads(line)))
            except (ValueError, TypeError, KeyError) as error:
                parser.error(f"第 {number} 行无法复算，请核对评判报告（{error}）")
        if not rows:
            parser.error("评判报告为空")
        if len({row.get("dataset") for row in rows}) > 1:
            parser.error("开发集和留出集请分别复算")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        output = source.with_name(f"{source.stem}-hybrid-{stamp}-{uuid4().hex[:8]}.jsonl")
        digest = sha256(raw).hexdigest()
        with output.open("x", encoding="utf-8") as file:
            for row in rows:
                row.update(source_report=source.name, source_sha256=digest)
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
    except (OSError, UnicodeError):
        parser.error("请检查原报告路径、UTF-8 编码和目录权限")

    for row in rows:
        result = row["hybrid"]
        if result["score"] is None:
            print(f"{row['id']} | {row['status']} | 无有效判断，未计分")
            continue
        print(f"{row['id']} | ID 检查 {row['mechanical_status']} | "
              f"模型引用判断 {row['verdict']['citation_supported']} | "
              f"混合引用判断 {result['citation_supported']} | 原分 {row['score']} → 混合分 {result['score']}")
    print_summary(rows)
    print("离线重算报告：", output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
