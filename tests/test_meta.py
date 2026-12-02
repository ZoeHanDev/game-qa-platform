"""用例表与自动化映射的一致性检查（防止统计口径和代码脱节）。"""

import glob
import json
from pathlib import Path

from conftest import CASE_MAP

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "docs"


def load_cases():
    rows = []
    for f in sorted(glob.glob(str(CASES / "cases_part*.json"))):
        rows.extend(json.loads(Path(f).read_text(encoding="utf-8")))
    return rows


def test_every_automatable_case_is_mapped():
    rows = load_cases()
    auto = {c["id"] for c in rows if c["auto"] == "是"}
    mapped = {cid for ids in CASE_MAP.values() for cid in ids}
    assert auto - mapped == set(), f"用例表标了可自动化但没有测试：{sorted(auto - mapped)}"
    assert mapped - auto == set(), f"测试映射了用例表里不存在或标为人工的 ID：{sorted(mapped - auto)}"


def test_case_ids_are_unique():
    rows = load_cases()
    ids = [c["id"] for c in rows]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    assert dup == [], f"用例 ID 重复：{dup}"
