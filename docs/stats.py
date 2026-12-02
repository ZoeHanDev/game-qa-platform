"""统计执行结果，输出测试总结需要的真实数字。"""

import json
import os
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))

cases = []
for name in ("cases_part1.json", "cases_part2.json", "cases_part3.json"):
    cases.extend(json.load(open(os.path.join(HERE, name), encoding="utf-8")))

path = os.path.join(HERE, "execution.json")
results = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}

ids = {c["id"] for c in cases}
executed = set(results) & ids
print(f"用例总数 {len(cases)}，已自动化执行 {len(executed)}，覆盖率 {len(executed)/len(cases):.1%}")
status = Counter(results[i]["status"] for i in executed)
print("执行结果", dict(status))
for lv in ("P0", "P1", "P2"):
    sub = [c for c in cases if c["priority"] == lv]
    ex = [c for c in sub if c["id"] in executed]
    print(f"{lv} 总 {len(sub)}，已执行 {len(ex)}")
print("标记可自动化", sum(1 for c in cases if c["auto"] == "是"))
print("未执行用例", sorted(ids - executed))
print("失败用例", [k for k, v in results.items() if v["status"] != "通过"])
durs = [v["duration"] for v in results.values()]
print(f"用例平均耗时 {sum(durs)/len(durs):.3f}s，总耗时 {sum(durs):.1f}s")
print("按模块执行情况", dict(Counter(c["module"] for c in cases if c["id"] in executed)))
