from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(r"D:\实习\投递企业\心动游戏\游戏测试项目")
OUT = Path(r"D:\实习\投递企业\心动游戏\项目材料")
OUT.mkdir(parents=True, exist_ok=True)

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page()
    pg.goto((ROOT / "docs" / "演示材料.html").as_uri())
    pg.wait_for_timeout(500)
    pg.pdf(path=str(OUT / "游戏测试项目_演示材料.pdf"), format="A4", print_background=True,
           margin={"top": "0", "bottom": "0", "left": "0", "right": "0"})
    b.close()

src = ROOT / "docs" / "images"
for p in sorted(src.glob("*.png")):
    (OUT / p.name).write_bytes(p.read_bytes())

print(sorted(p.name for p in OUT.iterdir()))
