"""离线检查四道报告题的引用ID是否出现；不判定语义支持或整题通过。"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from uuid import uuid4


# 来自report-comparison-v1预定判据，不能从本次实际输出或可编辑expected反推。
REQUIRED_IDS = {
    "Q01": ("ppo_navigation.md#2",),
    "Q03": ("sac_navigation.txt#1",),
    "Q05": (),
    "D05": ("nav_071_report.md#1", "nav_071_report.md#2"),
}
ID_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_./-])([A-Za-z0-9][A-Za-z0-9_.-]*\.(?:md|txt|pdf)#[A-Za-z0-9_-]+)"
)


def check_citations(record, *, requirements=REQUIRED_IDS):
    response = record.get("response")
    answer = response.get("answer") if isinstance(response, dict) else None
    result = {
        "checker_version": "report-citation-presence-v1",
        "case_id": record.get("case_id"), "mode": record.get("mode"),
        "attempt_id": record.get("attempt_id"), "request_id": record.get("request_id"),
        "repeat_index": record.get("repeat_index"),
        "automatic_status": "unsupported", "review_status": "pending", "task_status": "pending",
        "answer_for_review": answer, "checks": {}, "missing_ids": [], "unavailable_ids": [],
        "manual_checks": ["事实是否正确", "每个引用能否支持对应事实", "是否有编造或遗漏用户要求"],
        "scope_note": "仅检查完整片段ID的出现和返回可用性；即使passed，也不证明引用支持事实或整题通过。",
    }
    if record.get("case_id") not in requirements:
        return result
    if record.get("mode") == "direct":
        # 仍检查回答中凭空出现的片段编号，不把合理的保留意见自动计为通过。
        required = []
        result["scope_note"] = "直接回答未提供报告，无必需引用。另行核实任务是否完成、有无猜测或虚构来源。"
    else:
        required = list(requirements[record["case_id"]])
    result["required_ids"] = required
    if record.get("run_status") != "completed" or not isinstance(answer, str) or not answer.strip():
        result.update(automatic_status="needs_evidence")
        result["checks"]["answer_available"] = {"status": "unverified", "reason": "没有已完成任务的有效回答，不能检查引用遗漏"}
        return result
    mentioned = list(dict.fromkeys(ID_PATTERN.findall(answer)))
    tools = response.get("tool_results")
    available = list(dict.fromkeys(
        evidence["chunk_id"] for tool in tools if isinstance(tool, dict)
        and isinstance(tool.get("evidence"), list) for evidence in tool["evidence"]
        if isinstance(evidence, dict) and isinstance(evidence.get("chunk_id"), str)
    )) if isinstance(tools, list) else []
    missing = [name for name in required if name not in mentioned]
    unavailable = [name for name in mentioned if name not in available]
    result.update(mentioned_ids=mentioned, returned_ids=available,
                  missing_ids=missing, unavailable_ids=unavailable)
    result["checks"] = {
        "required_ids_in_answer": {
            "status": "not_required" if not required else "failed" if missing else "passed",
            "reason": f"必需ID：{required}；回答缺少：{missing}"},
        "required_evidence_returned": {
            "status": "unverified" if not isinstance(tools, list) else
                      "not_required" if not required else
                      "passed" if set(required) <= set(available) else "failed",
            "reason": f"函数返回的片段ID：{available}；未验证每个ID对应原文是否支持事实"},
        "mentioned_ids_returned": {
            "status": "unverified" if not isinstance(tools, list) else "failed" if unavailable else "passed",
            "reason": f"回答提到但未在返回结果中找到的ID：{unavailable}"},
    }
    statuses = [item["status"] for item in result["checks"].values()]
    result["automatic_status"] = ("failed" if "failed" in statuses else
                                  "needs_evidence" if "unverified" in statuses else
                                  "not_required" if not required else "passed")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="compare_reports生成的原始JSONL报告，不请求模型")
    args = parser.parse_args(argv)
    source = args.report.resolve()
    try:
        raw = source.read_bytes()
        records = [json.loads(line) for line in raw.decode("utf-8-sig").splitlines() if line.strip()]
        if not records or any(not isinstance(row, dict) or not
                              {"case_id", "response", "model_requests"} <= row.keys() for row in records):
            raise ValueError("需要原始配对运行报告，不能使用已有检查报告或复核汇总")
    except (OSError, ValueError) as error:
        parser.error(f"无法读取原始报告：{error}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = source.with_name(f"{source.stem}-citations-{stamp}-{uuid4().hex[:8]}.jsonl")
    with output.open("x", encoding="utf-8") as file:
        for record in records:
            result = check_citations(record)
            result.update(source_report=str(source), source_sha256=hashlib.sha256(raw).hexdigest())
            file.write(json.dumps(result, ensure_ascii=False)+"\n")
            print(f'{result["case_id"]} | 第{result["repeat_index"] or 1}轮 | {result["mode"]} | '
                  f'引用出现检查：{result["automatic_status"]} | 整题结论：pending')
            if result["missing_ids"]:
                print("  回答缺少：", ", ".join(result["missing_ids"]))
            if result["unavailable_ids"]:
                print("  未返回的引用：", ", ".join(result["unavailable_ids"]))
    print("检查报告：", output)
    print("未请求模型，原报告未修改。passed只表示机械检查通过；事实与引用对应关系仍需复核。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
