import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch
from urllib.error import URLError

from evals.run_agent import collect_attempt, save_attempt, main


class EvalRunnerTests(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.log = self.folder / 'requests.jsonl'
        self.case = {'id': 'P02', 'endpoint': 'POST /ask',
                     'body': {'question': '样例目录有几个冲突？'}, 'status': 200,
                     'tools': ['preview_demo'], 'answer': '回答 1 个', 'evidence_ids': []}

    def server(self, status, body):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(json.loads(self.rfile.read(int(self.headers['Content-Length'])).decode('utf-8')))
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('X-Request-ID', 'test-request')
                self.end_headers()
                self.wfile.write(body.encode('utf-8'))

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()

        def stop():
            server.shutdown()
            server.server_close()
            worker.join()

        self.addCleanup(stop)
        return f'http://127.0.0.1:{server.server_port}', received

    def test_saves_exact_response_and_only_matching_trace_without_scoring(self):
        payload = {'answer': '有 1 个冲突。', 'tool_results': [{'conflicts': 1}]}
        url, received = self.server(200, json.dumps(payload, ensure_ascii=False))
        logs = [{'request_id': 'other', 'stage': 'tool', 'tool_name': 'wrong'},
                {'request_id': 'test-request', 'stage': 'model', 'total_tokens': 15},
                {'request_id': 'test-request', 'stage': 'finished', 'http_status': 200}]
        self.log.write_text('\n'.join(json.dumps(row) for row in logs), encoding='utf-8')
        record = collect_attempt(self.case, url, log_path=self.log)
        self.assertEqual(received, [self.case['body']])
        self.assertEqual(record['response'], payload)
        self.assertEqual(record['http_status'], 200)
        self.assertEqual(record['request_id'], 'test-request')
        self.assertEqual(len(record['trace']), 2)
        self.assertEqual(record['review_status'], 'pending')
        self.assertNotIn('passed', record)
        output = self.folder / 'report.jsonl'
        save_attempt(output, record)
        saved = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual(saved['response']['answer'], '有 1 个冲突。')

    def test_http_failure_is_preserved_and_not_retried(self):
        url, received = self.server(503, '{"detail":"缺少 DASHSCOPE_API_KEY"}')
        record = collect_attempt(self.case, url, log_path=self.log)
        self.assertEqual(record['http_status'], 503)
        self.assertEqual(record['run_status'], 'http_error')
        self.assertEqual(record['response']['detail'], '缺少 DASHSCOPE_API_KEY')
        self.assertEqual(len(received), 1)

    def test_non_json_response_preserves_raw_text(self):
        url, _ = self.server(200, '<html>unexpected</html>')
        record = collect_attempt(self.case, url, log_path=self.log)
        self.assertEqual(record['run_status'], 'invalid_response')
        self.assertEqual(record['raw_response'], '<html>unexpected</html>')
        self.assertIsNone(record['response'])

    def test_connection_error_is_a_record_not_a_crash(self):
        with patch('evals.run_agent.build_opener') as opener:
            opener.return_value.open.side_effect = URLError('offline')
            record = collect_attempt(self.case, 'http://127.0.0.1:8000', log_path=self.log)
        self.assertEqual(record['run_status'], 'request_error')
        self.assertIsNone(record['http_status'])
        self.assertIsNone(record['request_id'])
        self.assertEqual(record['trace_status'], 'unavailable')

    def test_absent_trace_does_not_report_zero_tokens_as_observed_usage(self):
        url, _ = self.server(200, '{"answer":"请提供编号", "tool_results":[]}')
        record = collect_attempt(self.case, url, log_path=self.log)
        self.assertEqual(record['trace_status'], 'unavailable')
        self.assertIsNone(record['total_tokens'])

    def test_rejects_remote_target_before_sending(self):
        with self.assertRaises(ValueError):
            collect_attempt(self.case, 'https://example.invalid', log_path=self.log)

    def test_custom_case_file_is_selected_and_recorded_without_model_calls(self):
        case = dict(self.case, id='RE01', body={'question': '请查这份文件占多少空间。'})
        source = self.folder / 'custom.json'
        source.write_text(json.dumps([case], ensure_ascii=False), encoding='utf-8')
        captured = {'case_id': 'RE01', 'run_status': 'response_received', 'http_status': 200,
                    'elapsed_seconds': 1, 'error_type': None, 'response': None,
                    'request_id': 'r1', 'trace_status': 'complete'}
        with patch('evals.run_agent.ROOT', self.folder), patch('evals.run_agent.collect_attempt', return_value=captured) as collect:
            self.assertEqual(main(['RE01', '--case-file', str(source)]), 0)
        self.assertEqual(collect.call_args.args[0]['body'], case['body'])
        output = next((self.folder / 'reports').glob('*.jsonl'))
        saved = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual(saved['case_file'], str(source.resolve()))
        self.assertEqual(len(saved['case_file_sha256']), 64)

    def test_unknown_case_in_selected_file_stops_before_any_request(self):
        source = self.folder / 'custom.json'
        source.write_text(json.dumps([self.case]), encoding='utf-8')
        with patch('evals.run_agent.collect_attempt') as collect, self.assertRaises(SystemExit) as stopped:
            main(['DOES-NOT-EXIST', '--case-file', str(source)])
        self.assertEqual(stopped.exception.code, 2)
        collect.assert_not_called()

    def test_manifest_is_attached_to_attempt(self):
        source = self.folder / 'custom.json'
        source.write_text(json.dumps([self.case]), encoding='utf-8')
        record = {'case_id':'P02','run_status':'response_received','http_status':200,
                  'elapsed_seconds':1,'error_type':None,'response':None,
                  'request_id':'r1','trace_status':'complete'}
        import hashlib
        conditions = {'manifest_id':'m1','sha256':'digest','server_state_verified':False,
                      'case_file_sha256':hashlib.sha256(source.read_bytes()).hexdigest()}
        with patch('evals.run_agent.ROOT', self.folder), patch('evals.run_agent.verify_conditions', return_value=conditions), patch('evals.run_agent.collect_attempt', return_value=record):
            self.assertEqual(main(['P02','--case-file',str(source),'--manifest',str(self.folder/'manifest.json')]),0)
        saved = json.loads(next((self.folder/'reports').glob('*.jsonl')).read_text(encoding='utf-8'))
        self.assertEqual(saved['condition_manifest'], conditions)

    def test_stale_manifest_stops_before_any_request(self):
        source = self.folder / 'custom.json'
        source.write_text(json.dumps([self.case]), encoding='utf-8')
        with patch('evals.run_agent.verify_conditions', side_effect=ValueError('清单已过期')), patch('evals.run_agent.collect_attempt') as collect, self.assertRaises(SystemExit) as stopped:
            main(['P02','--case-file',str(source),'--manifest','stale.json'])
        self.assertEqual(stopped.exception.code,2)
        collect.assert_not_called()
