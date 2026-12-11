from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from evals.review_agent import main, review_attempt


def assessment():
    return {
        'case_id': 'P02', 'scorer_version': 'p02-structured-v1',
        'attempt_id': 'a1', 'request_id': 'r1', 'automatic_status': 'passed',
        'checks': {name: {'status': 'passed'} for name in ['http', 'tool', 'conflicts']},
        'manual_checks': [{'name': name, 'status': 'pending'} for name in
                          ['answer_faithfulness', 'unsupported_claims', 'read_only_evidence']],
    }


class EvalReviewTests(TestCase):
    def decisions(self, readonly='passed'):
        return {'answer_faithfulness': 'passed', 'unsupported_claims': 'passed',
                'read_only_evidence': readonly}

    def test_unverified_readonly_is_recorded_but_task_stays_pending(self):
        source = assessment()
        before = deepcopy(source)
        result = review_attempt(source, self.decisions('unverified'), '未采集文件前后快照')
        self.assertEqual(result['review_status'], 'partial')
        self.assertEqual(result['task_status'], 'pending')
        self.assertEqual(source, before)

    def test_all_required_checks_pass_can_complete_task(self):
        result = review_attempt(assessment(), self.decisions(), '已逐项核对事实与只读证据')
        self.assertEqual(result['review_status'], 'completed')
        self.assertEqual(result['task_status'], 'passed')

    def test_manual_failure_fails_task_even_if_other_evidence_missing(self):
        decisions = self.decisions('unverified')
        decisions['answer_faithfulness'] = 'failed'
        result = review_attempt(assessment(), decisions, '回答冲突数错误')
        self.assertEqual(result['task_status'], 'failed')

    def test_manual_review_cannot_override_failed_automatic_check(self):
        source = assessment()
        source['checks']['http']['status'] = 'failed'
        source['automatic_status'] = 'failed'
        result = review_attempt(source, self.decisions(), '人工项通过，但接口不满足标准')
        self.assertEqual(result['task_status'], 'failed')

    def test_missing_machine_evidence_cannot_become_passed(self):
        source = assessment()
        source['checks']['tool']['status'] = 'unverified'
        source['automatic_status'] = 'needs_evidence'
        result = review_attempt(source, self.decisions(), '人工项目已看，工具日志待补')
        self.assertEqual(result['task_status'], 'pending')

    def test_blank_reason_missing_decision_and_invalid_status_are_rejected(self):
        for decisions, note in [({}, '原因'), (self.decisions(), ' '),
                                (self.decisions('pending'), '原因')]:
            with self.subTest(decisions=decisions, note=note), self.assertRaises(ValueError):
                review_attempt(assessment(), decisions, note)

    def test_inconsistent_automatic_summary_is_rejected(self):
        source = assessment()
        source['checks']['http']['status'] = 'failed'
        with self.assertRaises(ValueError):
            review_attempt(source, self.decisions(), '不能信任互相矛盾的检查报告')

    def test_cli_writes_separate_file_and_preserves_source(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / 'checks.jsonl'
            text = json.dumps(assessment()) + '\n'
            source.write_text(text, encoding='utf-8')
            self.assertEqual(main([str(source), '--answer', 'passed', '--claims', 'passed',
                                  '--readonly', 'unverified', '--note', '没有文件前后快照']), 0)
            self.assertEqual(source.read_text(encoding='utf-8'), text)
            output = list(Path(folder).glob('checks-review-*.jsonl'))
            self.assertEqual(len(output), 1)
            result = json.loads(output[0].read_text(encoding='utf-8'))
            self.assertEqual(result['task_status'], 'pending')
            self.assertEqual(result['source_checks'], str(source.resolve()))
            self.assertEqual(len(result['source_checks_sha256']), 64)
