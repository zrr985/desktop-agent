"""批次开始前核对本机条件，返回可写入运行报告的清单引用。"""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from evals.manifest import build_manifest


def verify_conditions(path, root, case_file):
    path = Path(path).resolve()
    raw = path.read_bytes()
    saved = json.loads(raw.decode('utf-8-sig'))
    if (not isinstance(saved, dict) or saved.get('manifest_version') != 'local-conditions-v1'
            or not isinstance(saved.get('manifest_id'), str) or not saved['manifest_id']):
        raise ValueError('条件清单格式不支持，请重新生成')
    current = build_manifest(root, case_file)
    for field in ('case_file', 'case_file_sha256', 'files', 'git', 'python_version', 'os', 'packages', 'model_config'):
        if saved.get(field) != current[field]:
            raise ValueError(f'条件清单与当前 {field} 不一致，请核对改动并重新生成清单')
    if saved.get('skipped_links') != [] or current['skipped_links']:
        raise ValueError('清单存在未覆盖链接，不能声明本机条件核对通过')
    if not current['git'].get('commit') or type(current['git'].get('working_tree_dirty')) is not bool:
        raise ValueError('Git状态未知，无法关联已核对的版本条件')
    return {
        'manifest_id': saved['manifest_id'], 'path': str(path),
        'sha256': hashlib.sha256(raw).hexdigest(),
        'git_commit': current['git']['commit'],
        'working_tree_dirty': current['git']['working_tree_dirty'],
        'case_file_sha256': current['case_file_sha256'],
        'local_conditions_match': True,
        'checked_at': datetime.now(timezone.utc).isoformat(),
        'validation_scope': 'batch_start_only',
        'server_state_verified': False,
    }
