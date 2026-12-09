"""桌面 Agent 的只读工具与模型调用回归测试。"""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

try:
    import app.agent.loop as agent
    import app.tools.preview as tool
except ModuleNotFoundError as error:
    if error.name not in {"app.agent.loop", "app.tools.preview"}:
        raise
    agent = tool = None


class AgentPreviewTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(agent, "需要实现桌面 Agent 预览入口")
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.directory = Path(fixture.name)
        (self.directory / "个人资料.pdf").write_text("私有内容", encoding="utf-8")
        (self.directory / "照片.JPG").write_bytes(b"sample")
        demo = patch.object(tool, "DEMO_DIR", self.directory)
        demo.start()
        self.addCleanup(demo.stop)

    def test_preview_returns_counts_and_leaves_files_untouched(self):
        self.assertEqual(tool.preview_demo(), {
            "planned": 2,
            "conflicts": 0,
            "skipped": 0,
            "categories": {"文档": 1, "图片": 1},
        })
        self.assertEqual(
            sorted(path.name for path in self.directory.iterdir()),
            ["个人资料.pdf", "照片.JPG"],
        )
        self.assertEqual((self.directory / "个人资料.pdf").read_text(encoding="utf-8"), "私有内容")
    def test_tool_rejects_unknown_names_and_directory_arguments(self):
        cases = [
            ("move_files", "{}", "未知工具"),
            ("preview_demo", '{"directory": "../"}', "preview_demo 只接受空对象 {}"),
            ("preview_demo", "[]", "preview_demo 只接受空对象 {}"),
            ("preview_demo", "{", "工具参数必须是有效 JSON"),
        ]
        for name, arguments, expected_error in cases:
            with self.subTest(name=name, arguments=arguments):
                call = SimpleNamespace(function=SimpleNamespace(name=name, arguments=arguments))
                with patch.object(agent, "preview_demo") as preview:
                    result = agent.execute_tool(call)
                    preview.assert_not_called()
                self.assertEqual(result.get("error"), expected_error)

    def test_valid_preview_calls_tool_once(self):
        function = SimpleNamespace(name="preview_demo", arguments="{}")
        call = SimpleNamespace(function=function)
        expected = {"planned": 3, "conflicts": 0, "skipped": 0, "categories": {"图片": 3}}
        with patch.object(agent, "preview_demo", return_value=expected) as preview:
            result = agent.execute_tool(call)

        preview.assert_called_once_with()
        self.assertEqual(result, expected)

    def test_model_receives_counts_and_matching_tool_call_id(self):
        arguments = "{}"
        function = SimpleNamespace(name="preview_demo", arguments=arguments)
        call = SimpleNamespace(id="preview-1", function=function)
        message = SimpleNamespace(
            tool_calls=[call],
            model_dump=lambda **_: {
                "role": "assistant",
                "tool_calls": [{
                    "id": call.id, "type": "function", "function": vars(function),
                }],
            },
        )
        replies = iter([
            message,
            SimpleNamespace(tool_calls=[], content="有两项可整理。"),
        ])
        requests = []

        def create(**kwargs):
            requests.append(deepcopy(kwargs))
            reply = next(replies)
            finish_reason = "tool_calls" if reply.tool_calls else "stop"
            return SimpleNamespace(
                model="qwen-plus",
                choices=[SimpleNamespace(
                    message=reply,
                    finish_reason=finish_reason,
                )],
                usage=SimpleNamespace(
                    prompt_tokens=10,
                    completion_tokens=5,
                    total_tokens=15,
                ),
            )

        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        logs = []
        with patch.object(agent, "save_request_log", side_effect=logs.append):
            answer, results = agent.ask_preview(client, "预览有哪些文件类别？")

        self.assertEqual(len(logs), 2)
        self.assertEqual([row["finish_reason"] for row in logs], ["tool_calls", "stop"])
        self.assertEqual([row["total_tokens"] for row in logs], [15, 15])
        self.assertEqual(answer, "有两项可整理。")
        self.assertEqual(results, [tool.preview_demo()])
        self.assertEqual([request["tool_choice"] for request in requests], ["auto", "auto"])
        self.assertEqual(requests[0]["tools"][0]["function"]["name"], "preview_demo")
        tool_message = requests[1]["messages"][-1]
        self.assertEqual(tool_message["tool_call_id"], call.id)
        self.assertEqual(tool_message["role"], "tool")
        self.assertEqual(json.loads(tool_message["content"]), tool.preview_demo())
        self.assertNotIn("个人资料.pdf", tool_message["content"])
        self.assertNotIn("私有内容", tool_message["content"])
