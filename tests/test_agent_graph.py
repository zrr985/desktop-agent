from copy import deepcopy
from importlib.util import find_spec
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.agent import loop


@unittest.skipUnless(find_spec("langgraph"), "需要可选依赖 langgraph")
class AgentGraphTests(unittest.TestCase):
    def setUp(self):
        from app.agent.graph import ask_preview_graph

        self.ask_graph = ask_preview_graph

    @staticmethod
    def tool_request(*call_ids, name="preview_demo", arguments="{}"):
        calls = [
            SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=arguments))
            for call_id in call_ids
        ]
        return SimpleNamespace(
            tool_calls=calls,
            content=None,
            model_dump=lambda **_: {
                "role": "assistant",
                "tool_calls": [
                    {"id": call.id, "type": "function", "function": vars(call.function)}
                    for call in calls
                ],
            },
        )

    def run_with_replies(self, ask, replies, *, question="样例目录有几个冲突？", tool_result=None):
        pending = iter(replies)
        requests = []

        def request(client, messages, tool_choice):
            requests.append((tool_choice, deepcopy(messages)))
            return next(pending)

        result = {"conflicts": 1} if tool_result is None else tool_result
        with (
            patch.object(loop, "_request", side_effect=request),
            patch.object(loop, "execute_tool", return_value=result) as execute,
        ):
            answer, results = ask(None, question)
        return answer, results, requests, execute.call_count

    def test_one_tool_call_matches_native_loop(self):
        replies = [self.tool_request("preview-1"), SimpleNamespace(tool_calls=[], content="有 1 个冲突。")]
        graph_result = self.run_with_replies(self.ask_graph, replies)
        self.assertEqual(graph_result, self.run_with_replies(loop.ask_preview, replies))

    def test_plain_answer_ends_without_tool(self):
        replies = [SimpleNamespace(tool_calls=[], content="这是桌面文件预览助手。")]
        answer, results, requests, tool_count = self.run_with_replies(self.ask_graph, replies)
        self.assertEqual(answer, replies[0].content)
        self.assertEqual(results, [])
        self.assertEqual([choice for choice, _ in requests], ["auto"])
        self.assertEqual(tool_count, 0)

    def test_clarification_ends_this_turn_without_running_tool(self):
        reply = SimpleNamespace(tool_calls=[], content="请提供文档编号。")
        answer, results, requests, tool_count = self.run_with_replies(
            self.ask_graph, [reply], question="请查这份样例文档的大小。",
        )
        self.assertEqual(answer, reply.content)
        self.assertEqual(results, [])
        self.assertEqual(len(requests), 1)
        self.assertEqual(tool_count, 0)

    def test_invalid_tool_arguments_route_to_tool_free_final_request(self):
        request = self.tool_request("document-1", name="get_demo_document_info")
        failure = loop.execute_tool(request.tool_calls[0])
        self.assertIn("error", failure)
        reply = SimpleNamespace(tool_calls=[], content="请提供文档编号。")
        answer, results, requests, tool_count = self.run_with_replies(
            self.ask_graph, [request, reply], tool_result=failure,
        )
        self.assertEqual(answer, reply.content)
        self.assertEqual([choice for choice, _ in requests], ["auto", "none"])
        self.assertEqual(results, [failure])
        self.assertEqual(tool_count, 1)
        tool_message = requests[-1][1][-1]
        self.assertEqual(tool_message["tool_call_id"], "document-1")
        self.assertEqual(json.loads(tool_message["content"]), failure)

    def test_document_not_found_keeps_normal_tool_route(self):
        request = self.tool_request(
            "document-1", name="get_demo_document_info", arguments='{"document_id": "DOC-999"}',
        )
        not_found = loop.execute_tool(request.tool_calls[0])
        self.assertFalse(not_found["found"])
        reply = SimpleNamespace(tool_calls=[], content="没有找到 DOC-999。")
        _, results, requests, _ = self.run_with_replies(
            self.ask_graph, [request, reply], tool_result=not_found,
        )
        self.assertEqual([choice for choice, _ in requests], ["auto", "auto"])
        self.assertEqual(results, [not_found])

    def test_trace_observes_error_path_and_executes_each_step_once(self):
        request = self.tool_request("document-1", name="get_demo_document_info")
        failure = loop.execute_tool(request.tool_calls[0])
        reply = SimpleNamespace(tool_calls=[], content="请提供文档编号。")
        traces = []

        def ask_with_trace(client, question):
            return self.ask_graph(client, question, trace=traces.append)

        answer, results, requests, tool_count = self.run_with_replies(
            ask_with_trace, [request, reply], tool_result=failure,
        )
        self.assertEqual(answer, reply.content)
        self.assertEqual(results, [failure])
        self.assertEqual([choice for choice, _ in requests], ["auto", "none"])
        self.assertEqual(tool_count, 1)
        nodes = [line.split()[2] for line in traces if line.startswith("[轨迹]")]
        self.assertEqual(nodes, ["model", "tools", "tool_error"])
        self.assertTrue(any("messages=4" in line and "batch_has_error=True" in line for line in traces))
        self.assertNotIn(failure["error"], "\n".join(traces))

    def test_limit_counts_batches_and_disables_tools_in_final_request(self):
        replies = [self.tool_request(f"{batch}-a", f"{batch}-b") for batch in range(loop.MAX_TOOL_BATCHES)]
        replies.append(SimpleNamespace(tool_calls=[], content="预览完成。"))
        answer, results, requests, tool_count = self.run_with_replies(self.ask_graph, replies)
        self.assertEqual(answer, replies[-1].content)
        self.assertEqual([choice for choice, _ in requests], ["auto"] * loop.MAX_TOOL_BATCHES + ["none"])
        self.assertEqual(len(results), tool_count)
        self.assertEqual(tool_count, 2 * loop.MAX_TOOL_BATCHES)
