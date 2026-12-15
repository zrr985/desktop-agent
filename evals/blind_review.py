"""新材料先独立标注，再用原有拆分提示词与引用规则复核。默认只展示题目。"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from openai import OpenAI

from app.core.config import MODEL_NAME, load_client_config
from . import split_judge as judge
from .check_report_citations import check_citations
from .hybrid_citations import score

CASES = Path(__file__).with_name("citation-holdout-v2.json")
OUT = CASES.parents[1] / "reports"
KEYS = ("fact_supported", "citation_supported")


def load_cases():
    raw = CASES.read_bytes()
    rows = json.loads(raw.decode("utf-8-sig"))
    if [r["id"] for r in rows] != ["H21", "H22", "H23", "H24"]:
        raise ValueError("题号与预定顺序不一致")
    for r in rows:
        if (set(r) != {"id", "question", "answer", "evidence", "reference_answer"}
                or len(r["evidence"]) != 2
                or len({e["chunk_id"] for e in r["evidence"]}) != 2
                or any(set(e) != {"chunk_id", "text"} for e in r["evidence"])):
            raise ValueError("每题需要两份来源，不得在题目中附评分标签")
    return rows, sha256(raw).hexdigest()


def show(row):
    print(f'\n{row["id"]}  {row["question"]}')
    for item in row["evidence"]:
        print(item["chunk_id"], item["text"])
    print("候选回答", row["answer"])


def label(rows, digest):
    labels = {}
    print("第一位判断事实，忽略编号。第二位逐项核对引用是否完整且支持对应说法。")
    print("直接由已引用数据推出的比较结论无需额外引用。1 表示通过，0 表示未通过。")
    for row in rows:
        show(row)
        while True:
            value = input("依次输入事实、引用两位数字，或 q 取消：").strip()
            if value.lower() == "q":
                print("已取消，未写入标签。")
                return
            if value in ("00", "01", "10", "11"):
                labels[row["id"]] = dict(zip(KEYS, (v == "1" for v in value)))
                break
    data = {"dataset_sha256": digest, "created_at": datetime.now(timezone.utc).isoformat(),
            "labels": labels}
    raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"human-v2-{sha256(raw).hexdigest()[:16]}.json"
    with path.open("xb") as file:
        file.write(raw)
    print("人工标注已保存，尚未请求模型。")
    print(path)


def read_labels(path, rows, digest):
    raw = path.read_bytes()
    fingerprint = sha256(raw).hexdigest()
    data = json.loads(raw.decode("utf-8"))
    labels = data["labels"]
    if (path.name != f"human-v2-{fingerprint[:16]}.json" or data["dataset_sha256"] != digest
            or set(labels) != {r["id"] for r in rows}
            or any(set(v) != set(KEYS) or any(type(v[k]) is not bool for k in KEYS)
                   for v in labels.values())):
        raise ValueError("题集、标注内容或文件名已改变，请核对原始文件")
    return labels, fingerprint


def evaluate(client, pool, row):
    # 该函数不接收人工标签。两份原文各支持一个问题要求，缺一不可。
    record = {"case_id": row["id"], "run_status": "completed",
              "response": {"answer": row["answer"], "tool_results": [{"evidence": row["evidence"]}]}}
    required = {row["id"]: [e["chunk_id"] for e in row["evidence"]]}
    status = check_citations(record, requirements=required)["automatic_status"]
    if status not in ("passed", "failed"):
        raise ValueError("无法确认引用编号")
    fact_input, cite_input = judge.branch_inputs(row)
    start = perf_counter()
    f = pool.submit(judge.request_branch, client, judge.FACT, fact_input, KEYS[0], start)
    if status == "failed":
        citation = {"status": "skipped", "total_tokens": 0, "verdict": None}
    else:
        c = pool.submit(judge.request_branch, client, judge.CITATION, cite_input, KEYS[1], start)
        citation = c.result()
    fact = f.result()
    result = {"id": row["id"], "model": MODEL_NAME, "mechanical_status": status,
              "fact": fact, "citation": citation, "model_call_count": 1 + int(status == "passed"),
              "elapsed_seconds": round(perf_counter() - start, 3), "verdict": None, "score": None}
    if fact["status"] == "ok" and citation["status"] in ("ok", "skipped"):
        a = fact["verdict"][KEYS[0]]
        b = status == "passed" and citation["verdict"][KEYS[1]]
        result.update(verdict={KEYS[0]: a, KEYS[1]: b}, score=score(a, b))
    return result


def run(rows, digest, labels, fingerprint):
    config = load_client_config()
    if config["max_retries"] != 0:
        raise ValueError("本轮不自动重试")
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"judge-v2-{uuid4().hex[:12]}.jsonl"
    print(f"将请求 {MODEL_NAME} 最多 {2*len(rows)} 次，可能计费。报告保存在", path)
    valid = matched = calls = 0
    with path.open("x", encoding="utf-8") as file, OpenAI(**config) as client, ThreadPoolExecutor(2) as pool:
        for row in rows:
            result = evaluate(client, pool, row)
            human = labels[row["id"]]
            verdict = result["verdict"]
            agrees = None if verdict is None else verdict == human
            result.update(dataset_sha256=digest, labels_sha256=fingerprint,
                          human=human, agrees=agrees, attempt_id=uuid4().hex)
            file.write(json.dumps(result, ensure_ascii=False) + "\n")
            file.flush()
            calls += result["model_call_count"]
            valid += int(verdict is not None)
            matched += int(agrees is True)
            print(row["id"], "人工", human, "级联", verdict, "引用分支", result["citation"]["status"])
    ratio = f"{matched}/{valid}" if valid else "无有效判断"
    print(f"请求 {calls} 次，有效 {valid}/{len(rows)}，待判 {len(rows)-valid}，两项均一致 {ratio}")
    return int(valid != len(rows))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--label", action="store_true", help="离线逐题打标，不请求模型")
    mode.add_argument("--run", type=Path, metavar="人工标注文件", help="请求千问并比较，可能计费")
    args = parser.parse_args(argv)
    try:
        rows, digest = load_cases()
        if args.run:
            labels, fingerprint = read_labels(args.run, rows, digest)
            return run(rows, digest, labels, fingerprint)
        print("离线人工复核 · 4 题 · 不请求模型")
        if args.label:
            label(rows, digest)
        else:
            for row in rows:
                show(row)
    except (ValueError, OSError, TypeError, KeyError, EOFError) as error:
        parser.error(f"请检查输入和文件（{type(error).__name__}）。没有自动重试。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
