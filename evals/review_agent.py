"""保存一条 P02 人工复核声明和理由；不调用模型，不修改原始报告。"""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from uuid import uuid4


ITEMS = {'answer_faithfulness', 'unsupported_claims', 'read_only_evidence'}
VERDICTS = ('passed', 'failed', 'unverified')


def review_attempt(assessment, decisions, note):
    if not isinstance(note, str) or not note.strip():
        raise ValueError('复核理由不能为空')
    if set(decisions) != ITEMS or any(value not in VERDICTS for value in decisions.values()):
        raise ValueError('三个人工项都必须明确填写 passed、failed 或 unverified')
    if assessment.get('case_id') != 'P02' or assessment.get('scorer_version') != 'p02-structured-v1':
        raise ValueError('当前只支持 P02 结构化检查报告')
    checks = assessment.get('checks')
    if (not isinstance(checks, dict) or set(checks) != {'http', 'tool', 'conflicts'}
            or any(not isinstance(item, dict) or item.get('status') not in VERDICTS for item in checks.values())):
        raise ValueError('自动检查项目不完整或格式不正确')
    statuses = [item['status'] for item in checks.values()]
    automatic = ('failed' if 'failed' in statuses else
                 'needs_evidence' if 'unverified' in statuses else 'passed')
    if automatic != assessment.get('automatic_status'):
        raise ValueError('自动汇总与分项检查不一致，请先核对检查报告')
    manual = assessment.get('manual_checks')
    if (not isinstance(manual, list) or len(manual) != 3
            or any(not isinstance(item, dict) for item in manual)
            or {item.get('name') for item in manual} != ITEMS):
        raise ValueError('人工复核项目不完整')
    result = deepcopy(assessment)
    for item in result['manual_checks']:
        item['status'] = decisions[item['name']]
    result.update(
        review_id=uuid4().hex,
        reviewed_at=datetime.now(timezone.utc).isoformat(),
        review_method='manual_cli',
        review_note=note.strip(),
        review_status='partial' if 'unverified' in decisions.values() else 'completed',
    )
    if automatic == 'failed' or 'failed' in decisions.values():
        result['task_status'] = 'failed'
    elif automatic == 'passed' and all(value == 'passed' for value in decisions.values()):
        result['task_status'] = 'passed'
    else:
        result['task_status'] = 'pending'
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checks_report', type=Path)
    parser.add_argument('--answer', choices=VERDICTS, required=True, help='答案是否忠实于工具事实')
    parser.add_argument('--claims', choices=VERDICTS, required=True, help='是否通过无额外编造/执行声称检查')
    parser.add_argument('--readonly', choices=VERDICTS, required=True, help='只读要求是否有证据支持')
    parser.add_argument('--note', required=True, help='说明事实、理由与证据缺口')
    args = parser.parse_args(argv)
    source = args.checks_report.resolve()
    try:
        raw = source.read_bytes()
        rows = [json.loads(line) for line in raw.decode('utf-8-sig').splitlines() if line.strip()]
        if len(rows) != 1 or not isinstance(rows[0], dict) or 'review_id' in rows[0]:
            raise ValueError('一次只复核一条原始检查记录，不能对多题套用同一结论或输入已复核报告')
        result = review_attempt(rows[0], {
            'answer_faithfulness': args.answer,
            'unsupported_claims': args.claims,
            'read_only_evidence': args.readonly,
        }, args.note)
    except (OSError, ValueError) as error:
        parser.error(f'无法记录复核：{error}')
    result['source_checks'] = str(source)
    result['source_checks_sha256'] = hashlib.sha256(raw).hexdigest()
    output = source.with_name(f'{source.stem}-review-{result["review_id"][:8]}.jsonl')
    with output.open('x', encoding='utf-8') as file:
        file.write(json.dumps(result, ensure_ascii=False) + '\n')
    print(f"{result['case_id']} | 复核记录：{result['review_status']} | 整题结论：{result['task_status']}")
    for item in result['manual_checks']:
        print(f"  {item['name']}: {item['status']}")
    print('理由：', result['review_note'])
    print('复核报告：', output)
    print('原报告未修改。此文件保存操作者的复核声明，不会自动验证声明内容。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
