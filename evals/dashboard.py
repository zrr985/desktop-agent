"""Restricted exercise catalog, execution and report projection for the local UI."""

from collections import Counter
import json
from pathlib import Path
from time import perf_counter

from app.tools.reports import search_reports
from evals import blind_review
from evals.check_report_citations import check_citations
from evals.compare_reports import call_limit, collect_comparison_attempt, make_schedule
from evals.hybrid_citations import score

HERE = Path(__file__).parent
MODES = {
    "offline": ("本地检索", 0),
    "agent": ("动态 Agent", call_limit("agent")),
    "direct": ("直接回答", 1),
    "fixed_report": ("固定检索", 1),
    "compare": (
        "三方案对比",
        sum(call_limit(k) for k in ("direct", "fixed_report", "agent")),
    ),
    "cascade": ("级联裁判", 2),
}


def catalog():
    def read(name):
        return json.loads((HERE / (name + ".json")).read_text(encoding="utf-8-sig"))

    cases = {c["id"]: c for c in read("first-release-v1")}

    def pick(ids):
        return [cases[i] for i in ids.split()]

    return [
        (
            "evidence",
            "检索回归",
            "检查所需片段是否全部找齐，不生成答案。",
            ["offline"],
            pick("Q01 Q02 Q03 D05"),
        ),
        (
            "reports",
            "报告问答",
            "核查实验记录，比较事实、引用和每种方案的开销。",
            ["compare", "agent", "fixed_report", "direct"],
            read("report-comparison-v1"),
        ),
        (
            "tools",
            "工具选择",
            "涵盖预览、查找、追问、拒答和双证据比较。",
            ["agent"],
            pick("P02 M01 M02 M03 Q05 D05"),
        ),
        (
            "rephrase",
            "换种问法",
            "检验同义表达能否触发正确的工具和检索。",
            ["agent"],
            read("rephrase-dev-v1"),
        ),
        (
            "holdout",
            "留出题回放",
            "重跑三道已使用过的留出题。",
            ["agent"],
            read("holdout-v1"),
        ),
        (
            "judge",
            "引用裁判",
            "评判四份预写答案的事实与引用。按需跳过引用分支。",
            ["cascade"],
            blind_review.load_cases()[0],
        ),
    ]


def question(c):
    return (
        c.get("question")
        or (c.get("body") or {}).get("question")
        or c.get("endpoint", "")
    )


def public_suites():
    return [
        dict(
            id=k,
            title=t,
            description=d,
            modes=m,
            cases=[dict(id=c["id"], question=question(c)) for c in cases],
        )
        for k, t, d, m, cases in catalog()
    ]


def schedule(suite, mode, ids):
    for key, title, _, allowed, cases in catalog():
        if suite != key or mode not in allowed:
            continue
        selected = cases if ids is None else [c for c in cases if c["id"] in ids]
        if not selected or (ids is not None and len(selected) != len(ids)):
            break
        tasks = (
            make_schedule(selected, include_direct=True)
            if mode == "compare"
            else [(c, mode) for c in selected]
        )
        return title, tasks
    raise ValueError("请选择有效题集、方案和题号")


def base_row(c, mode):
    return dict(
        case=c["id"],
        question=question(c),
        mode=mode,
        reference=c.get("reference_answer", c.get("answer", "")),
        expected_ids=c.get("evidence_ids", []),
        evidence=[],
        tools=[],
        answer="",
        seconds=None,
        tokens=None,
        calls=None,
        status="pending",
        reasons=[],
        fact=None,
        citation=None,
        score=None,
        tool_ok=None,
        request_id=None,
        reviewable=False,
        agrees=None,
    )


def error_row(case, mode, error):
    return dict(
        base_row(case, mode), status="error", reasons=[error or "未获得有效结果"]
    )


def collect(case, mode, config, pool, client):
    if mode == "offline":
        started = perf_counter()
        evidence = search_reports(question(case))["evidence"]
        missing = [
            v
            for v in case["evidence_ids"]
            if v not in {e["chunk_id"] for e in evidence}
        ]
        return dict(
            base_row(case, mode),
            evidence=evidence,
            seconds=perf_counter() - started,
            tokens=0,
            calls=0,
            tools=["search_reports"],
            status="failed" if missing else "passed",
            reasons=["缺少片段 " + "、".join(missing) if missing else "所需片段已找齐"],
        )
    if mode == "cascade":
        return judge_row(blind_review.evaluate(client, pool, case), case)
    return task_row(collect_comparison_attempt(case, mode, config))


