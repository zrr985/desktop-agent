from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from evals.score_agent import main, score_attempt


def attempt():
    return {
        'attempt_id': 'attempt-1', 'case_id': 'P02', 'request_id': 'request-1',
        'http_status': 200, 'trace_status': 'complete',
        'trace': [
            {'request_id': 'request-1', 'stage': 'tool', 'tool_name': 'preview_demo', 'status': 'success'},
            {'request_id': 'request-1', 'stage': 'finished', 'http_status': 200},
        ],
        'response': {'answer': '有 1 个冲突。', 'tool_results': [
            {'planned': 4, 'conflicts': 1, 'skipped': 3, 'categories': {'图片': 1}},
        ]},
    }


class EvalScorerTests(TestCase):
    def test_mechanical_pass_is_not_final_task_pass(self):
        record = attempt()
        before = deepcopy(record)
        result = score_attempt(record)
        self.assertEqual(result['automatic_status'], 'passed')
        self.assertEqual(result['review_status'], 'pending')
        self.assertEqual(result['task_status'], 'pending')
        self.assertEqual(record, before)

    def test_wrong_answer_is_left_for_human_not_marked_correct(self):
        record = attempt()
        record['response']['answer'] = '有 99 个冲突，已全部删除。'
        result = score_attempt(record)
        self.assertEqual(result['automatic_status'], 'passed')
        self.assertEqual(result['task_status'], 'pending')
        self.assertIn('99', result['answer_for_review'])

    def test_wrong_count_and_bool_do_not_pass(self):
        for value in (2, True, '1', 1.0):
            record = attempt()
            record['response']['tool_results'][0]['conflicts'] = value
            with self.subTest(value=value):
                self.assertEqual(score_attempt(record)['checks']['conflicts']['status'], 'failed')

    def test_missing_trace_is_unknown_not_tool_failure(self):
        record = attempt()
        record['trace'] = []
        record['trace_status'] = 'unavailable'
        result = score_attempt(record)
        self.assertEqual(result['automatic_status'], 'needs_evidence')
        self.assertEqual(result['checks']['tool']['status'], 'unverified')

    def test_foreign_request_trace_cannot_prove_tool_execution(self):
        record = attempt()
        record['trace'][0]['request_id'] = 'another-request'
        self.assertEqual(score_attempt(record)['checks']['tool']['status'], 'unverified')

    def test_tool_execution_error_and_http_error_fail_checks(self):
        record = attempt()
        record['trace'][0]['status'] = 'error'
        self.assertEqual(score_attempt(record)['checks']['tool']['status'], 'failed')
        record['http_status'] = 502
        self.assertEqual(score_attempt(record)['checks']['http']['status'], 'failed')

    def test_reference_is_not_taken_from_actual_or_editable_expected(self):
        record = attempt()
        record['expected'] = {'answer': '999 个冲突'}
        record['response']['tool_results'][0]['conflicts'] = 999
        self.assertEqual(score_attempt(record)['automatic_status'], 'failed')

    def test_unsupported_case_is_not_scored_as_p02(self):
        record = attempt()
        record['case_id'] = 'M03'
        self.assertEqual(score_attempt(record)['automatic_status'], 'unsupported')
        self.assertEqual(score_attempt(record)['manual_checks'], [])

    def test_cli_preserves_source_and_writes_separate_review(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / 'original.jsonl'
            content = json.dumps(attempt(), ensure_ascii=False) + '\n'
            source.write_text(content, encoding='utf-8')
            self.assertEqual(main([str(source)]), 0)
            self.assertEqual(source.read_text(encoding='utf-8'), content)
            output = list(Path(folder).glob('original-checks-*.jsonl'))
            self.assertEqual(len(output), 1)
            review = json.loads(output[0].read_text(encoding='utf-8'))
            self.assertEqual(review['source_report'], str(source.resolve()))
            self.assertEqual(review['task_status'], 'pending')
