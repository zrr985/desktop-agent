import unittest

from app.rag.query_rewrite import normalize_single_metric_query


class SingleMetricQueryTests(unittest.TestCase):
    def test_plain_question_keeps_experiment_id_and_metric(self):
        examples = {
            "NAV-085 的目标成功率是多少？": "NAV-085 目标成功率",
            "nav-048 实际成功率多少?": "NAV-048 实际成功率",
        }
        for question, expected in examples.items():
            with self.subTest(question=question):
                self.assertEqual(normalize_single_metric_query(question), expected)

    def test_question_with_qualifier_or_comparison_is_preserved(self):
        questions = [
            "NAV-048 复核后的实际成功率是多少？",
            "NAV-048 最初登记的实际成功率是多少？",
            "NAV-051 的实际成功率现在是多少？",
            "NAV-085 的目标成功率是多少？顺便告诉我是否达标。",
            "NAV-085 的目标成功率和实际成功率分别是多少？",
        ]
        for question in questions:
            with self.subTest(question=question):
                self.assertEqual(normalize_single_metric_query(question), question)
