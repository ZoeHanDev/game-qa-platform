import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(r"D:\实习\投递企业\心动游戏\游戏测试项目")
OUT = ROOT / "docs" / "images"
OUT.mkdir(parents=True, exist_ok=True)

port = "8123"
env_extra = {"GAMEQA_DB": str(ROOT / "server" / "data" / "shot.db")}
import os
env = {**os.environ, **env_extra, "PYTHONIOENCODING": "utf-8"}

proc = subprocess.Popen(
    [sys.executable, "-m", "uvicorn", "app.main:app", "--port", port],
    cwd=str(ROOT / "server"), env=env,
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
)
base = f"http://127.0.0.1:{port}"
for _ in range(60):
    try:
        urllib.request.urlopen(base + "/health", timeout=1)
        break
    except Exception:
        time.sleep(0.5)
else:
    proc.terminate()
    raise SystemExit("server not ready")

try:
    # 灌种子数据（reset 会关闭全部开关并重建 tester 账号）
    req = urllib.request.Request(base + "/api/v1/_reset", method="POST")
    urllib.request.urlopen(req, timeout=10).read()

    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        # 1) 架构图
        pg = browser.new_page(viewport={"width": 1320, "height": 860}, device_scale_factor=2)
        pg.goto((ROOT / "docs" / "diagram.html").as_uri())
        pg.wait_for_timeout(400)
        pg.screenshot(path=str(OUT / "01_架构图.png"), full_page=True)
        pg.close()

        # 2) UI 页面（登录后完成一次领奖）
        pg = browser.new_page(viewport={"width": 1280, "height": 880}, device_scale_factor=2)
        pg.goto(base + "/ui/")
        pg.fill("[data-testid='username']", "tester")
        pg.fill("[data-testid='password']", "Passw0rd1")
        pg.click("[data-testid='login-btn']")
        pg.wait_for_function(
            "() => document.querySelector(\"[data-testid='player-level']\").textContent.trim() !== '-'"
        )
        pg.click("[data-testid='quest-1-accept']")
        pg.wait_for_timeout(300)
        pg.click("[data-testid='quest-1-complete']")
        pg.wait_for_timeout(300)
        pg.click("[data-testid='quest-1-claim']")
        pg.wait_for_timeout(700)
        pg.screenshot(path=str(OUT / "02_UI页面.png"), full_page=True)
        pg.close()

        # 3) 测试报告（展开明细，截取表格前若干行）
        pg = browser.new_page(viewport={"width": 1280, "height": 760}, device_scale_factor=2)
        pg.goto((ROOT / "docs" / "测试报告.html").as_uri())
        pg.wait_for_timeout(500)
        try:
            pg.click("text=Show all details", timeout=5000)
            pg.wait_for_timeout(800)
        except Exception:
            pass
        pg.screenshot(path=str(OUT / "03_测试报告.png"))
        pg.close()

        browser.close()
finally:
    proc.terminate()

print("shots:", [p.name for p in sorted(OUT.glob("*.png"))])
