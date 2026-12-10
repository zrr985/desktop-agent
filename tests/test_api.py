import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import Mock
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from httpx2 import Request
from openai import APITimeoutError
from app.api.main import app


class ApiTests(unittest.TestCase):
    def test_home_serves_question_form(self):
        with TestClient(app) as client:
            response = client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn('name="question"', response.text)
        self.assertEqual(response.headers.get("X-Desktop-Agent"), "desktop-agent")

    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.log_path = Path(folder) / "requests.jsonl"
        self.enterContext(patch("app.core.request_log.LOG_PATH", self.log_path))

    def trace_for(self, response):
        request_id = response.headers["X-Request-ID"]
        records = [json.loads(line) for line in self.log_path.read_text(encoding="utf-8").splitlines()]
        return [row for row in records if row.get("request_id") == request_id]

    def test_concurrent_requests_keep_separate_traces(self):
        both_started = Barrier(2)

        def answer(client, question):
            both_started.wait(timeout=5)
            if question == "B":
                raise APITimeoutError(Request("POST", "https://example.invalid"))
            return question, []

        with (
            patch("app.api.main.load_client_config", return_value={}),
            patch("app.api.main.OpenAI"),
            patch("app.api.main.ask_preview", side_effect=answer),
            TestClient(app) as client,
            ThreadPoolExecutor(max_workers=2) as users,
        ):
            a, b = users.map(lambda q: client.post("/ask", json={"question": q}), ["A", "B"])
        self.assertNotEqual(a.headers["X-Request-ID"], b.headers["X-Request-ID"])
        for response, expected in [(a, 200), (b, 502)]:
            rows = self.trace_for(response)
            self.assertEqual([row["stage"] for row in rows], ["received", "finished"])
            self.assertEqual(rows[-1]["http_status"], expected)
            self.assertEqual(response.status_code, expected)

    def test_ask_returns_report_evidence(self):
        question = "NAV-048 复核后的实际成功率是多少？"
        call = Mock(id="report-1")
        call.function.name = "search_reports"
        call.function.arguments = json.dumps({"question": question})
        message = Mock(tool_calls=[call])
        message.model_dump.return_value = {
            "role": "assistant", "tool_calls": [{
                "id": call.id, "type": "function",
                "function": {"name": call.function.name, "arguments": call.function.arguments},
            }],
        }
        final = Mock(tool_calls=[], content="81%（ppo_navigation.md#2）")
        with (
            patch("app.api.main.load_client_config", return_value={}),
            patch("app.api.main.OpenAI"),
            patch("app.agent.loop._request", side_effect=[message, final]) as request,
            TestClient(app) as client,
        ):
            response = client.post("/ask", json={"question": question})
        self.assertEqual(response.status_code, 200)
        result = response.json()["tool_results"][0]
        self.assertIn("evidence", result)
        chunk = result["evidence"][0]
        self.assertEqual(chunk["chunk_id"], "ppo_navigation.md#2")
        self.assertIn("复核后更正为 81%", chunk["text"])
        tool_message = request.call_args.args[1][-1]
        self.assertEqual(tool_message["tool_call_id"], call.id)
        self.assertEqual(json.loads(tool_message["content"]), result)
        self.assertEqual(response.json()["answer"], final.content)
        self.assertEqual([row["stage"] for row in self.trace_for(response)], ["received", "tool", "finished"])

    def test_ask_returns_answer_and_tool_results(self):
        question = "样例目录有几个冲突？"
        answer = "样例目录有 1 个冲突。"
        results = [{"conflicts": 1}]
        config = {"api_key": "test-key", "base_url": "https://example.invalid/v1"}
        with (
            patch("app.api.main.load_client_config", return_value=config),
            patch("app.api.main.OpenAI") as model_client,
            patch("app.api.main.ask_preview", return_value=(answer, results)) as ask_agent,
            TestClient(app) as client,
        ):
            response = client.post("/ask", json={"question": question})

        ask_agent.assert_called_once_with(model_client.return_value.__enter__.return_value, question)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"answer": answer, "tool_results": results})

    def test_health(self):
        with TestClient(app) as client:
            response = client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_model_status_checks_config_without_model_or_secrets(self):
        with (
            patch("app.api.main.load_client_config", return_value={"api_key": "secret-example", "base_url": "https://example.invalid"}),
            patch("app.api.main.OpenAI") as model_client,
            TestClient(app) as client,
        ):
            response = client.get("/model-status")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["configured"])
        self.assertNotIn("secret-example", response.text)
        self.assertNotIn("example.invalid", response.text)
        model_client.assert_not_called()

    def test_model_status_missing_config_is_a_successful_status_query(self):
        with (
            patch("app.api.main.load_client_config", side_effect=ValueError("缺少 DASHSCOPE_API_KEY")),
            patch("app.api.main.OpenAI") as model_client,
            TestClient(app) as client,
        ):
            response = client.get("/model-status")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"configured": False, "message": "缺少 DASHSCOPE_API_KEY"})
        model_client.assert_not_called()

    def test_ask_model_timeout(self):
        config = {"api_key": "test-key", "base_url": "https://example.invalid/v1"}
        with (
            patch("app.api.main.load_client_config", return_value=config),
            patch("app.api.main.OpenAI") as model_client,
            patch("app.agent.loop.save_request_log") as save_log,
            patch("app.agent.loop.execute_tool") as execute_tool,
            TestClient(app) as client,
        ):
            sdk = model_client.return_value.__enter__.return_value
            create = sdk.chat.completions.create
            create.side_effect = APITimeoutError(Request("POST", config["base_url"] + "/chat/completions"))
            response = client.post("/ask", json={"question": "样例目录有几个冲突？"})

        create.assert_called_once()
        execute_tool.assert_not_called()
        save_log.assert_called_once()
        entry = save_log.call_args.args[0]
        self.assertEqual(entry["error_type"], "APITimeoutError")
        self.assertIsNone(entry["http_status"])
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json(), {"detail": "模型服务请求失败"})
        
    def test_ask_empty_choices(self):
        config = {"api_key": "test-key", "base_url": "https://example.invalid/v1"}
        with (
            patch("app.api.main.load_client_config", return_value=config),
            patch("app.api.main.OpenAI") as model_client,
            patch("app.agent.loop.save_request_log") as save_log,
            patch("app.agent.loop.execute_tool") as execute_tool,
            TestClient(app) as client,
        ):
            sdk = model_client.return_value.__enter__.return_value
            create = sdk.chat.completions.create
            create.return_value.choices = []
            response = client.post("/ask", json={"question": "样例目录有几个冲突？"})

        create.assert_called_once()
        execute_tool.assert_not_called()
        save_log.assert_called_once()
        entry = save_log.call_args.args[0]
        self.assertEqual(entry["error_type"], "ValueError")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json(), {"detail": "模型未返回可用回答"})

    def test_ask_requires_question(self):
        with TestClient(app) as client:
            response = client.post("/ask", json={})

        self.assertEqual(response.status_code, 422)
        detail = response.json()["detail"]
        self.assertEqual(detail[0]["loc"], ["body", "question"])
        self.assertEqual(self.trace_for(response)[-1]["http_status"], 422)

    def test_ask_rejects_blank_question(self):
        with (
            patch("app.api.main.load_client_config") as load_config,
            TestClient(app) as client,
        ):
            response = client.post("/ask", json={"question": "   "})

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json(), {"detail": "question 不能为空"})
        load_config.assert_not_called()

    def test_ask_missing_api_key(self):
        with patch.dict(os.environ, {"DASHSCOPE_API_KEY": ""}):
            with patch("app.api.main.OpenAI") as model_client:
                with TestClient(app) as client:
                    response = client.post("/ask", json={"question": "样例目录有几个冲突？"})

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "缺少 DASHSCOPE_API_KEY"})
        model_client.assert_not_called()
