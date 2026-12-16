from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from openai import APIError, OpenAI
from starlette.concurrency import run_in_threadpool

from app.agent.loop import ask_preview
from app.api.evaluations import router as evaluation_router
from app.api.schemas import AskRequest
from app.core.config import load_client_config
from app.core.request_log import current_request_id, save_request_log
from app.tools.preview import preview_demo

app = FastAPI()
app.include_router(evaluation_router)
HOME_PAGE = Path(__file__).resolve().parents[2] / "frontend" / "index.html"


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(HOME_PAGE, media_type="text/html", headers={"X-Desktop-Agent": "desktop-agent"})


@app.middleware("http")
async def trace_ask(request: Request, call_next):
    if request.method != "POST" or request.url.path != "/ask":
        return await call_next(request)

    request_id = uuid4().hex
    token = current_request_id.set(request_id)
    start = perf_counter()
    status = 500
    try:
        await run_in_threadpool(save_request_log, {"stage": "received"})
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        try:
            await run_in_threadpool(save_request_log, {
                "stage": "finished",
                "http_status": status,
                "elapsed_seconds": round(perf_counter() - start, 3),
            })
        finally:
            current_request_id.reset(token)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/model-status")
def model_status():
    try:
        load_client_config()
    except ValueError as error:
        return {
            "configured": False,
            "message": str(error),
        }

    return {
        "configured": True,
        "message": "模型配置已填写，实际连接情况需提问验证",
    }


@app.get("/preview")
def preview():
    return preview_demo()


@app.post("/ask")
def ask(request: AskRequest):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="question 不能为空")

    try:
        config = load_client_config()
    except ValueError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error

    try:
        with OpenAI(**config) as client:
            answer, results = ask_preview(client, question)
    except APIError as error:
        raise HTTPException(status_code=502, detail="模型服务请求失败") from error
    except ValueError as error:
        raise HTTPException(status_code=502, detail="模型未返回可用回答") from error

    return {"answer": answer, "tool_results": results}
