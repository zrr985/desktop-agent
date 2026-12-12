"""同一进程内配对采集固定报告流程与原Agent；不自动评分、不自动重试。"""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from types import SimpleNamespace
from uuid import uuid4

from openai import APIError, OpenAI

from app.agent.loop import MAX_TOOL_BATCHES, ask_preview
from app.agent.report_workflow import ask_report
from app.core.config import MODEL_NAME, load_client_config
from app.core import request_log
from evals.conditions import verify_conditions
from evals.run_agent import read_trace, save_attempt


ROOT = Path(__file__).resolve().parents[1]
CASE_FILE = ROOT / "evals/report-comparison-v1.json"
CASE_IDS = ("Q01", "Q03", "Q05", "D05")
MODES = {"agent": ask_preview, "fixed_report": ask_report}


def make_schedule(cases, repeats=1):
    if type(repeats) is not int or not 1 <= repeats <= 3:
        raise ValueError("重复轮数必须是1到3的整数")
    schedule = []
    for repeat in range(repeats):
        for index, case in enumerate(cases):
            modes = ("fixed_report", "agent") if (index + repeat) % 2 == 0 else ("agent", "fixed_report")
            schedule.extend((case, mode) for mode in modes)
    return schedule


class RecordingClient:
    """记录SDK生成参数的副本；不记录客户端配置、密钥或HTTP头。"""

    def __init__(self, client, exchanges):
        def create(**kwargs):
            allowed = ("model", "messages", "tools", "tool_choice", "extra_body")
            exchange = {"sequence": len(exchanges) + 1,
                        "input": deepcopy({key: kwargs[key] for key in allowed if key in kwargs}),
                        "status": "started", "usage": None}
            exchanges.append(exchange)
            start = time.perf_counter()
            try:
                response = client.chat.completions.create(**kwargs)
                exchange.update(
                    status="response_received", model=response.model,
                    usage=response.usage.model_dump(mode="json") if response.usage is not None else None,
                    output=[{"finish_reason": choice.finish_reason,
                             "message": choice.message.model_dump(mode="json", exclude_none=True)}
                            for choice in response.choices])
                return response
            except (Exception, KeyboardInterrupt) as error:
                exchange.update(status="interrupted" if isinstance(error, KeyboardInterrupt) else "error",
                                error_type=type(error).__name__,
                                error_http_status=getattr(error, "status_code", None))
                raise
            finally:
                exchange["elapsed_seconds"] = round(time.perf_counter() - start, 3)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))


def results_in_inputs(exchanges):
    """失败时保留已经传入模型的结果；不声称捕获了所有中间状态。"""
    results, seen = [], set()
    for exchange in exchanges:
        for message in exchange["input"].get("messages", []):
            if message.get("role") == "tool":
                key = message.get("tool_call_id")
                if key in seen:
                    continue
                seen.add(key)
                results.append(json.loads(message["content"]))
            elif message.get("role") == "user":
                try:
                    payload = json.loads(message.get("content", ""))
                except (ValueError, TypeError):
                    continue
                if isinstance(payload, dict) and "question" in payload and isinstance(payload.get("evidence"), list):
                    results.append({"evidence": payload["evidence"]})
    return results


def collect_comparison_attempt(case, mode, config, *, client_factory=OpenAI, log_path=None):
    if mode not in MODES:
        raise ValueError("未知比较方案")
    question = case["body"]["question"]
    if not isinstance(question, str) or not question.strip():
        raise ValueError("问题必须是非空字符串")
    record = {
        "attempt_id": uuid4().hex, "request_id": uuid4().hex,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "case_id": case["id"], "mode": mode, "transport": "in_process",
        "expected": deepcopy(case), "question": question, "http_status": None,
        "run_status": "error", "error_type": None, "error_http_status": None,
        "response": None, "model_requests": [], "review_status": "pending",
        "model_config": {"requested_model": MODEL_NAME, "timeout": config["timeout"],
                         "max_retries": config["max_retries"],
                         "max_model_calls": MAX_TOOL_BATCHES + 1 if mode == "agent" else 1},
        "timing_scope": "fresh_client_setup_through_cleanup; excludes_batch_preflight_and_report_save",
        "scope_note": "直接调用应用函数，未测试HTTP层；语义和引用仍待复核。输入和回答仅保存在本地报告。",
    }
    token = request_log.current_request_id.set(record["request_id"])
    start = time.perf_counter()
    try:
        request_log.save_request_log({"stage": "received", "mode": mode, "transport": "in_process"})
        with client_factory(**config) as client:
            answer, results = MODES[mode](RecordingClient(client, record["model_requests"]), question)
        record.update(run_status="completed", response={"answer": answer, "tool_results": results})
    except KeyboardInterrupt:
        record.update(run_status="interrupted", error_type="KeyboardInterrupt")
    except Exception as error:
        # 保留失败尝试；不保存可能带有敏感URL/响应内容的异常字符串。
        record.update(error_type=type(error).__name__, error_http_status=getattr(error, "status_code", None))
        if not isinstance(error, (APIError, ValueError, OSError, UnicodeError)):
            record["run_status"] = "internal_error"
    finally:
        record["elapsed_seconds"] = round(time.perf_counter() - start, 3)
        try:
            request_log.save_request_log({"stage": "finished", "mode": mode,
                                         "status": record["run_status"],
                                         "elapsed_seconds": record["elapsed_seconds"]})
        except (OSError, UnicodeError) as error:
            record["logging_error_type"] = type(error).__name__
        finally:
            request_log.current_request_id.reset(token)
    record["trace"], record["trace_status"], record["notes"] = read_trace(
        log_path if log_path is not None else request_log.LOG_PATH, record["request_id"])
    if record.get("logging_error_type"):
        record["notes"].append("结束日志写入失败；以模型输入快照与已保存响应为可用证据，不能声称轨迹完整。")
    exchanges = record["model_requests"]
    record["model_call_count"] = len(exchanges)
    known_usage = exchanges and all(isinstance(row["usage"], dict)
        and type(row["usage"].get("total_tokens")) is int and row["usage"]["total_tokens"] >= 0
        for row in exchanges)
    record["total_tokens"] = sum(row["usage"]["total_tokens"] for row in exchanges) if known_usage else None
    record["observed_results"] = (record["response"]["tool_results"] if record["response"] is not None
                                   else results_in_inputs(exchanges))
    record["result_capture_scope"] = "returned_results" if record["response"] is not None else "model_input_snapshots_only"
    record["evidence_ids"] = list(dict.fromkeys(
        row["chunk_id"] for result in record["observed_results"] if isinstance(result, dict)
        for row in result.get("evidence", []) if isinstance(row, dict) and "chunk_id" in row))
    return record


