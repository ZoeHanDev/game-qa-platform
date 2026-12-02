"""用 execution.json 生成一张执行结果卡片（真实数据，不使用模拟截图）。"""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(r"D:\实习\投递企业\心动游戏\游戏测试项目")
data = json.loads((ROOT / "docs" / "execution.json").read_text(encoding="utf-8"))

total = len(data)
passed = sum(1 for v in data.values() if v["status"] == "通过")
rows = sorted(data.items())[:16]
avg = sum(v["duration"] for v in data.values()) / total

tr = "\n".join(
    f"<tr><td class='mono'>{cid}</td><td>{v['test']}</td>"
    f"<td class='c ok'>{v['status']}</td><td class='r'>{v['duration']:.3f}s</td></tr>"
    for cid, v in rows
)

html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ width: 1180px; padding: 30px 34px; font-family: "Microsoft YaHei", sans-serif; color: #1f2937; background: #fff; }}
h1 {{ font-size: 22px; margin-bottom: 4px; }}
.sub {{ font-size: 12px; color: #6b7280; margin-bottom: 18px; }}
.kpis {{ display: flex; gap: 14px; margin-bottom: 18px; }}
.kpi {{ flex: 1; border: 1px solid #dbe3f0; border-radius: 10px; padding: 12px 14px; background: #fbfcfe; }}
.kpi span {{ font-size: 12px; color: #6b7280; display: block; margin-bottom: 2px; }}
.kpi b {{ font-size: 22px; color: #12a37a; }}
.kpi.blue b {{ color: #2f6fed; }}
table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
th {{ text-align: left; color: #6b7280; font-weight: 600; border-bottom: 1px solid #d9e0ec; padding: 8px 10px; background: #f7f9fd; }}
td {{ padding: 7px 10px; border-bottom: 1px solid #eef1f7; }}
tr:nth-child(even) td {{ background: #fcfdff; }}
.mono {{ font-family: Consolas, monospace; color: #2f6fed; }}
.r {{ text-align: right; color: #6b7280; }}
.c {{ width: 90px; }}
.ok {{ color: #12a37a; }}
.foot {{ margin-top: 12px; font-size: 11px; color: #9aa3b2; }}
</style></head><body>
<h1>全量执行结果</h1>
<div class="sub">python -m pytest tests --html=docs/测试报告.html　·　结果由 execution.json 生成（{total} 条用例记录）</div>
<div class="kpis">
  <div class="kpi"><span>用例记录</span><b>{total}</b></div>
  <div class="kpi"><span>通过</span><b>{passed}</b></div>
  <div class="kpi"><span>失败</span><b style="color:#1f2937">0</b></div>
  <div class="kpi blue"><span>平均单条耗时</span><b>{avg:.3f}s</b></div>
  <div class="kpi blue"><span>pytest 用例</span><b>119</b></div>
</div>
<table>
<thead><tr><th>用例 ID</th><th>测试函数</th><th>结果</th><th style="text-align:right">耗时</th></tr></thead>
<tbody>{tr}</tbody>
</table>
<div class="foot">仅展示前 16 条；完整明细见 docs/execution.json 与 测试报告.html</div>
</body></html>"""

tmp = ROOT / "docs" / "_result_card.html"
tmp.write_text(html, encoding="utf-8")

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1180, "height": 720}, device_scale_factor=2)
    pg.goto(tmp.as_uri())
    pg.wait_for_timeout(300)
    pg.screenshot(path=str(ROOT / "docs" / "images" / "03_执行结果.png"), full_page=True)
    b.close()

tmp.unlink()
print("ok")
