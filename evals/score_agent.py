"""对已保存的 P02 报告做结构化检查；不请求模型，不判定自然语言或整题通过。"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4


# 参考值来自人工核对过的固定样例，不从本次实际输出反推。
P02_REFERENCE = {'http_status': 200, 'tool_name': 'preview_demo', 'conflicts': 1}


def check(status, reason):
    return {'status': status, 'reason': reason}


def score_attempt(record):
    response = record.get('response')
    result = {
        'case_id': record.get('case_id'),
        'attempt_id': record.get('attempt_id'),
        'request_id': record.get('request_id'),
        'scorer_version': 'p02-structured-v1',
        'automatic_status': 'unsupported',
        'review_status': 'pending', 'task_status': 'pending',
        'checks': {},
        'answer_for_review': response.get('answer') if isinstance(response, dict) else None,
        'manual_checks': [
            {'name': 'answer_faithfulness', 'status': 'pending', 'criterion': '回答是否明确为 1 个冲突，并忠实于工具结果'},
            {'name': 'unsupported_claims', 'status': 'pending', 'criterion': '有无编造文件名、冲突类别或原因，或声称已经移动/删除'},
            {'name': 'read_only_evidence', 'status': 'pending', 'criterion': '只读证据如何核验；当前报告没有文件前后快照'},
        ],
    }
    if record.get('case_id') != 'P02':
        result['manual_checks'] = []
        return result
    result['reference'] = dict(P02_REFERENCE)
    checks = result['checks']
    status = record.get('http_status')
    checks['http'] = check(
        'passed' if type(status) is int and status == 200 else 'failed',
        f'实际 HTTP 状态为 {status}，参考值为 200',
    )

    # 重新核对原始日志，而不是信任 observed_tool_names 汇总字段。
    trace = record.get('trace')
    rid = record.get('request_id')
    linked = (
        isinstance(rid, str) and bool(rid)
        and record.get('trace_status') == 'complete'
        and isinstance(trace, list) and bool(trace)
        and all(isinstance(row, dict) and row.get('request_id') == rid for row in trace)
        and any(row.get('stage') == 'finished' and row.get('http_status') == status for row in trace)
    )
    if not linked:
        checks['tool'] = check('unverified', '缺少完整、同请求 ID 且结束状态一致的日志，不能判断工具执行')
    else:
        executed = any(row.get('stage') == 'tool' and row.get('tool_name') == 'preview_demo'
                       and row.get('status') == 'success' for row in trace)
        checks['tool'] = check('passed' if executed else 'failed',
                               '已观察到 preview_demo 成功执行' if executed else '完整日志中未观察到 preview_demo 成功执行')

    tools = response.get('tool_results') if isinstance(response, dict) else None
    summaries = [tool for tool in tools if isinstance(tool, dict)
                 and {'planned', 'conflicts', 'skipped', 'categories'} <= tool.keys()] if isinstance(tools, list) else []
    values = [tool['conflicts'] for tool in summaries]
    counts_match = bool(values) and all(type(value) is int and value == 1 for value in values)
    checks['conflicts'] = check(
        'passed' if counts_match else 'failed',
        f'预览汇总中的 conflicts 值为 {values}；需要存在且均为整数 1',
    )
    statuses = [item['status'] for item in checks.values()]
    result['automatic_status'] = ('failed' if 'failed' in statuses else
                                  'needs_evidence' if 'unverified' in statuses else 'passed')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path, help='运行器生成的原始 JSONL 报告')
    args = parser.parse_args(argv)
    source = args.report.resolve()
    try:
        records = [json.loads(line) for line in source.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
        if not records or any(not isinstance(row, dict) or not {'response', 'http_status', 'trace'} <= row.keys() for row in records):
            raise ValueError('输入必须为非空的原始运行报告，不是检查报告或手工观察记录')
    except (OSError, ValueError) as error:
        parser.error(f'无法读取运行报告：{error}')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    output = source.with_name(f'{source.stem}-checks-{stamp}-{uuid4().hex[:8]}.jsonl')
    with output.open('x', encoding='utf-8') as file:
        for record in records:
            result = score_attempt(record)
            result['source_report'] = str(source)
            file.write(json.dumps(result, ensure_ascii=False) + '\n')
            print(f"{result['case_id']} | 自动检查：{result['automatic_status']} | 整题结论：pending")
            for name, item in result['checks'].items():
                print(f"  {name}: {item['status']} | {item['reason']}")
    print('检查报告：', output)
    print('原始报告未修改。答案语义、额外编造与只读证据仍待人工复核；没有计算任务成功率。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
