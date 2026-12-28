"""FastAPI 服务：上传图片 → 智能体编排/流水线 → 轮询会话 → 报告与事实表。"""
from __future__ import annotations

import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import load_config, load_rules  # noqa: E402
from server.agent import API_KEY, run_agent, run_pipeline  # noqa: E402
from server.sessions import Session  # noqa: E402
from server.tools import QCTools  # noqa: E402

CFG = load_config()
RESULTS = Path(CFG["paths"]["out"]) / "server"
RESULTS.mkdir(parents=True, exist_ok=True)
VAL = Path(CFG["paths"]["val_images"])

app = FastAPI(title="表面缺陷质检智能体", version="1.0")
SESSIONS: dict[str, Session] = {}
EXECUTOR = ThreadPoolExecutor(max_workers=1)

ALLOWED = {".jpg", ".jpeg", ".png", ".bmp"}


def make_run_id(stem: str) -> str:
    """时间 + 图片名简写 + 两位标号，例如 20261203-205012_crazing_100_01。"""
    short = re.sub(r"[^0-9A-Za-z_-]+", "", stem)[:16] or "img"
    base = time.strftime("%Y%m%d-%H%M%S")
    for n in range(1, 100):
        rid = f"{base}_{short}_{n:02d}"
        if not (RESULTS / rid).exists():
            return rid
    raise RuntimeError("同名目录过多，请稍后重试")


def _run(session: Session) -> None:
    session.status = "running"
    session.event("start", "开始分析", f"{session.image_path.name} · {session.channel} · {session.mode} · conf={session.conf}")
    tools = QCTools()
    try:
        if session.mode == "pipeline":
            run_pipeline(session, tools, session.channel)
        else:
            try:
                run_agent(session, tools)
            except Exception as exc:
                session.event("fallback", "回退确定性流水线", str(exc), "warn")
                session.mode = "pipeline_fallback"
                run_pipeline(session, tools, "template")
        if not session.verification or not session.verification.get("passed"):
            raise RuntimeError("报告未通过生成后校验")
        session.status = "done"
        session.event("done", "完成", f"耗时 {int((time.time() - session.created) * 1000)} ms")
    except Exception as exc:
        session.status = "error"
        session.error = str(exc)
        session.event("error", "失败", str(exc), "error")
    finally:
        session.save()


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "agent_ready": bool(API_KEY), "model": CFG["llm"]["model"] if API_KEY else None}


@app.get("/api/samples")
def samples() -> list[dict]:
    if not VAL.exists():
        return []
    out = []
    seen = set()
    zh = {k: v["zh"] for k, v in load_rules()["classes"].items()}
    for p in sorted(VAL.glob("*.jpg")):
        cls = p.stem.rsplit("_", 1)[0]
        if cls in seen:
            continue
        seen.add(cls)
        out.append({"file": p.name, "cls": cls, "zh": zh.get(cls, cls)})
    return out


@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...), channel: str = Form("template"),
                  mode: str = Form("agent"), conf: float = Form(0.25)) -> JSONResponse:
    ext = Path(file.filename or "upload.jpg").suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(400, f"不支持的格式 {ext}，请上传 jpg/png/bmp")
    conf = min(max(conf, 0.05), 0.90)
    sid = make_run_id(Path(file.filename or "upload.jpg").stem)
    run_dir = RESULTS / sid
    run_dir.mkdir(parents=True, exist_ok=True)
    image_path = run_dir / f"input{ext}"
    image_path.write_bytes(await file.read())

    session = Session(image_path=image_path, channel=channel, mode=mode, run_dir=run_dir, id=sid, conf=conf)
    SESSIONS[sid] = session
    EXECUTOR.submit(_run, session)
    return JSONResponse({"id": sid, "output_dir": str(run_dir)})


@app.post("/api/analyze-sample")
async def analyze_sample(payload: dict) -> JSONResponse:
    name = payload.get("file", "")
    path = (VAL / name).resolve()
    if VAL.resolve() not in path.parents or not path.exists():
        raise HTTPException(404, "样例不存在")
    sid = make_run_id(path.stem)
    run_dir = RESULTS / sid
    run_dir.mkdir(parents=True, exist_ok=True)
    image_path = run_dir / path.name
    image_path.write_bytes(path.read_bytes())
    session = Session(image_path=image_path, channel=payload.get("channel", "template"),
                      mode=payload.get("mode", "agent"), run_dir=run_dir, id=sid,
                      conf=min(max(float(payload.get("conf", 0.25)), 0.05), 0.90))
    SESSIONS[sid] = session
    EXECUTOR.submit(_run, session)
    return JSONResponse({"id": sid, "output_dir": str(run_dir)})


@app.get("/api/sample-image/{name}")
def sample_image(name: str) -> FileResponse:
    path = (VAL / name).resolve()
    if VAL.resolve() not in path.parents or not path.exists():
        raise HTTPException(404, "样例不存在")
    return FileResponse(path, media_type="image/jpeg")


@app.get("/api/session/{sid}")
def session_state(sid: str) -> dict:
    s = SESSIONS.get(sid)
    if not s:
        raise HTTPException(404, "会话不存在")
    return s.snapshot()


@app.get("/api/session/{sid}/report.md", response_class=PlainTextResponse)
def report_md(sid: str) -> str:
    s = SESSIONS.get(sid)
    if not s or not s.report:
        raise HTTPException(404, "报告未生成")
    return s.report


@app.get("/api/session/{sid}/facts.json")
def facts_json(sid: str) -> JSONResponse:
    s = SESSIONS.get(sid)
    if not s or not s.facts:
        raise HTTPException(404, "事实表未生成")
    return JSONResponse({"facts": s.facts, "grading": s.grading})


@app.get("/api/session/{sid}/trace.json")
def trace_json(sid: str) -> JSONResponse:
    s = SESSIONS.get(sid)
    if not s:
        raise HTTPException(404, "会话不存在")
    return JSONResponse({"trace": s.trace, "events": s.events})


@app.get("/")
def index() -> FileResponse:
    page = ROOT / "web" / "index.html"
    if not page.exists():
        raise HTTPException(500, "前端页面缺失")
    return FileResponse(
        page,
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-store, max-age=0"},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8010)




