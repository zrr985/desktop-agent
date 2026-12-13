"""离线重算 CIT01～CIT04 的混合评分。保留原始模型判断和分数。"""

import argparse
from datetime import datetime, timezone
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
                  score=score(fact, citation), agrees=(fact, citation) == LABELS[row["id"]])
    return result


def replay(row):
    if (row["rubric_version"] != "citation-judge-v1" or row["id"] not in LABELS
            or row["status"] not in ("ok", "api_error", "invalid_output")
            or "source_sha256" in row):
        raise ValueError("需要原始评判记录")
    data = row["input"]
    # 四个样例都来自 Q03。根据当时保存的输入核对规则结果，不重新检索。
    record = {"case_id": "Q03", "run_status": "completed",
              "response": {"answer": data["answer"], "tool_results": [{"evidence": data["evidence"]}]}}
    if check_citations(record)["automatic_status"] != row["mechanical_status"]:
        raise ValueError("原报告与当前引用 ID 检查不一致")
    result = combine(row)
    if row["status"] == "ok":
        fact = row["verdict"]["fact_supported"]
        citation = row["verdict"]["citation_supported"]
        if (type(row["score"]) is not int or row["score"] != score(fact, citation)
                or row["agrees"] is not ((fact, citation) == LABELS[row["id"]])):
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
