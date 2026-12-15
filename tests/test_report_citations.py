"""引用出现检查的能力边界与报告规则接入。"""

from copy import deepcopy
import importlib.util
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from app.agent import loop, prompts, report_workflow

if importlib.util.find_spec("evals.check_report_citations"):
    from evals import check_report_citations as checker
else:
    checker = None


class ReportCitationTests(TestCase):
    def setUp(self):
        self.assertIsNotNone(checker, "需要实现已保存报告的引用检查")
        self.record = {"case_id": "Q03", "mode": "agent", "run_status": "completed",
                       "attempt_id": "a1", "request_id": "r1", "model_requests": [],
                       "response": {"answer": "实际成功率尚未统计。", "tool_results": [
                           {"evidence": [{"chunk_id": "sac_navigation.txt#1",
                                          "text": "实际成功率：尚未统计"}]}]}}

    def test_missing_citation_fails_even_when_tool_returned_reference(self):
        result = checker.check_citations(self.record)
        self.assertEqual(result["automatic_status"], "failed")
        self.assertEqual(result["missing_ids"], ["sac_navigation.txt#1"])
        self.assertEqual(result["task_status"], "pending")

    def test_correct_reference_only_passes_mechanical_check(self):
        self.record["response"]["answer"] += "依据sac_navigation.txt#1。"
        result = checker.check_citations(self.record)
        self.assertEqual(result["automatic_status"], "passed")
        self.assertEqual(result["task_status"], "pending")
        self.assertEqual(result["review_status"], "pending")

    def test_reference_prefix_and_tampered_expected_cannot_pass(self):
        self.record["response"]["answer"] += "（sac_navigation.txt#10）"
        self.record["expected"] = {"evidence_ids": []}
        result = checker.check_citations(self.record)
        self.assertEqual(result["automatic_status"], "failed")
        self.assertIn("sac_navigation.txt#1", result["missing_ids"])
        self.assertIn("sac_navigation.txt#10", result["unavailable_ids"])

    def test_missing_response_is_unverified_not_a_citation_failure(self):
        self.record.update(run_status="error", response=None)
        self.assertEqual(checker.check_citations(self.record)["automatic_status"], "needs_evidence")

    def test_q05_has_no_mandatory_reference_under_original_protocol(self):
        self.record["case_id"] = "Q05"
        self.record["response"]["answer"] = "资料未提供雷达型号。"
        result = checker.check_citations(self.record)
        self.assertEqual(result["automatic_status"], "not_required")
        self.assertEqual(result["task_status"], "pending")

    def test_direct_has_no_required_sources_but_cannot_invent_one(self):
        self.record["mode"] = "direct"
        self.record["response"] = {"answer": "未提供资料。", "tool_results": []}
        result = checker.check_citations(self.record)
        self.assertEqual(result["automatic_status"], "not_required")
        self.assertEqual(result["task_status"], "pending")
        self.record["response"]["answer"] = "见 sac_navigation.txt#1"
        self.assertEqual(checker.check_citations(self.record)["automatic_status"], "failed")

    def test_unknown_case_is_not_scored_as_q03(self):
        self.record["case_id"] = "OTHER"
        self.assertEqual(checker.check_citations(self.record)["automatic_status"], "unsupported")

    def test_synthetic_regressions_include_wrong_fact_and_swapped_citations(self):
        path = Path(__file__).resolve().parents[1] / "evals/citation-regression-v1.json"
        fixtures = json.loads(path.read_text(encoding="utf-8"))
        for example in fixtures["cases"]:
            with self.subTest(id=example["id"]):
                result = checker.check_citations(example["record"])
                self.assertEqual(result["automatic_status"], example["expected_mechanical_status"])
                self.assertEqual(result["task_status"], "pending")
        self.assertTrue(any(example.get("semantic_warning") for example in fixtures["cases"]))

    def test_cli_writes_new_file_and_preserves_source_bytes(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "run.jsonl"
            source.write_text(json.dumps(self.record, ensure_ascii=False)+"\n", encoding="utf-8")
            before = source.read_bytes()
            with patch("sys.stdout", new_callable=io.StringIO):
                self.assertEqual(checker.main([str(source)]), 0)
            self.assertEqual(source.read_bytes(), before)
            generated = list(source.parent.glob("run-citations-*.jsonl"))
            self.assertEqual(len(generated), 1)
            result = json.loads(generated[0].read_text(encoding="utf-8"))
            self.assertEqual(result["automatic_status"], "failed")
            self.assertEqual(len(result["source_sha256"]), 64)


class ReportPromptContractTests(TestCase):
    def test_agent_and_fixed_workflow_send_shared_citation_rule(self):
        rule = getattr(prompts, "REPORT_CITATION_RULES", None)
        self.assertIsInstance(rule, str, "需要明确的共享报告引用规则")
        requests = []
        def request(client, messages, tool_choice):
            requests.append(deepcopy(messages))
            return SimpleNamespace(content="请提供实验编号。", tool_calls=[])
        with patch.object(loop, "_request", side_effect=request):
            loop.ask_preview(None, "请查询实验报告。")
        self.assertIn(rule, requests[0][0]["content"])
        fixed_messages = report_workflow.build_report_messages("请查询实验报告。", {"evidence": []})
        self.assertIn(rule, fixed_messages[0]["content"])
        self.assertIn("尚未统计", rule)