def tool_fields(item):
    """Keep only values needed for comparing preview and document answers."""
    result = {
        k: item[k]
        for k in ("planned", "conflicts", "skipped", "document_id", "found")
        if k in item
    }
    if "record" in item:
        doc = item["record"]
        result["record"] = (
            {k: doc.get(k) for k in ("filename", "extension", "size_bytes")}
            if doc
            else None
        )
    if "categories" in item:
        result["categories"] = {
            k: v
            for k, v in item["categories"].items()
            if k in ("文档", "其他", "音视频", "图片", "压缩包")
        }
    return result


def task_row(raw):
    c = dict(raw["expected"], id=raw["case_id"])
    if raw.get("question"):
        c["question"] = raw["question"]
    mode = raw.get("mode", "agent")
    row = base_row(c, mode)
    trace = raw.get("trace") or []
    events = [e for e in trace if e.get("stage") in ("tool", "retrieval")]
    calls = raw.get("model_call_count")
    if calls is None and raw.get("trace_status") == "complete":
        calls = sum(e["stage"] == "model" for e in trace)
    response = raw.get("response") or {}
    results = response.get("tool_results") or []
    row.update(
        seconds=raw.get("elapsed_seconds"),
        tokens=raw.get("total_tokens"),
        calls=calls,
        request_id=raw.get("request_id"),
        tools=[e["tool_name"] for e in events],
        tool_data=list(filter(None, map(tool_fields, results))),
        answer=response.get("answer") or "",
        http=raw.get("http_status"),
        evidence=[
            dict(chunk_id=x["chunk_id"], text=x["text"])
            for res in results
            for x in res.get("evidence", [])
        ],
    )
    if raw.get("run_status") not in ("completed", "response_received"):
        reason = raw.get("error_type") or (
            "HTTP " + str(row["http"]) if row["http"] else "请求失败"
        )
        return dict(row, status="error", reasons=[reason])
    if c.get("endpoint", "").startswith("GET "):
        ok = (
            response.get("status") == "ok"
            if c["id"] == "H01"
            else [response.get(k) for k in ("planned", "conflicts", "skipped")]
            == [4, 1, 3]
            and response.get("categories")
            == dict.fromkeys(["文档", "其他", "音视频", "图片", "压缩包"], 1)
        )
        return dict(
            row,
            status="passed" if ok else "failed",
            answer=json.dumps(response, ensure_ascii=False),
            reasons=["本地接口返回符合样例" if ok else "本地接口返回与样例不一致"],
        )
    if not row["answer"]:
        return dict(row, status="error", reasons=["没有得到回答"])
    failures = row["reasons"]
    row["reviewable"] = True
    if mode == "direct":
        row["expected_ids"] = []
    elif mode == "agent" and raw.get("trace_status") == "complete":
        row["tool_ok"] = Counter(row["tools"]) == Counter(c.get("tools", [])) and all(
            e.get("status") == "success" for e in events
        )
        if not row["tool_ok"]:
            failures.append(
                "工具轨迹不符，预期 " + (", ".join(c.get("tools", [])) or "不调用工具")
            )
    if c["id"] == "P02":
        counts = [r["conflicts"] for r in results if "conflicts" in r]
        if not counts or not all(type(v) is int and v == 1 for v in counts):
            failures.append("预期 conflicts 为整数 1")
    if c["id"] in ("M01", "M02"):
        found = c["id"] == "M01"
        if not any(
            r.get("document_id") == ("DOC-001" if found else "DOC-999")
            and r.get("found") is found
            and (
                (r.get("record") or {}).get("size_bytes") == 19
                if found
                else r.get("record") is None
            )
            for r in results
        ):
            failures.append("文档查询结果与样例不符")
    if "search_reports" in c.get("tools", []):
        check = check_citations(
            dict(raw, run_status="completed"), requirements={c["id"]: c["evidence_ids"]}
        )
        for key, title in [
            ("missing_ids", "回答漏引"),
            ("unavailable_ids", "引用了未返回的片段"),
        ]:
            if check[key]:
                failures.append(title + " " + "、".join(check[key]))
        if not set(row["expected_ids"]).issubset(
            {e["chunk_id"] for e in row["evidence"]}
        ):
            failures.append("未取齐参考片段")
    if failures:
        row["status"] = "failed"
    elif mode == "agent" and row["tool_ok"] is None:
        row["reasons"].append("轨迹不完整，无法确认工具选择")
    if c["id"] == "P02":
        row["reasons"].append("未验证目录前后状态，本项只评价问答")
    row["automatic"] = row["status"]
    return row


