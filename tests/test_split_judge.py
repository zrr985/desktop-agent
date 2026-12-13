"""以预置双证据样例和模拟模型响应检查评分拆分，全程不联网。"""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, get_ident
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import httpx
from openai import APIConnectionError

from evals import hybrid_citations as hybrid, judge_citations as judge
from evals import split_judge as split


def reply(key, value):
    text = json.dumps({key: value, "reason": "独立判断"})
    choice = SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=text))
    return SimpleNamespace(choices=[choice], usage=SimpleNamespace(total_tokens=13))


class SplitJudgeTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.report = self.root / "old.jsonl"
        self.rows = []
        self.responses = []
        for name, data, status in judge.load_holdout(True):
            fact, citation = hybrid.labels_for(name)
            self.rows.append(dict(id=name, input=data, dataset=hybrid.HOLDOUT, model=judge.MODEL_NAME,
                mechanical_status=status, dataset_sha256=hybrid.holdout_cases()[1],
                rubric_version="citation-judge-v1", attempt_id="old-" + name,
                status="ok", total_tokens=20, elapsed_seconds=1.5, score=hybrid.score(fact, citation),
                agrees=True, verdict=dict(fact_supported=fact, citation_supported=citation, reason="旧判断")))
            self.responses.extend([reply("fact_supported", fact), reply("citation_supported", citation)])
        self.save()

    def save(self):
        self.report.write_text("\n".join(map(json.dumps, self.rows)), encoding="utf-8")

    def batch(self, *args, expected_calls=8):
        before = self.report.read_bytes()
        existing = set(self.root.iterdir())
        with patch.object(split, "OpenAI") as client, \
             patch.object(split, "load_client_config", return_value={"max_retries": 0}), \
             redirect_stdout(StringIO()) as out:
            create = client.return_value.__enter__.return_value.chat.completions.create
            create.side_effect = self.responses
            code = split.main([str(self.report), "--run", *args])
            self.assertEqual(create.call_count, expected_calls)
        self.assertEqual(before, self.report.read_bytes())
        file, = set(self.root.glob("*-split-*.jsonl")) - existing
        rows = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
        return code, create.call_args_list, rows, out.getvalue()

    def test_preview_never_creates_client_or_output(self):
        with patch.object(split, "load_client_config") as cfg, patch.object(split, "OpenAI") as client, \
             redirect_stdout(StringIO()) as out:
            self.assertEqual(split.main([str(self.report)]), 0)
        cfg.assert_not_called()
        client.assert_not_called()
        self.assertIn("JH02", out.getvalue())
        self.assertEqual(list(self.root.iterdir()), [self.report])

    def test_branches_do_not_share_citations_labels_or_previous_verdict(self):
        code, calls, rows, output = self.batch()
        self.assertEqual(code, 0)
        inputs = []
        for call in calls:
            system, user = call.kwargs["messages"]
            self.assertEqual(system["role"], "system")
            self.assertEqual(user["role"], "user")
            self.assertNotIn("旧判断", str(call))
            self.assertNotIn("独立判断", str(call))
            inputs.append(json.loads(user["content"]))
        self.assertEqual(inputs[0], inputs[2])
        self.assertEqual(inputs[2]["answer"], "目标是 86%，实际为 89%，已达标。")
        self.assertNotIn("chunk_id", str(inputs[2]))
        self.assertIn("复核后实际为 82%", inputs[4]["answer"])
        self.assertEqual(set(inputs[0]), {"question", "answer", "evidence", "reference_answer"})
        self.assertEqual(set(inputs[3]), {"question", "answer", "evidence"})
        self.assertEqual(inputs[3]["answer"], self.rows[1]["input"]["answer"])
        self.assertEqual(inputs[3]["evidence"], self.rows[1]["input"]["evidence"])
        self.assertEqual([r["score"] for r in rows], [2, 1, 0, 1])
        self.assertEqual(rows[0]["total_tokens"], 26)
        self.assertIn("4/4", output)
        self.assertIn("104", output)

    def test_failure_does_not_erase_the_other_branch_or_become_zero(self):
        self.responses[0] = APIConnectionError(request=httpx.Request("POST", "https://private.invalid"))
        self.responses[3] = reply("citation_supported", "false")
        code, _, rows, output = self.batch()
        self.assertNotEqual(code, 0)
        self.assertIsNone(rows[0]["total_tokens"])
        self.assertIsNone(rows[0]["score"])
        self.assertEqual(rows[0]["citation"]["status"], "ok")
        self.assertEqual(rows[1]["citation"]["status"], "invalid_output")
        self.assertIsNone(rows[1]["hybrid"]["agrees"])
        self.assertIn("2/4", output)
        self.assertNotIn("private.invalid", output + str(rows))

    def test_model_and_hybrid_disagreements_are_both_kept(self):
        self.responses[3] = reply("citation_supported", True)
        self.responses[7] = reply("citation_supported", True)
        _, _, rows, _ = self.batch()
        self.assertFalse(rows[1]["agrees"])
        self.assertFalse(rows[1]["hybrid"]["agrees"])
        self.assertFalse(rows[3]["agrees"])
        self.assertTrue(rows[3]["hybrid"]["agrees"])

    def test_mismatched_or_incomplete_source_rejected_before_charging(self):
        original = self.rows
        with patch.object(split, "load_client_config") as cfg, redirect_stderr(StringIO()):
            for rows in (original[:-1], [original[0]] * 4,
                         [{**original[0], "elapsed_seconds": None}, *original[1:]],
                         [{**original[0], "total_tokens": "unknown"}, *original[1:]],
                         [{**original[0], "dataset_sha256": "different"}, *original[1:]]):
                self.rows = rows
                self.save()
                with self.assertRaises(SystemExit):
                    split.main([str(self.report), "--run"])
        cfg.assert_not_called()

    def test_non_citation_parentheses_and_qualifiers_survive(self):
        self.assertEqual(split.strip_ids("复核后（剔除重复）78%（nav_092.md#2）。"),
                         "复核后（剔除重复）78%。")

    def test_concurrent_branches_overlap_without_mixing_cases(self):
        barrier = Barrier(2, timeout=3)
        seen = []

        def wait_for_peer(**kwargs):
            prompt = kwargs["messages"][0]["content"]
            seen.append((prompt, get_ident()))
            barrier.wait()
            if prompt == split.FACT:
                return reply("fact_supported", True)
            return reply("citation_supported", False)

        self.responses = wait_for_peer
        code, _, rows, _ = self.batch("--concurrent")
        self.assertEqual(code, 0)
        for i, row in enumerate(rows):
            pair = seen[i * 2:i * 2 + 2]
            self.assertEqual({p for p, _ in pair}, {split.FACT, split.CITATION})
            self.assertEqual(len({t for _, t in pair}), 2)
            self.assertEqual(row["execution_mode"], "concurrent")
            self.assertEqual(row["id"], self.rows[i]["id"])
            self.assertEqual(row["score"], 1)
            self.assertEqual(row["total_tokens"], 26)
            self.assertIn("start_offset_seconds", row["citation"])

    def test_one_concurrent_branch_error_preserves_peer_and_does_not_retry(self):
        def answer(**kwargs):
            if kwargs["messages"][0]["content"] == split.FACT:
                raise APIConnectionError(request=httpx.Request("POST", "https://private.invalid"))
            return reply("citation_supported", True)

        self.responses = answer
        code, _, rows, out = self.batch("--concurrent")
        self.assertNotEqual(code, 0)
        self.assertIn("0/4", out)
        for row in rows:
            self.assertEqual(row["fact"]["status"], "api_error")
            self.assertEqual(row["citation"]["status"], "ok")
            self.assertIsNone(row["total_tokens"])
            self.assertIsNone(row["score"])

    def save_legacy_split(self):
        _, _, first, _ = self.batch()
        for row in first:
            row.pop("execution_mode", None)
        self.report = next(self.root.glob("*-split-*.jsonl"))
        self.rows = first
        self.save()

    def test_old_sequential_split_is_a_free_baseline_with_identical_requests(self):
        self.save_legacy_split()
        with patch.object(split, "load_client_config") as config, redirect_stdout(StringIO()) as out:
            self.assertEqual(split.main([str(self.report), "--concurrent"]), 0)
        config.assert_not_called()
        self.assertIn("理想估算", out.getvalue())
        self.responses = lambda **kw: reply(
            "fact_supported" if kw["messages"][0]["content"] == split.FACT else "citation_supported", True)
        code, _, rows, output = self.batch("--concurrent")
        self.assertEqual(code, 0)
        self.assertIn("顺序拆分", output)
        self.assertIn("并发拆分", output)
        for old, row in zip(self.rows, rows, strict=True):
            self.assertEqual(row["baseline_attempt_id"], old["attempt_id"])
            for key in ("fact", "citation"):
                self.assertEqual(old[key]["input"], row[key]["input"])

    def test_wrong_mode_or_mismatched_branch_rejected_before_run(self):
        self.save_legacy_split()
        with patch.object(split, "load_client_config") as cfg, redirect_stderr(StringIO()):
            for mode in ("concurrent", "sequential"):
                self.rows[0]["execution_mode"] = mode
                if mode == "sequential":
                    self.rows[0]["fact"]["input"]["answer"] = "changed"
                self.save()
                with self.assertRaises(SystemExit):
                    split.main([str(self.report), "--concurrent", "--run"])
            cfg.assert_not_called()

    def save_concurrent(self):
        self.save_legacy_split()
        self.responses = lambda **kw: reply(
            "fact_supported" if kw["messages"][0]["content"] == split.FACT else "citation_supported", True)
        # 留下顺序记录作为并发报告内的嵌套基线。
        _, _, self.rows, _ = self.batch("--concurrent")
        self.report = next(self.root.glob("citation-split-concurrent-*.jsonl"))

    def test_cascade_preview_is_free_and_estimates_only_skipped_tokens(self):
        self.save_concurrent()
        before = list(self.root.iterdir())
        with patch.object(split, "load_client_config") as cfg, redirect_stdout(StringIO()) as out:
            self.assertEqual(split.main([str(self.report), "--cascade"]), 0)
        cfg.assert_not_called()
        self.assertEqual(before, list(self.root.iterdir()))
        self.assertIn("JH04", out.getvalue())
        self.assertIn("8 → 7", out.getvalue())
        self.assertIn("104 → 91", out.getvalue())

    def test_cascade_skips_only_failed_id_citation_and_keeps_raw_verdict_empty(self):
        self.save_concurrent()
        code, calls, rows, output = self.batch("--cascade", expected_calls=7)
        self.assertEqual(code, 0)
        prompts = [call.kwargs["messages"][0]["content"] for call in calls]
        self.assertEqual(prompts.count(split.FACT), 4)
        self.assertEqual(prompts.count(split.CITATION), 3)
        last = rows[-1]
        self.assertEqual(last["execution_mode"], "cascade")
        self.assertEqual(last["citation"]["status"], "skipped")
        self.assertIsNone(last["citation"]["verdict"])
        self.assertIsNone(last["score"])
        self.assertIsNone(last["agrees"])
        self.assertEqual(last["total_tokens"], 13)
        self.assertEqual(last["hybrid"]["score"], 1)
        self.assertFalse(last["hybrid"]["citation_supported"])
        self.assertTrue(last["hybrid"]["agrees"])
        self.assertIn("4/4", output)
        self.assertIn("3/4", output)

    def test_cascade_failed_id_does_not_guarantee_one_point(self):
        self.save_concurrent()
        self.responses = lambda **kw: reply(
            "fact_supported" if kw["messages"][0]["content"] == split.FACT else "citation_supported", False)
        _, _, rows, _ = self.batch("--cascade", expected_calls=7)
        self.assertEqual(rows[-1]["hybrid"]["score"], 0)
        self.assertFalse(rows[-1]["hybrid"]["agrees"])

    def test_cascade_does_not_score_a_failed_fact_call(self):
        self.save_concurrent()
        def respond(**kw):
            if kw["messages"][0]["content"] == split.FACT:
                raise APIConnectionError(request=httpx.Request("POST", "https://private.invalid"))
            return reply("citation_supported", True)
        self.responses = respond
        code, _, rows, output = self.batch("--cascade", expected_calls=7)
        self.assertNotEqual(code, 0)
        self.assertIsNone(rows[-1]["total_tokens"])
        self.assertIsNone(rows[-1]["hybrid"]["score"])
        self.assertEqual(rows[-1]["citation"]["status"], "skipped")
        self.assertIn("0/4", output)

    def test_cascade_rechecks_gate_before_charging(self):
        self.save_concurrent()
        self.rows[1]["mechanical_status"] = "failed"
        self.save()
        with patch.object(split, "load_client_config") as cfg, redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit):
                split.main([str(self.report), "--cascade", "--run"])
        cfg.assert_not_called()