def load_cases(path):
    raw = Path(path).read_bytes()
    cases = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(cases, list) or len(cases) != 4 or any(not isinstance(case, dict) for case in cases):
        raise ValueError("比较题集必须包含预定的四道开发题")
    if [case.get("id") for case in cases] != list(CASE_IDS):
        raise ValueError("比较题号或顺序与协议不一致")
    for case in cases:
        body = case.get("body")
        if (case.get("comparison_protocol") != "report-comparison-v1" or case.get("split") != "dev"
                or not isinstance(body, dict) or set(body) != {"question"}
                or not isinstance(body["question"], str) or not body["question"].strip()):
            raise ValueError("比较题集格式不符合协议")
    return cases, hashlib.sha256(raw).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case-file", type=Path, default=CASE_FILE)
    parser.add_argument("--manifest", type=Path, help="真实运行必须关联本题集的新条件清单")
    parser.add_argument("--repeats", type=int, choices=(1, 2, 3), default=1,
                        help="预先指定重复轮数，默认1；相邻轮对调每题的方案先后顺序")
    parser.add_argument("--dry-run", action="store_true", help="只列出运行安排；不读密钥、不请求模型、不写报告")
    args = parser.parse_args(argv)
    try:
        cases, digest = load_cases(args.case_file)
        schedule = make_schedule(cases, repeats=args.repeats)
        if args.dry_run:
            for index, (case, mode) in enumerate(schedule, 1):
                print(f'{index}. {case["id"]} | {mode} | {case["body"]["question"]}')
            print("仅预览安排，没有请求模型或写入报告。")
            return 0
        if not args.manifest:
            raise ValueError("真实运行需要 --manifest；可先使用 --dry-run 查看安排")
        conditions = verify_conditions(args.manifest, ROOT, args.case_file)
        if conditions["case_file_sha256"] != digest:
            raise ValueError("已读取题集与清单的摘要不一致")
        if conditions["working_tree_dirty"]:
            raise ValueError("请先提交代码并生成工作区干净的新清单，再运行配对比较")
        config = load_client_config()
        if config["max_retries"] != 0:
            raise ValueError("本轮协议不自动重试，需要max_retries=0")
    except (ValueError, OSError) as error:
        parser.error(f"比较前检查未通过：{error}")

    batch_id = uuid4().hex
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = ROOT / "reports" / f"report-comparison-dev-{stamp}-{batch_id[:8]}.jsonl"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.touch(exist_ok=False)
    total = len(schedule)
    print(f"将运行4题×2种方案×{args.repeats}轮，共{total}次任务；会请求真实模型，可能计费。不自动重试。")
    print("两种方案均直接调用应用函数，无需启动Uvicorn；此处不测HTTP接口。")
    print("条件清单：", conditions["manifest_id"])
    print("本地报告：", output)
    for index, (case, mode) in enumerate(schedule, 1):
        record = collect_comparison_attempt(case, mode, config)
        record.update(batch_id=batch_id, order_index=index, pair_index=(index + 1) // 2,
                      repeat_index=(index - 1) // (len(cases) * 2) + 1, repeat_count=args.repeats,
                      schedule_version="alternating-rounds-v1",
                      comparison_protocol="report-comparison-v1", condition_manifest=conditions,
                      case_file=str(args.case_file.resolve()), case_file_sha256=digest)
        save_attempt(output, record)
        print(f'{index}/{total} | 第{record["repeat_index"]}轮 | {case["id"]} | {mode} | {record["run_status"]} | '
              f'{record["model_call_count"]}次模型请求 | Token={record["total_tokens"]} | {record["elapsed_seconds"]}秒')
        if record["response"] is not None:
            print("回答：", record["response"]["answer"])
        if record["error_type"]:
            print("错误：", record["error_type"])
        print("请求ID：", record["request_id"])
        if record["run_status"] == "interrupted":
            print("已保存本次中断尝试，停止后续任务；不会自动续跑。")
            return 130
    print("采集结束，失败尝试也已保存；未计算通过率，答案和引用待复核。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
