import unittest

from app.rag.decomposition_eval import split_comparison_query
from app.tools.reports import search_reports


class QueryDecompositionTests(unittest.TestCase):
    def test_metric_aliases_trigger_comparison_without_fixed_experiment_id(self):
        questions = [
            'NAV-071 这轮表现有没有跨过预先设定的达标线？请把计划值和实测值放在一起说明。',
            'NAV-092 的计划值与实测值分别是多少？',
        ]
        for question, experiment_id in zip(questions, ['NAV-071', 'NAV-092']):
            with self.subTest(question=question):
                self.assertEqual(split_comparison_query(question),
                                 [f'{experiment_id} 目标成功率', f'{experiment_id} 实际成功率'])

    def test_report_tool_recovers_both_evidence_chunks_for_re02(self):
        question = 'NAV-071 这轮表现有没有跨过预先设定的达标线？请把计划值和实测值放在一起说明。'
        evidence = search_reports(question)['evidence']
        self.assertEqual([chunk['chunk_id'] for chunk in evidence],
                         ['nav_071_report.md#1', 'nav_071_report.md#2'])
        self.assertIn('88%', evidence[0]['text'])
        self.assertIn('90%', evidence[1]['text'])

    def test_aliases_preserve_single_metric_and_time_qualifier_requests(self):
        questions = [
            'NAV-071 的计划值我已经知道了，只告诉我实测值。',
            'NAV-071 的实测值先不看，只查计划值。',
            'NAV-048 最初登记的实测值是多少？',
            'NAV-048 复核后的实测值是多少？',
            'NAV-071 和 NAV-072 的计划值与实测值各是多少？',
        ]
        for question in questions:
            with self.subTest(question=question):
                self.assertEqual(split_comparison_query(question), [])

    def test_report_tool_returns_target_and_actual_evidence(self):
        evidence = search_reports("NAV-071 达到了实验设置里的目标吗？比较目标值和实际值。")["evidence"]
        self.assertEqual([chunk["chunk_id"] for chunk in evidence],
                         ["nav_071_report.md#1", "nav_071_report.md#2"])
        self.assertIn("88%", evidence[0]["text"])
        self.assertIn("90%", evidence[1]["text"])

    def test_report_tool_merges_metrics_from_the_same_chunk(self):
        evidence = search_reports("NAV-051 的目标值和实际值分别是什么？")["evidence"]
        self.assertEqual([chunk["chunk_id"] for chunk in evidence], ["sac_navigation.txt#1"])

    def test_comparisons_retrieve_both_metrics(self):
        questions = [
            "nav-090 这一轮离原定的达标线还差多少个百分点？",
            "NAV-090 以复核值为准，这轮是否达到计划标准？两项数字都列出来。",
            "NAV-090 原本要达到的比例和最后确认的比例分别是多少？",
            "NAV-090 只告诉我目标值和实际值。",
        ]
        for question in questions:
            with self.subTest(question=question):
                self.assertEqual(
                    split_comparison_query(question),
                    ["NAV-090 目标成功率", "NAV-090 实际成功率"],
                )

    def test_only_requested_metric_is_used_to_detect_comparison(self):
        questions = [
            "NAV-090 的目标值我已经知道了，只告诉我实际成功率。",
            "NAV-090 的实际值先不看，只查一下目标成功率。",
        ]
        for question in questions:
            with self.subTest(question=question):
                self.assertEqual(split_comparison_query(question), [])

    def test_other_questions_keep_original_retrieval(self):
        questions = [
            "NAV-090 的目标成功率是多少？",
            "NAV-090 的目标成功率和 80% 相差多少个百分点？",
            "NAV-090 达到 85% 的目标了吗？",
            "NAV-090 和 NAV-091 的目标值与实际值分别是多少？",
        ]
        for question in questions:
            with self.subTest(question=question):
                self.assertEqual(split_comparison_query(question), [])
