"""验证纯模型与混合评判来自同一次请求，旧报告可以离线复算。"""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from evals import hybrid_citations as hybrid, judge_citations as judge


class HybridCitationTests(TestCase):
    def examples(self):
        for name, data, mechanical in judge.load_examples(judge.LABELS, True):
            fact = name != "CIT04"
            citation = name in ("CIT01", "CIT02")
            yield {"id": name, "rubric_version": "citation-judge-v1", "status": "ok",
                   "attempt_id": "attempt-" + name, "mechanical_status": mechanical,
                   "input": data, "score": 2 if citation else int(fact), "agrees": name != "CIT01",
                   "verdict": {"fact_supported": fact, "citation_supported": citation,
                               "reason": "测试用评判理由"}}

    def test_both_conditions_are_necessary(self):
        for status, model, expected in [("failed", True, False), ("failed", False, False),
                                         ("passed", False, False), ("passed", True, True)]:
            row = next(self.examples())
            row["verdict"]["citation_supported"] = model
            row["mechanical_status"] = status
            result = hybrid.combine(row)
            self.assertIs(result["citation_supported"], expected)
            self.assertEqual(result["score"], 2 if expected else 1)

    def test_labels_do_not_decide_scores_or_override_fact_errors(self):
        row = list(self.examples())[-1]
        row["expected"] = {"fact_supported": True, "citation_supported": True}
        self.assertEqual(hybrid.combine(row)["score"], 0)
        row["verdict"]["fact_supported"] = True
        self.assertEqual(hybrid.combine(row)["score"], 1)
        self.assertFalse(hybrid.combine(row)["agrees"])

    def test_missing_evidence_or_failed_evaluation_stays_unscored(self):
        row = next(self.examples())
        for changes in ({"mechanical_status": "needs_evidence"}, {"mechanical_status": "not_required"},
                        {"status": "api_error", "verdict": None}, {"status": "invalid_output"}):
            result = hybrid.combine({**row, **changes})
            self.assertIsNone(result["score"])
            self.assertIsNone(result["agrees"])

    def test_replay_is_offline_and_preserves_originals(self):
        with TemporaryDirectory() as folder, patch.object(judge, "OpenAI") as client, \
             patch.object(judge, "load_client_config") as config, redirect_stdout(StringIO()) as out:
            source = Path(folder) / "source.jsonl"
            rows = list(self.examples())
            rows.append(dict(rows[0], status="api_error", attempt_id="bad", verdict=None,
                             score=None, agrees=None))
            source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            before = source.read_bytes()
            for _ in range(2):
                self.assertEqual(hybrid.main([str(source)]), 0)
            self.assertEqual(source.read_bytes(), before)
            client.assert_not_called()
            config.assert_not_called()
            files = list(Path(folder).glob("*-hybrid-*.jsonl"))
            self.assertEqual(len(files), 2)
            results = [json.loads(line) for line in files[0].read_text(encoding="utf-8").splitlines()]
            self.assertEqual([r["hybrid"]["score"] for r in results], [1, 2, 1, 0, None])
            for row, result in zip(rows, results, strict=True):
                self.assertEqual(result["source_sha256"], sha256(before).hexdigest())
                for key, value in row.items():
                    self.assertEqual(value, result[key])
            self.assertIn("3/4", out.getvalue())
            self.assertIn("4/4", out.getvalue())
            self.assertIn("4/5", out.getvalue())

    def test_wrong_report_or_invalid_verdict_creates_no_report(self):
        with TemporaryDirectory() as folder, redirect_stderr(StringIO()):
            source = Path(folder) / "wrong.jsonl"
            row = next(self.examples())
            row["verdict"]["citation_supported"] = "false"
            for text in ("", "{}", '{"case_id":"Q03"}', json.dumps(row)):
                source.write_text(text, encoding="utf-8")
                with self.assertRaises(SystemExit):
                    hybrid.main([str(source)])
            self.assertEqual(list(Path(folder).iterdir()), [source])

    def test_changed_mechanical_status_is_rejected(self):
        row = next(self.examples())
        row["mechanical_status"] = "passed"
        with self.assertRaises(ValueError):
            hybrid.replay(row)
