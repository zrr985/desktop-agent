"""按扩展名生成只读预览，向模型提供样例统计。"""

import os
from pathlib import Path
import stat


DEMO_DIR = Path(__file__).resolve().parents[2] / "data" / "demo"

EXTENSIONS = {
    '图片': '.jpg .jpeg .png .gif .bmp .webp .svg .ico .tif .tiff .heic .avif',
    '文档': '.pdf .doc .docx .txt .md .rtf .xls .xlsx .ppt .pptx .csv .odt .ods .odp',
    '压缩包': '.zip .rar .7z .tar .gz .bz2 .xz .tgz .tbz2 .txz',
    '音视频': '.mp3 .wav .flac .aac .ogg .m4a .wma .mp4 .mov .avi .mkv .webm .wmv .m4v',
}


def classify_filename(filename):
    """只根据最后一个扩展名分类，不打开文件；忽略大小写。"""
    suffix = Path(filename).suffix.casefold()
    for category, extensions in EXTENSIONS.items():
        if suffix in extensions.split():
            return category
    return '其他'


def is_link_or_reparse(metadata):
    """同时识别符号链接和 Windows 重解析点（包括联接、云端占位符）。"""
    return (stat.S_ISLNK(metadata.st_mode) or
            bool(getattr(metadata, 'st_file_attributes', 0) & 0x400))


def destination_problem(target_root, category, destination):
    """逐层检查目标，只读取元数据；遇到链接或占用立即停止。"""
    for ancestor in (target_root, target_root / category):
        try:
            metadata = ancestor.lstat()
        except FileNotFoundError:
            return ''
        except OSError as exc:
            return f'无法检查目标目录：{exc}'
        if is_link_or_reparse(metadata) or not stat.S_ISDIR(metadata.st_mode):
            return f'目标父路径被文件、链接或重解析点占用：{ancestor}'
    try:
        destination.lstat()
    except FileNotFoundError:
        return ''
    except OSError as exc:
        return f'无法检查目标文件：{exc}'
    return '目标已存在，不能覆盖'


def build_preview(directory):
    """扫描指定目录第一层并返回可序列化的预览，不创建整理目录。"""
    source = Path(os.path.abspath(os.path.expanduser(directory)))
    try:
        metadata = source.lstat()
        if is_link_or_reparse(metadata) or not stat.S_ISDIR(metadata.st_mode):
            raise ValueError(f'来源必须是普通目录，不能是链接或重解析点：{source}')
        with os.scandir(source) as entries:
            entries = sorted(entries, key=lambda entry: entry.name.casefold())
    except OSError as exc:
        raise ValueError(f'无法读取来源目录 {source}：{exc}') from exc

    target_root = source / '桌面整理'
    files, skipped, destinations = [], [], {}
    for entry in entries:
        path = source / entry.name
        reason = ''
        try:
            metadata = entry.stat(follow_symlinks=False)
            if is_link_or_reparse(metadata):
                reason = '符号链接或 Windows 重解析点，跳过'
            elif entry.name.startswith('.') or getattr(metadata, 'st_file_attributes', 0) & 6:
                reason = '隐藏文件或系统项目，跳过'
            elif stat.S_ISDIR(metadata.st_mode):
                reason = '子目录，V1 不递归扫描'
            elif not stat.S_ISREG(metadata.st_mode):
                reason = '不是普通文件，跳过'
            elif path.suffix.casefold() in ('.lnk', '.url'):
                reason = '快捷方式，跳过'
        except OSError as exc:
            reason = f'无法读取文件属性：{exc}'
        if reason:
            skipped.append({'source': str(path), 'reason': reason})
            continue

        category = classify_filename(entry.name)
        destination = target_root / category / entry.name
        reason = destination_problem(target_root, category, destination)
        row = {'source': str(path), 'category': category,
               'destination': str(destination),
               'status': 'conflict' if reason else 'planned',
               'reason': reason or '按扩展名分类，仅计划，不执行'}
        key = str(destination).casefold()
        if key in destinations:
            for duplicate in (destinations[key], row):
                duplicate.update(status='conflict', reason='目标名称忽略大小写后重复')
        else:
            destinations[key] = row
        files.append(row)

    categories = {}
    for row in files:
        categories[row['category']] = categories.get(row['category'], 0) + 1
    conflicts = sum(row['status'] == 'conflict' for row in files)
    return {'mode': 'preview', 'source_dir': str(source), 'target_root': str(target_root),
            'files': files, 'skipped': skipped,
            'summary': {'planned': len(files) - conflicts, 'conflicts': conflicts,
                        'skipped': len(skipped), 'categories': categories}}


def preview_demo() -> dict:
    """扫描样例目录，只返回分类、冲突和跳过项的数量。"""
    return build_preview(DEMO_DIR)["summary"]
