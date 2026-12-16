"""Local-only report index. Never serve raw JSONL or accept caller paths."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from uuid import uuid4

from evals import blind_review, dashboard
from evals.split_judge import original_input

WEB = re.compile(r"web-([0-9a-f]{32})\.json")
HISTORY = re.compile(
    r"(?:(?:report-comparison-dev|agent-dev|citation-split-cascade)-\d{8}T\d{6}Z-[0-9a-f]{8}|judge-v2-[0-9a-f]{12})\.jsonl"
)
TITLES = {
    "report": "问答方案对比",
    "agent": "接口评测",
    "judge": "人工与级联裁判",
    "citation": "级联裁判",
}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix("." + uuid4().hex + ".tmp")
    try:
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8"
        )
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def read(path):
    if path.is_symlink() or path.stat().st_size > 16_000_000:
        raise ValueError("不可读取此文件")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def entries(root):
    if not root.is_dir():
        return
    for path in root.iterdir():
        if path.is_symlink() or not path.is_file():
            continue
        match = WEB.fullmatch(path.name)
        if match:
            yield match[1], path
        elif HISTORY.fullmatch(path.name):
            yield sha256(path.name.encode()).hexdigest()[:32], path


def listing(root, current):
    reports = []
    for key, path in entries(root):
        try:
            if WEB.fullmatch(path.name):
                saved = read(path)
                entry = {
                    k: saved[k]
                    for k in ("title", "created", "mode", "planned", "state")
                }
                if entry["state"] in ("running", "stopping") and key != current:
                    entry["state"] = "interrupted"
            else:
                stamp = datetime.fromtimestamp(
                    path.stat().st_mtime, timezone.utc
                ).isoformat()
                entry = dict(
                    title=TITLES[path.name.split("-")[0]],
                    mode="history",
                    created=stamp,
                    planned=None,
                    state="done",
                )
            reports.append(dict(entry, id=key, file=path.name))
        except (ValueError, KeyError, TypeError, OSError):
            continue
    return sorted(reports, key=lambda item: item["created"], reverse=True)


def import_cli(path, key):
    if path.stat().st_size > 16_000_000:
        raise ValueError("报告过大")
    raw = path.read_bytes()
    records = [
        json.loads(line)
        for line in raw.decode("utf-8-sig").splitlines()
        if line.strip()
    ]
    if not records:
        raise ValueError("空报告")
    stamp = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    title = TITLES[path.name.split("-")[0]]
    if path.name.startswith("judge-v2"):
        cases, digest = blind_review.load_cases()
        by_id = {c["id"]: c for c in cases}
        if any(r["dataset_sha256"] != digest for r in records):
            raise ValueError("裁判题集已变更")
        rows = [dashboard.judge_row(r, by_id[r["id"]]) for r in records]
    elif path.name.startswith("citation-split"):
        rows = [
            dashboard.judge_row(r, dict(original_input(r["baseline"]), id=r["id"]))
            for r in records
        ]
    else:
        rows = [dashboard.task_row(r) for r in records]
        # Only apply the matched offline review, never a result for another revision.
        sidecar = path.with_name(path.stem + "-review-summary.json")
        if sidecar.exists():
            saved = read(sidecar)
            if saved.get("source_sha256") == sha256(raw).hexdigest():
                reviews = {v["attempt_id"]: v for v in saved["reviews"]}
                for r, item in zip(records, rows):
                    v = reviews.get(r["attempt_id"])
                    if not v or not item["reviewable"]:
                        continue
                    passed = v["task_verdict"] == "passed"
                    item.update(
                        source="历史复核",
                        status="passed" if passed else "failed",
                        fact=True if passed else None,
                        citation=v["citation_support"] == "supported"
                        if item["expected_ids"]
                        else None,
                    )
                    item["reasons"].append(v["reason"])
    return dict(
        id=key,
        title=title,
        created=records[0].get("started_at") or stamp,
        mode="history",
        state="done",
        planned=len(rows),
        rows=rows,
    )


def get(root, key, current):
    path = dict(entries(root)).get(key)
    if not path:
        raise FileNotFoundError
    data = read(path) if WEB.fullmatch(path.name) else import_cli(path, key)
    if data["id"] != key:
        raise ValueError("报告编号不匹配")
    if data["state"] in ("running", "stopping") and key != current:
        data["state"] = "interrupted"
    data["file"] = path.name
    data["digest"] = sha256(path.read_bytes()).hexdigest()
    changes = root / ("reviews-" + key + ".json")
    if changes.exists():
        saved = read(changes)
        if saved["digest"] == data["digest"]:
            for index, result in saved["labels"].items():
                dashboard.review(data["rows"][int(index)], **result)
    return data


def record_review(root, data, index, fact, citation):
    dashboard.review(data["rows"][index], fact, citation)
    path = root / ("reviews-" + data["id"] + ".json")
    saved = read(path) if path.exists() else {}
    labels = saved.get("labels", {}) if saved.get("digest") == data["digest"] else {}
    labels[str(index)] = dict(fact=fact, citation=citation)
    write(path, dict(digest=data["digest"], labels=labels))
