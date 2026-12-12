"""固定报告流程：先真实检索，再用模拟 SDK 验证生成请求。"""

import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from app.agent import loop
from app.core import request_log

if importlib.util.find_spec("app.agent.report_workflow"):
    from app.agent import report_workflow as workflow
else:
    workflow = None


class ReportWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(workflow, "需要实现固定报告问答入口")
        self.create = Mock(return_value=SimpleNamespace(
            model="qwen-plus", usage=SimpleNamespace(
                prompt_tokens=100, completion_tokens=20, total_tokens=120),
            choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(
                content="目标88%，实际90%，已达标。", tool_calls=[]))]))
        self.client = SimpleNamespace(chat=SimpleNamespace(
            completions=SimpleNamespace(create=self.create)))
        self.logs = []
        for module in (workflow, loop):
            patcher = patch.object(module, "save_request_log", side_effect=self.logs.append)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_retrieves_both_metrics_before_one_generation_without_tools(self):
        question = "NAV-071 达到了实验设置里的目标吗？比较目标值和实际值。"
        answer, results = workflow.ask_report(self.client, question)
        self.assertIn("已达标", answer)
        self.assertEqual({row["chunk_id"] for row in results[0]["evidence"]},
                         {"nav_071_report.md#1", "nav_071_report.md#2"})
        self.create.assert_called_once()
        sent = self.create.call_args.kwargs
        self.assertNotIn("tools", sent)
        self.assertNotIn("tool_choice", sent)
        self.assertEqual(sent["extra_body"], {"enable_thinking": False})
        payload = json.loads(sent["messages"][1]["content"])
        self.assertEqual(payload["question"], question)
        self.assertEqual(payload["evidence"], results[0]["evidence"])
        self.assertEqual([row["stage"] for row in self.logs], ["retrieval", "model"])
        self.assertEqual(self.logs[0]["source"], "program")
        self.assertNotIn("tool_call_id", self.logs[0])
        self.assertEqual(self.logs[1]["total_tokens"], 120)

    def test_blank_question_never_retrieves_or_requests_model(self):
        with patch.object(workflow, "search_reports") as search:
            with self.assertRaises(ValueError):
                workflow.ask_report(self.client, "   ")
        search.assert_not_called()
        self.create.assert_not_called()

    def test_read_failure_never_requests_model(self):
        with patch.object(workflow, "search_reports", side_effect=OSError("read failed")):
            with self.assertRaises(OSError):
                workflow.ask_report(self.client, "NAV-048 的目标成功率是多少？")
        self.create.assert_not_called()
        self.assertEqual(self.logs[0]["stage"], "retrieval")
        self.assertEqual(self.logs[0]["status"], "error")

    def test_missing_evidence_still_sends_original_question_and_empty_evidence(self):
        with patch.object(workflow, "search_reports", return_value={"evidence": []}):
            workflow.ask_report(self.client, "NAV-999 的实际成功率是多少？")
        payload = json.loads(self.create.call_args.kwargs["messages"][1]["content"])
        self.assertEqual(payload["evidence"], [])
        self.assertIn("资料未提供", self.create.call_args.kwargs["messages"][0]["content"])

    def test_empty_choices_are_logged_and_rejected(self):
        self.create.return_value.choices = []
        with self.assertRaises(ValueError):
            workflow.ask_report(self.client, "NAV-048 的目标成功率是多少？")
        self.assertEqual(self.logs[-1]["stage"], "model")
        self.assertEqual(self.logs[-1]["status"], "error")
        self.create.assert_called_once()

    def test_empty_answer_is_rejected(self):
        self.create.return_value.choices[0].message.content = "  "
        with self.assertRaises(ValueError):
            workflow.ask_report(self.client, "NAV-048 的目标成功率是多少？")
        self.create.assert_called_once()

    def test_model_timeout_is_logged_without_application_retry(self):
        import httpx
        from openai import APITimeoutError
        self.create.side_effect = APITimeoutError(request=httpx.Request("POST", "https://example.invalid"))
        with self.assertRaises(APITimeoutError):
            workflow.ask_report(self.client, "NAV-048 的目标成功率是多少？")
        self.create.assert_called_once()
        self.assertEqual(self.logs[-1]["status"], "error")
        self.assertEqual(self.logs[-1]["error_type"], "APITimeoutError")

    def test_unexpected_tool_call_is_never_executed(self):
        self.create.return_value.choices[0].message.tool_calls = [SimpleNamespace(id="unexpected")]
        with patch.object(loop, "execute_tool") as execute:
            with self.assertRaises(ValueError):
                workflow.ask_report(self.client, "NAV-048 的目标成功率是多少？")
        execute.assert_not_called()
        self.create.assert_called_once()

    def test_cli_writes_correlated_trace_and_releases_context(self):
        import io
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "requests.jsonl"
            with patch.object(request_log, "LOG_PATH", path), \
                    patch.object(workflow, "save_request_log", request_log.save_request_log), \
                    patch.object(loop, "save_request_log", request_log.save_request_log), \
                    patch.object(workflow, "load_client_config", return_value={}), \
                    patch("openai.OpenAI") as factory, patch("sys.stdout", new_callable=io.StringIO):
                factory.return_value.__enter__.return_value = self.client
                self.assertEqual(workflow.main(["NAV-071 的目标成功率和实际成功率分别是多少？"]), 0)
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([row["stage"] for row in rows], ["received", "retrieval", "model", "finished"])
        self.assertEqual(len({row["request_id"] for row in rows}), 1)
        self.assertEqual(rows[-1]["status"], "success")
        self.assertNotIn("http_status", rows[-1])
        self.assertIsNone(request_log.current_request_id.get())


if __name__ == "__main__":
    unittest.main()
