"""Mock 游戏服务入口。

启动：uvicorn app.main:app --reload --port 8000
接口文档：http://127.0.0.1:8000/docs
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from .db import init_db
from .faults import reset as reset_faults
from .routers import admin, auth, inventory, player, quest, reward
from . import seed

app = FastAPI(
    title="Game QA Mock Server",
    version="0.1.0",
    description="游戏核心功能测试与自动化测试平台 · 被测服务",
)

for r in (auth.router, player.router, quest.router, inventory.router, reward.router, admin.router):
    app.include_router(r, prefix="/api/v1")


@app.on_event("startup")
def _startup() -> None:
    init_db()


@app.get("/health")
def health():
    return {"status": "ok"}


STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
app.mount("/ui", StaticFiles(directory=STATIC_DIR, html=True), name="ui")


@app.get("/")
def index():
    return RedirectResponse("/ui/")


@app.post("/api/v1/_reset")
def reset_all():
    """恢复初始数据并关闭所有故障开关——自动化用例的 setUp 调它。"""
    reset_faults()
    return seed.reset()
