"""采集真实 HTTP 问答的评测证据，不自动评分、不自动重试。"""

import argparse
import hashlib
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from evals.conditions import verify_conditions


ROOT = Path(__file__).resolve().parents[1]
CASE_FILE = ROOT / 'evals' / 'first-release-v1.json'
LOG_FILE = ROOT / 'client_requests.jsonl'


def validate_target(base_url):
    url = urlsplit(base_url)
    if (url.scheme != 'http' or url.hostname not in ('127.0.0.1', 'localhost', '::1')
            or url.username or url.password or url.query or url.fragment
            or url.path not in ('', '/')):
        raise ValueError('仅支持本机 HTTP 服务根地址，例如 http://127.0.0.1:8000')
    url.port  # 让非法端口在请求前报错。
    return base_url.rstrip('/')


def read_trace(log_path, request_id):
    if not request_id:
        return [], 'unavailable', ['响应没有请求 ID，未关联日志。']
    rows = []
    notes = []
    try:
        with Path(log_path).open(encoding='utf-8') as file:
            for line in file:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict) and row.get('request_id') == request_id:
                    rows.append(row)
    except (OSError, UnicodeError):
        notes.append('日志不可读取；响应已保留，请核对服务使用的日志路径。')
    state = 'complete' if any(row.get('stage') == 'finished' for row in rows) else ('incomplete' if rows else 'unavailable')
    if state != 'complete':
        notes.append('尚未找到本次完整日志；缺失记录不等于未执行工具。')
    return rows, state, notes


def collect_attempt(case, base_url, *, timeout=120, log_path=LOG_FILE):
    base_url = validate_target(base_url)
    if timeout <= 0:
        raise ValueError('timeout 必须大于 0')
    method, endpoint = case['endpoint'].split()
    if (method, endpoint) not in {('POST', '/ask'), ('GET', '/preview'), ('GET', '/health')}:
        raise ValueError('题集包含未允许的接口')
    body = json.dumps(case['body'], ensure_ascii=False).encode('utf-8') if method == 'POST' else None
    request = Request(base_url + endpoint, data=body, method=method,
                      headers={'Content-Type': 'application/json; charset=utf-8'})
    record = {
        'attempt_id': uuid4().hex,
        'started_at': datetime.now(timezone.utc).isoformat(),
        'case_id': case['id'],
        'expected': case,
        'request': {'url': base_url + endpoint, 'method': method, 'body': case['body']},
        'http_status': None, 'request_id': None, 'response': None, 'raw_response': None,
        'error_type': None, 'error_message': None, 'review_status': 'pending',
        'scope_note': '采集响应与可用日志；未做文件前后快照或自动语义评分。',
    }
    start = time.perf_counter()

    def capture(response):
        record['http_status'] = response.status
        record['request_id'] = response.headers.get('X-Request-ID')
        record['raw_response'] = response.read().decode('utf-8-sig')
        try:
            record['response'] = json.loads(record['raw_response'])
        except json.JSONDecodeError:
            record['run_status'] = 'invalid_response'
            return
        record['run_status'] = 'response_received' if 200 <= response.status < 300 else 'http_error'

    try:
        # 本地调用不经过系统代理；一次 open，不自动重试。
        with build_opener(ProxyHandler({})).open(request, timeout=timeout) as response:
            capture(response)
    except HTTPError as response:
        try:
            with response:
                capture(response)
        except (OSError, UnicodeError) as error:
            record.update(run_status='request_error', error_type=type(error).__name__, error_message=str(error))
    except (URLError, OSError, UnicodeError) as error:
        record.update(run_status='request_error', error_type=type(error).__name__, error_message=str(error))
    record['elapsed_seconds'] = round(time.perf_counter() - start, 3)
    trace, trace_status, notes = read_trace(log_path, record['request_id'])
    record.update(trace=trace, trace_status=trace_status, notes=notes)
    model_rows = [row for row in trace if row.get('stage') == 'model']
    record['observed_tool_names'] = [row.get('tool_name') for row in trace if row.get('stage') == 'tool']
    # 上游失败可能缺失 usage；不将已知部分冒充完整 Token 用量。
    complete_usage = (trace_status == 'complete' and model_rows
                      and all(isinstance(row.get('total_tokens'), int) for row in model_rows))
    record['total_tokens'] = sum(row['total_tokens'] for row in model_rows) if complete_usage else None
    return record


def save_attempt(output, record):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('a', encoding='utf-8') as file:
        file.write(json.dumps(record, ensure_ascii=False) + '\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case_ids', nargs='*', default=['P02'], help='默认只运行 P02；可指定多个题号')
    parser.add_argument('--base-url', default='http://127.0.0.1:8000', help='双击启动器请使用 8014')
    parser.add_argument('--timeout', type=float, default=120, help='单题 HTTP 等待配置（秒），不是模型参数')
    parser.add_argument('--case-file', type=Path, default=CASE_FILE, help='题集 JSON 文件，默认使用首版题集')
    parser.add_argument('--manifest', type=Path, help='可选的条件清单；本批运行前核对，不匹配则不发送请求')
    args = parser.parse_args(argv)
    try:
        validate_target(args.base_url)
        if args.timeout <= 0:
            raise ValueError('timeout 必须大于 0')
        case_raw = args.case_file.read_bytes()
        cases = json.loads(case_raw.decode('utf-8-sig'))
        if not isinstance(cases, list) or not cases or any(
                not isinstance(case, dict) or not {'id', 'endpoint', 'body'} <= case.keys()
                or not isinstance(case['id'], str) for case in cases):
            raise ValueError('题集应为非空列表，每题含字符串 id、endpoint 和 body')
        by_id = {case['id']: case for case in cases}
        if len(by_id) != len(cases):
            raise ValueError('题集的 id 不可重复；重复尝试请在命令中重复题号')
        selected = [by_id[name] for name in args.case_ids]
        conditions = verify_conditions(args.manifest, ROOT, args.case_file) if args.manifest else None
        if conditions and conditions['case_file_sha256'] != hashlib.sha256(case_raw).hexdigest():
            raise ValueError('已读取题目与条件清单的题集摘要不一致')
    except (ValueError, KeyError, OSError) as error:
        parser.error(f'题号或配置有误：{error}')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    output = ROOT / 'reports' / f'agent-dev-{stamp}-{uuid4().hex[:8]}.jsonl'
    print(f'将运行 {len(selected)} 题；其中 POST /ask 会调用真实模型，可能计费。不会自动重试。')
    print('关联条件清单：', conditions['manifest_id'] if conditions else '未关联')
    for case in selected:
        record = collect_attempt(case, args.base_url, timeout=args.timeout)
        record['case_file'] = str(args.case_file.resolve())
        record['case_file_sha256'] = hashlib.sha256(case_raw).hexdigest()
        record['condition_manifest'] = conditions
        save_attempt(output, record)
        print(f"{case['id']} | {record['run_status']} | HTTP {record['http_status']} | {record['elapsed_seconds']} 秒")
        if record['error_type']:
            print('请求错误：', record['error_type'], record['error_message'])
        response = record['response']
        if isinstance(response, dict):
            print('回答/错误：', response.get('answer', response.get('detail', response)))
            if 'tool_results' in response:
                print('工具结果：', json.dumps(response['tool_results'], ensure_ascii=False))
        print('请求 ID：', record['request_id'], '| 日志：', record['trace_status'], '| 人工复核：pending')
    print('本地报告：', output)
    print('本轮只采集证据，没有计算通过率。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
