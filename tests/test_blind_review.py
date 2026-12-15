"""只用临时目录和模拟数据验证标注与级联，不提前判新题。"""
import io
import json
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from evals import blind_review as review


class BlindReviewTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(review, "OUT", self.root))
        self.out = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))
        self.config = self.enterContext(patch.object(review, "load_client_config",
                                                    return_value={"max_retries": 0}))
        self.client = self.enterContext(patch.object(review, "OpenAI"))
        self.cases = self.root / "examples.json"
        self.enterContext(patch.object(review, "CASES", self.cases))
        self.examples = [{"id": f"H2{i}", "question": "模拟问题", "answer": "A（a.md#1）B（a.md#2）",
                          "reference_answer": "模拟参考答案",
                          "evidence": [{"chunk_id": f"a.md#{j}", "text": "模拟原文"} for j in (1, 2)]}
                         for i in range(1, 5)]
        self.examples[0]["answer"] = "A（a.md#1）B"
        self.cases.write_text(json.dumps(self.examples), encoding="utf8")

    def annotate(self):
        with patch("builtins.input", side_effect=["x", "10", "11", "10", "11"]):
            self.assertEqual(review.main(["--label"]), 0)
        return next(self.root.glob("human-*.json"))

    def test_offline_preview_and_labels_never_request_model_or_show_reference(self):
        review.main([])
        with patch("builtins.input", return_value="q"):
            review.main(["--label"])
        self.assertEqual(list(self.root.glob("human-*")), [])
        path = self.annotate()
        self.assertNotIn("模拟参考答案", self.out.getvalue())
        labels = json.loads(path.read_text(encoding="utf8"))["labels"]
        self.assertEqual(labels["H21"], {"fact_supported": True, "citation_supported": False})
        self.config.assert_not_called()
        self.client.assert_not_called()

    def test_stale_dataset_or_modified_labels_stop_before_requests(self):
        path = self.annotate()
        original = self.cases.read_bytes()
        self.cases.write_bytes(original + b" ")
        with self.assertRaises(SystemExit):
            review.main(["--run", str(path)])
        self.cases.write_bytes(original)
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(SystemExit):
            review.main(["--run", str(path)])
        self.config.assert_not_called()
        self.client.assert_not_called()

    def test_cascade_keeps_skip_separate_from_failed_request_and_hides_labels(self):
        path = self.annotate()

        def fake_request(client, prompt, data, key, start):
            fields = {"question", "answer", "evidence"}
            if key == "fact_supported":
                fields.add("reference_answer")
            self.assertEqual(set(data), fields)
            if key == "citation_supported":
                return {"status": "api_error", "verdict": None, "total_tokens": None}
            return {"status": "ok", "verdict": {key: True}, "total_tokens": 4}

        with patch.object(review.judge, "request_branch", side_effect=fake_request) as create:
            self.assertEqual(review.main(["--run", str(path)]), 1)
        self.assertEqual(create.call_count, 7)
        file = next(self.root.glob("judge-*.jsonl"))
        rows = [json.loads(s) for s in file.read_text(encoding="utf8").splitlines()]
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["citation"]["status"], "skipped")
        self.assertIs(rows[0]["agrees"], True)
        self.assertIsNone(rows[1]["score"])
        self.assertIsNone(rows[1]["agrees"])

    def test_successful_verdict_does_not_copy_human_labels(self):
        path = self.annotate()
        def response(client, prompt, data, key, start):
            return {"status": "ok", "verdict": {key: True}, "total_tokens": 3}
        with patch.object(review.judge, "request_branch", side_effect=response):
            self.assertEqual(review.main(["--run", str(path)]), 0)
        self.assertIn("两项均一致 3/4", self.out.getvalue())
