"""Web eval API. All external model calls in this file are stubbed."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import sleep
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.api.main import app


def attempt(mode="agent", status="completed", tokens=40):
    doc = {"chunk_id": "ppo_navigation.md#2", "text": "复核为 81%"}
    return dict(
        case_id="Q01",
        mode=mode,
        question="复核后？",
        run_status=status,
        expected={
            "answer": "81%",
            "evidence_ids": [doc["chunk_id"]],
            "tools": ["search_reports"],
        },
        response={
            "answer": "81% (ppo_navigation.md#2)",
            "tool_results": [{"evidence": [doc]}],
        },
        trace_status="complete",
        trace=[{"stage": "tool", "tool_name": "search_reports", "status": "success"}],
        model_requests=[{"input": "PRIVATE_VALUE"}],
        elapsed_seconds=1.5,
        model_call_count=2,
        total_tokens=tokens,
        error_type=None,
    )


class EvaluationCenterTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))

    def test_navigation(self):
        self.assertIn("评测中心", self.client.get("/").text)
        for asset in ("evaluations.js", "evaluations.css"):
            self.assertEqual(self.client.get("/" + asset).status_code, 200)

    def test_catalog(self):
        response = self.client.get("/api/evals")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["suites"][0]["id"], "evidence")
        self.assertIn("compare", data["suites"][1]["modes"])


class RunTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("app.api.evaluations.ROOT", self.dir))
        self.client = self.enterContext(TestClient(app))

    def start(self, suite="evidence", mode="offline", **extra):
        return self.client.post(
            "/api/evals", json={"suite": suite, "mode": mode, **extra}
        )

    def wait(self, key):
        for _ in range(150):
            resp = self.client.get("/api/evals/" + key)
            self.assertEqual(resp.status_code, 200, resp.text)
            data = resp.json()
            if data["state"] not in ("running", "stopping"):
                return data
            sleep(0.02)
        self.fail("job didn't finish")

    def test_real_offline_run(self):
        with patch(
            "app.api.evaluations.load_client_config", side_effect=AssertionError
        ):
            data = self.wait(self.start().json()["id"])
        self.assertEqual(data["state"], "done")
        self.assertEqual(data["summary"]["passed"], 4)
        self.assertEqual(data["summary"]["tokens"], 0)
        self.assertEqual(len(data["rows"][-1]["evidence"]), 2)
        self.assertEqual(
            self.client.get("/api/evals").json()["reports"][0]["id"], data["id"]
        )

    def test_disallow_invalid_cases_and_unconfirmed_paid_jobs(self):
        for response in (
            self.start(suite="wrong"),
            self.start(mode="compare"),
            self.start(cases=["Q01", "Q01"]),
            self.start(cases=["XXX"]),
            self.start(cases=[]),
            self.start("reports", "compare"),
            self.start(base_url="https://invalid.example"),
        ):
            self.assertEqual(response.status_code, 422)
        self.assertEqual(self.client.get("/api/evals/README.md").status_code, 404)
        self.assertEqual(
            self.client.post(
                "/api/evals",
                json={"suite": "evidence", "mode": "offline"},
                headers={"Origin": "https://external.invalid"},
            ).status_code,
            403,
        )

    def test_single_batch_and_stop(self):
        began, resume = Event(), Event()

        def fake(*args, **kwargs):
            began.set()
            resume.wait(3)
            return attempt()

        with (
            patch("app.api.evaluations.load_client_config", return_value={}),
            patch("evals.dashboard.collect_comparison_attempt", side_effect=fake),
        ):
            key = self.start("reports", "compare", confirm=True).json()["id"]
            self.assertTrue(began.wait(2))
            self.assertEqual(self.start().status_code, 409)
            self.assertEqual(
                self.client.post("/api/evals/" + key + "/stop").status_code, 200
            )
            resume.set()
            data = self.wait(key)
        self.assertEqual(data["state"], "stopped")
        self.assertEqual(len(data["rows"]), 1)
        self.assertEqual(data["planned"], 12)

    def test_historical_only_known_fields_and_separate_review(self):
        path = self.dir / "report-comparison-dev-20261215T115950Z-17409e49.jsonl"
        batch = [attempt(), attempt("fixed_report", "error", None)]
        raw = "".join(json.dumps(x) + "\n" for x in batch)
        path.write_text(raw, encoding="utf-8")
        (self.dir / "other.jsonl").write_text(raw, encoding="utf-8")
        reports = self.client.get("/api/evals").json()["reports"]
        self.assertEqual(len(reports), 1)
        key = reports[0]["id"]
        data = self.wait(key)
        self.assertNotIn("PRIVATE_VALUE", str(data))
        self.assertEqual(len(data["groups"]), 2)
        self.assertEqual(data["summary"]["pending"], 1)
        self.assertEqual(data["summary"]["errors"], 1)
        self.assertEqual(data["summary"]["unknown_tokens"], 1)
        result = self.client.post(
            "/api/evals/" + key + "/review",
            json={"index": 0, "fact": True, "citation": False},
        )
        self.assertEqual(result.status_code, 200)
        row = self.wait(key)["rows"][0]
        self.assertEqual(row["score"], 1)
        self.assertEqual(row["status"], "failed")
        self.assertEqual(path.read_text(encoding="utf-8"), raw)

    def test_cascade_separates_answer_and_agreement(self):
        from evals.blind_review import load_cases

        name = self.dir / "judge-v2-123456abcdef.jsonl"
        record = dict(
            id="H24",
            dataset_sha256=load_cases()[1],
            mechanical_status="failed",
            human={"fact_supported": True, "citation_supported": True},
            agrees=False,
            verdict={"fact_supported": True, "citation_supported": False},
            score=1,
            fact={"total_tokens": 66, "verdict": {"reason": "有依据"}},
            citation={"status": "skipped", "total_tokens": 0},
            model_call_count=1,
            elapsed_seconds=2,
        )
        name.write_text(json.dumps(record), encoding="utf8")
        data = self.wait(self.client.get("/api/evals").json()["reports"][0]["id"])
        self.assertEqual(data["summary"]["tokens"], 66)
        self.assertEqual(data["rows"][0]["score"], 1)
        self.assertFalse(data["rows"][0]["agrees"])
        self.assertEqual(data["rows"][0]["fact"], True)

    def test_selected_compare_and_approval(self):
        def fake(case, mode, config):
            row = attempt(mode)
            row["trace_status"] = "complete"
            if mode == "direct":
                row["response"] = {"answer": "无法判断", "tool_results": []}
                row["trace"] = []
            return row

        with (
            patch("app.api.evaluations.load_client_config", return_value={}),
            patch("evals.dashboard.collect_comparison_attempt", side_effect=fake),
        ):
            key = self.start("reports", "compare", cases=["Q01"], confirm=True).json()[
                "id"
            ]
            data = self.wait(key)
        self.assertEqual(set(data["groups"]), {"agent", "direct", "fixed_report"})
        self.assertEqual(data["summary"]["pending"], 3)
        self.assertEqual(data["summary"]["tokens"], 120)
        i = next(i for i, row in enumerate(data["rows"]) if row["mode"] == "agent")
        self.assertEqual(
            self.client.post(
                "/api/evals/" + key + "/review", json={"index": i, "fact": True}
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/evals/" + key + "/review",
                json={"index": i, "fact": True, "citation": True},
            ).status_code,
            200,
        )
        reviewed = self.wait(key)
        self.assertEqual(reviewed["summary"]["passed"], 1)
        self.assertEqual(reviewed["summary"]["pending"], 2)
        self.assertEqual(reviewed["groups"]["agent"]["citation"], [1, 1])

    def test_preview_details_and_incomplete_trace(self):
        from evals.dashboard import task_row, review

        raw = attempt()
        raw.update(case_id="P02", expected={"tools": ["preview_demo"]}, trace=[])
        raw.pop("trace_status")
        raw["response"] = {
            "answer": "1 个冲突",
            "tool_results": [{"conflicts": 1, "private": "secret"}],
        }
        row = task_row(raw)
        self.assertEqual(row["tool_data"], [{"conflicts": 1}])
        self.assertIsNone(row["tool_ok"])
        review(row, True, None)
        self.assertEqual(row["status"], "pending")
        raw.update(
            trace_status="complete",
            trace=[{"stage": "tool", "status": "success", "tool_name": "preview_demo"}],
        )
        raw["response"]["tool_results"].append({"conflicts": True})
        row = task_row(raw)
        review(row, True, None)
        self.assertEqual(row["status"], "failed")

    def test_cascade_uses_two_branches_and_skips_missing_reference(self):
        def branch(client, prompt, args, key, start):
            return {
                "status": "ok",
                "total_tokens": 10,
                "verdict": {key: True, "reason": "有依据"},
            }

        with (
            patch("app.api.evaluations.load_client_config", return_value={}),
            patch("app.api.evaluations.OpenAI"),
            patch(
                "evals.blind_review.judge.request_branch", side_effect=branch
            ) as backend,
        ):
            key = self.start(
                "judge", "cascade", cases=["H22", "H24"], confirm=True
            ).json()["id"]
            result = self.wait(key)
        self.assertEqual(backend.call_count, 3)
        self.assertEqual([r["score"] for r in result["rows"]], [2, 1])
        self.assertEqual(result["summary"]["tokens"], 30)
        self.assertEqual(result["summary"]["agreement"], [0, 0])
