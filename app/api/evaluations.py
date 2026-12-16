"""Single-process background evaluation for the loopback desktop application."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Lock, Thread
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from openai import OpenAI
from pydantic import BaseModel, ConfigDict

from app.core.config import load_client_config
from evals import dashboard, report_store


BASE = Path(__file__).resolve().parents[2]
ROOT = BASE / "reports"
_lock = Lock()
_current = None
_stop = Event()


def local_request(request: Request):
    origin = request.headers.get("origin")
    if (
        request.url.hostname not in {"localhost", "127.0.0.1", "::1", "testserver"}
        or (origin and origin != str(request.base_url).rstrip("/"))
        or request.headers.get("sec-fetch-site") == "cross-site"
    ):
        raise HTTPException(403, "请从本地助手页面使用评测")


router = APIRouter(dependencies=[Depends(local_request)])


@router.get("/evaluations.js", include_in_schema=False)
def javascript():
    return FileResponse(
        BASE / "frontend/evaluations.js", media_type="application/javascript"
    )


@router.get("/evaluations.css", include_in_schema=False)
def stylesheet():
    return FileResponse(BASE / "frontend/evaluations.css", media_type="text/css")


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    suite: str
    mode: str
    cases: list[str] | None = None
    confirm: bool = False


class Label(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    index: int
    fact: bool
    citation: bool | None = None


@router.get("/api/evals")
def catalog():
    with _lock:
        return dict(
            suites=dashboard.public_suites(),
            modes=dashboard.MODES,
            active=_current,
            reports=report_store.listing(ROOT, _current),
        )


def _worker(job, tasks, path, config):
    global _current
    try:
        with ExitStack() as stack:
            pool = client = None
            if job["mode"] == "cascade":
                pool = stack.enter_context(ThreadPoolExecutor(max_workers=2))
                client = stack.enter_context(OpenAI(**config))
            for case, mode in tasks:
                if _stop.is_set():
                    break
                try:
                    row = dashboard.collect(case, mode, config, pool, client)
                except Exception as exc:
                    row = dashboard.error_row(case, mode, type(exc).__name__)
                job["rows"].append(row)
                report_store.write(path, job)
            job["state"] = "done" if len(job["rows"]) == len(tasks) else "stopped"
    except Exception as exc:
        job.update(state="error", message="运行中断 · " + type(exc).__name__)
    finally:
        with _lock:
            try:
                report_store.write(path, job)
            finally:
                _current = None


@router.post("/api/evals", status_code=202)
def start(body: Selection):
    global _current
    try:
        title, tasks = dashboard.schedule(body.suite, body.mode, body.cases)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    config = None
    if body.mode != "offline":
        if not body.confirm:
            raise HTTPException(422, "请先确认在线请求和费用")
        try:
            config = load_client_config()
        except ValueError as exc:
            raise HTTPException(503, "请先在智能问答页检查模型配置") from exc
    key = uuid4().hex
    job = dict(
        id=key,
        title=title,
        mode=body.mode,
        suite=body.suite,
        created=datetime.now(timezone.utc).isoformat(),
        state="running",
        planned=len(tasks),
        rows=[],
    )
    path = ROOT / ("web-" + key + ".json")
    with _lock:
        if _current:
            raise HTTPException(409, "已有一批评测正在运行")
        report_store.write(path, job)
        _stop.clear()
        _current = key
        try:
            Thread(target=_worker, args=(job, tasks, path, config), daemon=True).start()
        except RuntimeError as exc:
            _current = None
            raise HTTPException(503, "评测任务启动失败") from exc
    return {"id": key}


def _get(key):
    try:
        result = report_store.get(ROOT, key, _current)
    except FileNotFoundError as exc:
        raise HTTPException(404, "找不到这份报告") from exc
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
    ) as exc:
        raise HTTPException(422, "报告不完整、格式不支持或题集已变更") from exc
    if key == _current and _stop.is_set():
        result["state"] = "stopping"
    return result


@router.get("/api/evals/{key}")
def result(key: str):
    with _lock:
        return dashboard.report(_get(key))


@router.post("/api/evals/{key}/stop")
def stop(key: str):
    with _lock:
        if key != _current:
            raise HTTPException(409, "该任务已结束")
        _stop.set()
    return {"state": "stopping"}


@router.post("/api/evals/{key}/review")
def review(key: str, label: Label):
    with _lock:
        data = _get(key)
        if key == _current:
            raise HTTPException(409, "请等待评测结束")
        if not 0 <= label.index < len(data["rows"]):
            raise HTTPException(422, "题号超出范围")
        try:
            report_store.record_review(
                ROOT, data, label.index, label.fact, label.citation
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return dashboard.report(data)
