"""四个构造回答的判分实验。测试不连接百炼。"""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import httpx
from openai import APIConnectionError

from evals import judge_citations as judge


def reply(fact=True, citation=True, *, content=None, finish="stop"):
    if content is None:
        content = json.dumps({"fact_supported": fact, "citation_supported": citation,
                              "reason": "对照原文得出判断。"})
    choice = SimpleNamespace(finish_reason=finish, message=SimpleNamespace(content=content))
    return SimpleNamespace(choices=[choice], usage=SimpleNamespace(total_tokens=123))


class JudgeCitationTests(TestCase):
    def test_default_preview_is_free_and_shows_all_four_cases(self):
        with patch.object(judge, "load_client_config") as config, \
             patch.object(judge, "OpenAI") as client, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(judge.main([]), 0)
        config.assert_not_called()
        client.assert_not_called()
        for name in ("CIT01", "CIT02", "CIT03", "CIT04"):
            self.assertIn(name, out.getvalue())
        self.assertNotIn("CIT05", out.getvalue())

    def run_batch(self, responses, *args):
        with TemporaryDirectory() as folder, patch.object(judge, "REPORTS", Path(folder)), \
             patch.object(judge, "load_client_config", return_value={"max_retries": 0}), \
             patch.object(judge, "OpenAI") as client, redirect_stdout(io.StringIO()) as out:
            create = client.return_value.__enter__.return_value.chat.completions.create
            create.side_effect = responses
            code = judge.main(["--run", *args])
            reports = list(Path(folder).glob("*.jsonl"))
            self.assertEqual(len(reports), 1)
            raw = reports[0].read_text(encoding="utf-8")
            rows = [json.loads(line) for line in raw.splitlines()]
            self.assertEqual(create.call_count, len(responses))
            return code, rows, create.call_args_list, out.getvalue()

    def test_abcd_does_not_send_grading_labels(self):
        code, rows, calls, _ = self.run_batch([reply(False, False)], "CIT04")
        self.assertEqual(code, 0)
        request = calls[0].kwargs
        self.assertEqual(request["response_format"], {"type": "json_object"})
        self.assertNotIn("tools", request)
        system, user = request["messages"]
        self.assertNotIn("CIT04", system["content"])
        data = json.loads(user["content"])
        self.assertEqual(set(data), {"question", "answer", "evidence", "reference_answer"})
        self.assertEqual(data["question"], "NAV-051 的实际成功率是多少？")
        self.assertIn("85%", data["answer"])
        self.assertEqual(data["reference_answer"], "尚未统计")
        self.assertEqual(set(data["evidence"][0]), {"text", "chunk_id"})
        self.assertEqual(rows[0]["total_tokens"], 123)

    def test_abc_omits_reference_answer(self):
        _, _, calls, _ = self.run_batch([reply()], "CIT02", "--without-reference")
        data = json.loads(calls[0].kwargs["messages"][1]["content"])
        self.assertEqual(set(data), {"question", "answer", "evidence"})

    def test_comparison_keeps_rules_and_judge_separate(self):
        code, rows, _, output = self.run_batch(
            [reply(True, False), reply(), reply(True, False), reply(False, False)])
        self.assertEqual(code, 0)
        self.assertEqual([r["mechanical_status"] for r in rows], ["failed", "passed", "failed", "passed"])
        self.assertEqual([r["score"] for r in rows], [1, 2, 1, 0])
        self.assertTrue(all(r["agrees"] for r in rows))
        self.assertIn("4/4", output)

    def test_disagreement_is_visible_and_not_overridden(self):
        _, rows, _, _ = self.run_batch([reply()], "CIT04")
        self.assertEqual(rows[0]["score"], 2)
        self.assertFalse(rows[0]["agrees"])

    def test_future_batches_include_hybrid_without_extra_requests(self):
        _, rows, _, _ = self.run_batch([reply()], "CIT01")
        self.assertEqual(rows[0]["score"], 2)
        self.assertFalse(rows[0]["agrees"])
        self.assertIn("hybrid", rows[0])
        self.assertEqual(rows[0]["hybrid"]["score"], 1)
        self.assertTrue(rows[0]["hybrid"]["agrees"])

    def test_unavailable_rule_is_excluded_from_paired_counts(self):
        with patch.object(judge, "check_citations", return_value={"automatic_status": "needs_evidence"}):
            _, rows, _, output = self.run_batch([reply()], "CIT02")
        self.assertIsNone(rows[0]["hybrid"]["score"])
        self.assertIn("有效对照 0/1", output)
        self.assertNotIn("混合评判 0/1", output)

    def test_invalid_output_is_not_a_zero_score(self):
        for value in ("bad", "[]", "{}", '{"fact_supported":1,"citation_supported":true,"reason":"ok"}',
                      '{"fact_supported":true,"citation_supported":false,"reason":" "}'):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    judge.parse_verdict(reply(content=value))

    def test_missing_or_truncated_completion(self):
        for response in (SimpleNamespace(choices=[]), reply(finish="length")):
            with self.assertRaises(ValueError):
                judge.parse_verdict(response)

    def test_failure_preserves_other_attempts_and_does_not_leak(self):
        failure = APIConnectionError(request=httpx.Request("POST", "https://private.invalid"))
        code, rows, _, output = self.run_batch([failure, reply(content="secret"), reply(), reply()])
        self.assertNotEqual(code, 0)
        self.assertEqual([r["status"] for r in rows], ["api_error", "invalid_output", "ok", "ok"])
        for row in rows[:2]:
            self.assertIsNone(row["score"])
            self.assertIsNone(row["agrees"])
        for secret in ("private.invalid", "secret"):
            self.assertNotIn(secret, output + json.dumps(rows))
