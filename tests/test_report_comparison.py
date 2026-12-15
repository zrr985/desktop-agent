"""报告问答方案用模拟 SDK 完成同条件采集。"""

import importlib.util
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import httpx
from openai import APITimeoutError
from openai.types.chat import ChatCompletion
from app.core import request_log

if importlib.util.find_spec("evals.compare_reports"):
    from evals import compare_reports as comparison
else:
    comparison = None


def reply(content=None, *, tool=False, usage=True):
    message = {"role": "assistant", "content": content}
    if tool:
        message["tool_calls"] = [{"id": "search-1", "type": "function", "function": {
            "name": "search_reports", "arguments": json.dumps({
                "question": "NAV-048 复核后的实际成功率是多少？"}, ensure_ascii=False)}}]
    return ChatCompletion.model_validate({
        "id": "response-1", "created": 0, "object": "chat.completion", "model": "qwen-plus",
        "choices": [{"index": 0, "finish_reason": "tool_calls" if tool else "stop", "message": message}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120} if usage else None})


class ReportComparisonTests(TestCase):
    def setUp(self):
        self.assertIsNotNone(comparison, "需要实现统一配对评测入口")
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.log = self.folder / "requests.jsonl"
        self.enterContext(patch.object(request_log, "LOG_PATH", self.log))
        self.case = {"id": "Q01", "endpoint": "POST /ask", "body": {
            "question": "NAV-048 复核后的实际成功率是多少？"}, "answer": "GOLD_NOT_MODEL_INPUT",
            "evidence_ids": ["ppo_navigation.md#2"], "split": "dev",
            "comparison_protocol": "report-comparison-v1"}
        self.create = Mock(return_value=reply("81%，见ppo_navigation.md#2"))
        self.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=self.create)))
        self.factory = Mock()
        self.factory.return_value.__enter__ = Mock(return_value=self.client)
        self.factory.return_value.__exit__ = Mock(return_value=False)
        self.config = {"api_key": "PRIVATE_KEY", "base_url": "https://private.example/v1",
                       "timeout": 20.0, "max_retries": 0}

    def collect(self, mode):
        return comparison.collect_comparison_attempt(
            self.case, mode, self.config, client_factory=self.factory, log_path=self.log)

    def test_schedule_is_predeclared_alternating_pairs(self):
        cases = [{"id": name} for name in ("Q01", "Q03", "Q05", "D05")]
        self.assertEqual([(case["id"], mode) for case, mode in comparison.make_schedule(cases)], [
            ("Q01", "fixed_report"), ("Q01", "agent"),
            ("Q03", "agent"), ("Q03", "fixed_report"),
            ("Q05", "fixed_report"), ("Q05", "agent"),
            ("D05", "agent"), ("D05", "fixed_report")])

    def test_second_repeat_reverses_order_for_every_case(self):
        cases = [{"id": name} for name in ("Q01", "Q03", "Q05", "D05")]
        schedule = comparison.make_schedule(cases, repeats=2)
        self.assertEqual(len(schedule), 16)
        first = [(case["id"], mode) for case, mode in schedule[:8]]
        second = [(case["id"], mode) for case, mode in schedule[8:]]
        for index in range(0, 8, 2):
            self.assertEqual(second[index:index+2], list(reversed(first[index:index+2])))

    def test_invalid_repeat_count_is_rejected_before_schedule(self):
        for count in (0, -1, 4, True, 1.5):
            with self.subTest(count=count), self.assertRaises(ValueError):
                comparison.make_schedule([self.case], repeats=count)

    def test_fixed_records_real_inputs_usage_and_trace_without_secrets_or_gold(self):
        record = self.collect("fixed_report")
        self.assertEqual(record["run_status"], "completed")
        self.assertEqual(record["transport"], "in_process")
        self.assertIsNone(record["http_status"])
        self.assertEqual(record["model_call_count"], 1)
        self.assertEqual(record["total_tokens"], 120)
        self.assertEqual(record["review_status"], "pending")
        sent = record["model_requests"][0]["input"]
        self.assertNotIn("tools", sent)
        self.assertNotIn("GOLD_NOT_MODEL_INPUT", json.dumps(sent))
        self.assertEqual(json.loads(sent["messages"][1]["content"])["question"], self.case["body"]["question"])
        self.assertIn("ppo_navigation.md#2", record["evidence_ids"])
        self.assertEqual([row["stage"] for row in record["trace"]], ["received", "retrieval", "model", "finished"])
        self.assertEqual({row["request_id"] for row in record["trace"]}, {record["request_id"]})
        serialized = json.dumps(record)
        self.assertNotIn("PRIVATE_KEY", serialized)
        self.assertNotIn("private.example", serialized)
        self.assertIsNone(request_log.current_request_id.get())

    def test_agent_records_two_separate_input_snapshots_and_actual_tool_result(self):
        self.create.side_effect = [reply(tool=True), reply("81%，见ppo_navigation.md#2")]
        record = self.collect("agent")
        self.assertEqual(record["model_call_count"], 2)
        self.assertEqual(record["total_tokens"], 240)
        inputs = [row["input"] for row in record["model_requests"]]
        self.assertEqual([len(row["messages"]) for row in inputs], [2, 4])
        self.assertEqual(inputs[0]["tool_choice"], "auto")
        self.assertEqual(inputs[1]["messages"][-1]["tool_call_id"], "search-1")
        self.assertEqual(json.loads(inputs[1]["messages"][-1]["content"]), record["response"]["tool_results"][0])
        self.assertEqual([row["stage"] for row in record["trace"]], ["received", "model", "tool", "model", "finished"])

    def test_timeout_stays_in_report_without_retry_and_preserves_partial_evidence(self):
        error = APITimeoutError(request=httpx.Request("POST", "https://private.example/v1"))
        self.create.side_effect = [reply(tool=True), error]
        token = request_log.current_request_id.set("outer-request")
        try:
            record = self.collect("agent")
            self.assertEqual(request_log.current_request_id.get(), "outer-request")
        finally:
            request_log.current_request_id.reset(token)
        self.assertEqual(record["run_status"], "error")
        self.assertEqual(record["error_type"], "APITimeoutError")
        self.assertEqual(self.create.call_count, 2)
        self.assertEqual(record["model_call_count"], 2)
        self.assertIsNone(record["total_tokens"])
        self.assertIsNone(record["response"])
        self.assertIn("ppo_navigation.md#2", record["evidence_ids"])
        self.assertEqual(record["trace_status"], "complete")

    def test_missing_usage_is_unknown_instead_of_zero(self):
        self.create.return_value = reply("资料未提供", usage=False)
        self.assertIsNone(self.collect("fixed_report")["total_tokens"])

    def test_completed_answer_is_not_automatically_a_quality_pass(self):
        self.create.return_value = reply("没有检索，随便回答一个数字。")
        record = self.collect("agent")
        self.assertEqual(record["run_status"], "completed")
        self.assertEqual(record["observed_results"], [])
        self.assertEqual(record["review_status"], "pending")
        self.assertNotIn("passed", record)

    def test_empty_choices_preserve_received_usage_but_fail_task(self):
        self.create.return_value = reply()
        self.create.return_value.choices = []
        record = self.collect("fixed_report")
        self.assertEqual(record["run_status"], "error")
        self.assertEqual(record["error_type"], "ValueError")
        self.assertEqual(record["total_tokens"], 120)
        self.assertEqual(record["model_call_count"], 1)

    def test_direct_only_sends_the_question_and_static_instructions(self):
        self.create.return_value = reply("没有足够信息。")
        with patch("app.agent.report_workflow.search_reports") as retrieve, \
                patch("app.agent.loop.execute_tool") as execute:
            row = self.collect("direct")
        retrieve.assert_not_called()
        execute.assert_not_called()
        self.create.assert_called_once()
        sent = self.create.call_args.kwargs
        self.assertEqual(set(sent), {"messages", "model", "extra_body"})
        self.assertEqual(sent["messages"], [
            {"role": "system", "content": comparison.DIRECT_SYSTEM_PROMPT},
            {"role": "user", "content": self.case["body"]["question"]}])
        for forbidden in ("GOLD_NOT_MODEL_INPUT", "ppo_navigation", "81%", "NAV-051", "search_reports"):
            self.assertNotIn(forbidden, json.dumps(sent, ensure_ascii=False))
        self.assertEqual(row["response"], {"answer": "没有足够信息。", "tool_results": []})
        self.assertEqual(row["evidence_ids"], [])
        self.assertEqual(row["model_call_count"], 1)
        self.assertEqual(row["total_tokens"], 120)
        self.assertEqual([r["stage"] for r in row["trace"]], ["received", "model", "finished"])

    def test_direct_rejects_tool_calls_empty_answers_and_timeout_without_retry(self):
        self.create.side_effect = [reply("不应执行", tool=True), reply("  "),
                                   APITimeoutError(request=httpx.Request("POST", "https://example.test"))]
        with patch("app.agent.loop.execute_tool") as execute:
            for expected in ("ValueError", "ValueError", "APITimeoutError"):
                row = self.collect("direct")
                self.assertEqual(row["error_type"], expected)
                self.assertEqual(row["run_status"], "error")
                self.assertIsNone(row["response"])
                self.assertEqual(row["model_call_count"], 1)
                self.assertEqual(row["observed_results"], [])
        execute.assert_not_called()
        self.assertEqual(self.create.call_count, 3)

    def test_three_way_dry_run_reports_budget_without_loading_config(self):
        with patch.object(comparison, "load_client_config") as config, \
                patch.object(comparison, "collect_comparison_attempt") as collect, \
                patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(comparison.main(["--dry-run", "--include-direct"]), 0)
        config.assert_not_called()
        collect.assert_not_called()
        self.assertEqual(output.getvalue().count("| NAV-"), 12)
        self.assertIn("最多 24 次模型请求", output.getvalue())

    def test_three_way_cli_rotates_modes_and_keeps_each_round_together(self):
        import hashlib
        conditions = {"manifest_id": "test", "working_tree_dirty": False,
                      "case_file_sha256": hashlib.sha256(comparison.CASE_FILE.read_bytes()).hexdigest()}
        original = comparison.collect_comparison_attempt

        def offline_attempt(case, mode, config):
            return original(case, mode, config, client_factory=self.factory, log_path=self.log)

        with patch.object(comparison, "ROOT", self.folder), \
                patch.object(comparison, "verify_conditions", return_value=conditions), \
                patch.object(comparison, "load_client_config", return_value=self.config), \
                patch.object(comparison, "collect_comparison_attempt", side_effect=offline_attempt), \
                patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(comparison.main(["--include-direct", "--manifest", "test.json", "--repeats", "2"]), 0)
        path = next((self.folder / "reports").glob("*.jsonl"))
        rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
        self.assertEqual(len(rows), 24)
        self.assertEqual(len({r["request_id"] for r in rows}), 24)
        for i in range(8):
            group = rows[i*3:i*3+3]
            self.assertEqual({r["group_index"] for r in group}, {i+1})
            self.assertEqual({r["case_id"] for r in group}, {comparison.CASE_IDS[i%4]})
            self.assertEqual({r["repeat_index"] for r in group}, {i//4+1})
            self.assertEqual({r["mode"] for r in group}, {"direct", "fixed_report", "agent"})
            self.assertEqual({r["comparison_protocol"] for r in group}, {"report-comparison-three-way-v1"})
            self.assertTrue(all("pair_index" not in r for r in group))
        self.assertEqual(len({rows[i]["mode"] for i in (0,3,6)}), 3)
        self.assertNotEqual(rows[0]["mode"], rows[12]["mode"])

    def test_unknown_mode_is_rejected_before_client_creation(self):
        with self.assertRaises(ValueError):
            self.collect("wrong")
        self.factory.assert_not_called()

    def test_logging_failure_remains_an_attempt_instead_of_losing_record(self):
        with patch.object(request_log, "save_request_log", side_effect=OSError("log unavailable")):
            record = self.collect("fixed_report")
        self.assertEqual(record["run_status"], "error")
        self.assertEqual(record["error_type"], "OSError")
        self.assertEqual(record["trace_status"], "unavailable")
        self.factory.assert_not_called()
        self.assertIsNone(request_log.current_request_id.get())

    def test_interrupt_is_recorded_with_unknown_usage(self):
        self.create.side_effect = KeyboardInterrupt()
        try:
            record = self.collect("fixed_report")
        except KeyboardInterrupt:
            self.fail("中断尝试需要返回可保存的记录")
        self.assertEqual(record["run_status"], "interrupted")
        self.assertEqual(record["model_call_count"], 1)
        self.assertIsNone(record["total_tokens"])
        self.assertEqual(record["trace"][-1]["status"], "interrupted")
        self.assertIsNone(request_log.current_request_id.get())

    def test_dry_run_does_not_load_config_or_call_model(self):
        with patch.object(comparison, "load_client_config") as config, \
                patch.object(comparison, "collect_comparison_attempt") as collect, \
                patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(comparison.main(["--dry-run"]), 0)
        config.assert_not_called()
        collect.assert_not_called()

    def test_repeated_dry_run_previews_sixteen_tasks_without_requests(self):
        with patch.object(comparison, "load_client_config") as config, \
                patch.object(comparison, "collect_comparison_attempt") as collect, \
                patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(comparison.main(["--dry-run", "--repeats", "2"]), 0)
        config.assert_not_called()
        collect.assert_not_called()
        self.assertEqual(output.getvalue().count("| NAV-"), 16)

    def test_repeated_cli_saves_sixteen_attempts_and_keeps_failures(self):
        import hashlib
        conditions = {"manifest_id": "test-manifest", "working_tree_dirty": False,
                      "case_file_sha256": hashlib.sha256(comparison.CASE_FILE.read_bytes()).hexdigest()}
        counter = iter(range(16))
        def fake_attempt(case, mode, *args, **kwargs):
            index = next(counter)
            return {"attempt_id": f'a{index}', "request_id": f'r{index}',
                    "case_id": case["id"], "mode": mode,
                    "run_status": "error" if index == 0 else "completed", "response": None,
                    "error_type": "APIConnectionError" if index == 0 else None,
                    "model_call_count": 1, "total_tokens": None if index == 0 else 120,
                    "elapsed_seconds": 1, "review_status": "pending"}
        with patch.object(comparison, "ROOT", self.folder), \
                patch.object(comparison, "verify_conditions", return_value=conditions), \
                patch.object(comparison, "load_client_config", return_value=self.config), \
                patch.object(comparison, "collect_comparison_attempt", side_effect=fake_attempt) as collect, \
                patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(comparison.main(["--manifest", "conditions.json", "--repeats", "2"]), 0)
        rows = [json.loads(line) for line in next((self.folder / "reports").glob("*.jsonl")).read_text(encoding="utf-8").splitlines()]
        self.assertEqual(collect.call_count, 16)
        self.assertEqual(len(rows), 16)
        self.assertEqual(len({row["attempt_id"] for row in rows}), 16)
        self.assertEqual([row["repeat_index"] for row in rows], [1]*8+[2]*8)
        self.assertTrue(all(row["repeat_count"] == 2 for row in rows))
        self.assertEqual([row["pair_index"] for row in rows], [value for value in range(1,9) for _ in range(2)])
        self.assertEqual(rows[0]["run_status"], "error")
        self.assertIsNone(rows[0]["total_tokens"])
        self.assertTrue(all(row["review_status"] == "pending" for row in rows))

    def test_stale_manifest_stops_before_config_or_any_attempt(self):
        with patch.object(comparison, "verify_conditions", side_effect=ValueError("stale")), \
                patch.object(comparison, "collect_comparison_attempt") as collect, \
                patch.object(comparison, "load_client_config") as config, \
                patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(SystemExit) as stopped:
            comparison.main(["--manifest", "stale.json"])
        self.assertEqual(stopped.exception.code, 2)
        config.assert_not_called()
        collect.assert_not_called()

    def test_dirty_version_stops_before_config_or_any_attempt(self):
        import hashlib
        conditions = {"working_tree_dirty": True, "case_file_sha256": hashlib.sha256(
            comparison.CASE_FILE.read_bytes()).hexdigest()}
        with patch.object(comparison, "verify_conditions", return_value=conditions), \
                patch.object(comparison, "collect_comparison_attempt") as collect, \
                patch.object(comparison, "load_client_config") as config, \
                patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(SystemExit) as stopped:
            comparison.main(["--manifest", "conditions.json"])
        self.assertEqual(stopped.exception.code, 2)
        config.assert_not_called()
        collect.assert_not_called()

    def test_cli_saves_all_eight_attempts_with_conditions_and_separate_ids(self):
        import hashlib
        digest = hashlib.sha256(comparison.CASE_FILE.read_bytes()).hexdigest()
        conditions = {"manifest_id": "test-manifest", "case_file_sha256": digest,
                      "working_tree_dirty": False, "local_conditions_match": True}
        def fake_attempt(case, mode, *args, **kwargs):
            return {"attempt_id": f'{case["id"]}-{mode}', "request_id": f'{case["id"]}-{mode}',
                    "case_id": case["id"], "mode": mode, "run_status": "error" if case["id"] == "Q03" else "completed",
                    "response": None, "error_type": None, "model_call_count": 1,
                    "total_tokens": 120, "elapsed_seconds": 1, "review_status": "pending"}
        with patch.object(comparison, "ROOT", self.folder), \
                patch.object(comparison, "verify_conditions", return_value=conditions), \
                patch.object(comparison, "load_client_config", return_value=self.config), \
                patch.object(comparison, "collect_comparison_attempt", side_effect=fake_attempt) as collect, \
                patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(comparison.main(["--manifest", "conditions.json"]), 0)
        rows = [json.loads(line) for line in next((self.folder / "reports").glob("*.jsonl")).read_text(encoding="utf-8").splitlines()]
        self.assertEqual(collect.call_count, 8)
        self.assertEqual(len(rows), 8)
        self.assertEqual(len({row["attempt_id"] for row in rows}), 8)
        self.assertEqual(len({row["batch_id"] for row in rows}), 1)
        self.assertEqual([row["order_index"] for row in rows], list(range(1, 9)))
        self.assertTrue(all(row["condition_manifest"] == conditions for row in rows))
        self.assertTrue(all(row["case_file_sha256"] == digest for row in rows))

    def test_cli_saves_interrupted_attempt_then_stops_later_tasks(self):
        import hashlib
        conditions = {"manifest_id": "test-manifest", "working_tree_dirty": False,
                      "case_file_sha256": hashlib.sha256(comparison.CASE_FILE.read_bytes()).hexdigest()}
        interrupted = {"run_status": "interrupted", "response": None, "error_type": "KeyboardInterrupt",
                       "request_id": "r1", "model_call_count": 1, "total_tokens": None, "elapsed_seconds": 1}
        with patch.object(comparison, "ROOT", self.folder), \
                patch.object(comparison, "verify_conditions", return_value=conditions), \
                patch.object(comparison, "load_client_config", return_value=self.config), \
                patch.object(comparison, "collect_comparison_attempt", return_value=interrupted) as collect, \
                patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(comparison.main(["--manifest", "conditions.json"]), 130)
        collect.assert_called_once()
        rows = next((self.folder / "reports").glob("*.jsonl")).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(rows), 1)
        self.assertEqual(json.loads(rows[0])["run_status"], "interrupted")
