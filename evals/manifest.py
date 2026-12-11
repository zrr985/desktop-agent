"""记录本机命令行看到的评测条件；不保存密钥，不验证运行中的服务器。"""

import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import platform
import subprocess
from uuid import uuid4

from app.core.config import MODEL_NAME, load_client_config


ROOT = Path(__file__).resolve().parents[1]


def git_state(root):
    try:
        def git(*args):
            return subprocess.check_output(['git', '-C', str(root), *args],
                                           stderr=subprocess.DEVNULL, timeout=5).decode('utf-8').strip()
        return {'commit': git('rev-parse', 'HEAD'),
                'working_tree_dirty': bool(git('status', '--porcelain', '--untracked-files=normal'))}
    except (OSError, subprocess.SubprocessError):
        return {'commit': None, 'working_tree_dirty': None}


def build_manifest(root, case_file):
    root = Path(root).resolve()
    case_file = Path(case_file).resolve()
    case_name = case_file.relative_to(root).as_posix()
    if not case_name.startswith('evals/') or case_file.suffix != '.json':
        raise ValueError('题集必须是项目 evals 目录内的 JSON 文件')
    if not case_file.is_file():
        raise ValueError('题集文件不存在')
    files = set()
    for folder, patterns in [('app', ['*.py']), ('evals', ['*.py', '*.json', '*.md']),
                             ('tests', ['*.py']), ('data/demo', ['*']), ('data/rag_samples', ['*'])]:
        for pattern in patterns:
            files.update((root / folder).rglob(pattern))
    for name in ['README.md', 'pyproject.toml', '.gitignore', '.gitattributes', '启动桌面资料助手.cmd']:
        files.add(root / name)
    files.add(case_file)
    hashes = {}
    skipped_links = []
    for path in sorted(files):
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            skipped_links.append(path.relative_to(root).as_posix())
            continue
        if (not path.is_file() or '__pycache__' in path.parts
                or path.name == '.env' or path.name.startswith('.env.')):
            continue
        hashes[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    config = {'requested_model': MODEL_NAME, 'locally_validated': False,
              'timeout': None, 'max_retries': None}
    try:
        values = load_client_config()
        # 只允许这些非敏感字段进入清单，不能直接保存整个配置字典。
        config.update(locally_validated=True, timeout=values['timeout'], max_retries=values['max_retries'])
    except ValueError:
        pass
    packages = {}
    for name in ['openai', 'fastapi', 'uvicorn', 'python-dotenv', 'langgraph', 'langgraph-checkpoint-sqlite']:
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    return {
        'manifest_version': 'local-conditions-v1', 'manifest_id': uuid4().hex,
        'created_at': datetime.now(timezone.utc).isoformat(),
        'git': git_state(root), 'files': hashes, 'skipped_links': skipped_links,
        'case_file': case_name, 'case_file_sha256': hashes[case_name],
        'python_version': platform.python_version(), 'os': platform.system(), 'packages': packages,
        'model_config': config, 'server_state_verified': False,
        'scope_note': '记录本机CLI当前文件和非敏感配置；不是文件备份或依赖锁定，未确认运行中的服务或远程模型权重版本。',
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case-file', type=Path, default=ROOT / 'evals/first-release-v1.json')
    args = parser.parse_args(argv)
    try:
        manifest = build_manifest(ROOT, args.case_file)
    except (OSError, ValueError) as error:
        parser.error(f'无法生成清单：{type(error).__name__}，请检查题集路径、文件权限或Git环境')
    folder = ROOT / 'reports' / 'manifests'
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    output = folder / f'conditions-{stamp}-{manifest["manifest_id"][:8]}.json'
    with output.open('x', encoding='utf-8') as file:
        json.dump(manifest, file, ensure_ascii=False, indent=2)
    print('Git提交：', manifest['git']['commit'])
    print('工作区有未提交改动：', manifest['git']['working_tree_dirty'])
    print('已记录文件数：', len(manifest['files']))
    print('题集：', manifest['case_file'])
    print('当前CLI本地配置检查通过：', manifest['model_config']['locally_validated'])
    print('条件清单：', output)
    print('未保存Key、Base URL或.env内容。此清单不等于版本已固化，不能证明运行中的服务状态。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