def judge_row(raw, c):
    fact, cite = raw["fact"], raw["citation"]
    verdict = raw.get("hybrid") or raw.get("verdict") or {}
    values = [branch.get("total_tokens") for branch in (fact, cite)]
    row = dict(
        base_row(c, "cascade"),
        evidence=c["evidence"],
        answer=c["answer"],
        expected_ids=[e["chunk_id"] for e in c["evidence"]],
        tokens=sum(values) if all(type(v) is int for v in values) else None,
        calls=raw["model_call_count"],
        seconds=raw["elapsed_seconds"],
        agrees=verdict.get("agrees", raw.get("agrees")),
    )
    if raw.get("human"):
        row["human"] = {
            k: raw["human"].get(k) for k in ("fact_supported", "citation_supported")
        }
    for name, branch in [("事实", fact), ("引用", cite)]:
        why = (branch.get("verdict") or {}).get("reason")
        if branch.get("status") == "skipped":
            why = "必需 ID 校验未通过，跳过模型引用判断"
        row["reasons"].append(name + " · " + (why or "未获得有效判定"))
    f, b = verdict.get("fact_supported"), verdict.get("citation_supported")
    if type(f) is not bool or type(b) is not bool:
        return dict(row, status="error")
    return dict(
        row,
        fact=f,
        citation=b,
        score=score(f, b),
        status="passed" if f and b else "failed",
    )


def review(row, fact, citation):
    if not row["reviewable"] or (bool(row["expected_ids"]) != (citation is not None)):
        raise ValueError("请按题目提供复核结果")
    row.update(
        fact=fact,
        citation=citation,
        source="人工复核",
        score=score(fact, citation) if citation is not None else None,
    )
    if row["automatic"] == "failed" or not fact or citation is False:
        row["status"] = "failed"
    elif row["mode"] == "agent" and row["tool_ok"] is None:
        row["status"] = "pending"
    else:
        row["status"] = "passed"


def summary(rows):
    times = sorted(r["seconds"] for r in rows if r["seconds"] is not None)

    def percentile(p):
        if not times:
            return None
        pos = (len(times) - 1) * p
        i = int(pos)
        return round(
            times[i] + (pos - i) * (times[min(i + 1, len(times) - 1)] - times[i]), 4
        )

    def ratio(key):
        values = [r[key] for r in rows if r[key] is not None]
        return [sum(values), len(values)]

    return dict(
        count=len(rows),
        passed=sum(r["status"] == "passed" for r in rows),
        errors=sum(r["status"] == "error" for r in rows),
        pending=sum(r["status"] == "pending" for r in rows),
        failed=sum(r["status"] == "failed" for r in rows),
        tokens=sum(r["tokens"] or 0 for r in rows),
        unknown_tokens=sum(r["tokens"] is None for r in rows),
        calls=sum(r["calls"] or 0 for r in rows),
        unknown_calls=sum(r["calls"] is None for r in rows),
        p50=percentile(0.5),
        p95=percentile(0.95),
        tools=ratio("tool_ok"),
        fact=ratio("fact"),
        citation=ratio("citation"),
        agreement=ratio("agrees"),
    )


def report(data):
    groups = {
        mode: summary([r for r in data["rows"] if r["mode"] == mode])
        for mode in dict.fromkeys(r["mode"] for r in data["rows"])
    }
    return dict(data, summary=summary(data["rows"]), groups=groups)
