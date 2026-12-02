"""AI 辅助测试用例生成（规则引擎版，无需 API Key）。

输入：一段自然语言需求（一条一个文件或命令行传入，用 --- 分隔）。
输出：按「正向 / 异常 / 边界 / 权限 / 并发 / 幂等」六类骨架生成的用例草稿，
      并做三件事：覆盖自检、与现有用例去重、生成评审清单。

用法：
    python tools/ai_case_gen.py docs/需求示例.txt -o docs/AI用例草稿.md

说明：这里没有调用大模型。生成逻辑是可解释的模板 + 需求关键词抽取，
      目的是把「需求 → 用例」这一步的机械劳动自动化，评审仍由人做。
      如要接大模型，只需替换 `draft_cases()` 的实现，其余流程不变。
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = ROOT / "docs"

# 需求里出现这些词，认为该需求涉及对应动作
ACTION_WORDS = ["领取", "接取", "完成", "使用", "添加", "丢弃", "登录", "注册", "升级", "重置"]
LIMIT_PATTERN = re.compile(r"(\d+)\s*(个|次|条|级|金币|经验|天)")

SCENARIOS = {
    "正向": "1. 满足全部前置条件 2. 执行{action}",
    "异常": "1. 前置条件不满足（未登录/状态不对/资源不足）2. 执行{action}",
    "边界": "1. 刚好达到上限 {limit} 2. 再执行一次 {action}",
    "权限": "1. 用他人账号或过期 Token 2. 执行{action}",
    "并发": "1. 同一账号 5 个并发请求 2. 同时执行{action}",
    "幂等": "1. 连续执行两次{action} 2. 观察是否重复生效",
}

EXPECT = {
    "正向": "返回 200，业务状态与数据按需求描述变更",
    "异常": "返回 4xx 且错误码与原因一致，数据不变",
    "边界": "上限内成功、超限被拒，无越界写入",
    "权限": "返回 401/403，不泄露他人数据",
    "并发": "只应成功一次，无重复发放、无负值、无脏数据",
    "幂等": "第二次不重复生效，返回明确的冲突或幂等结果",
}


def split_requirements(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"^\s*---\s*$", text, flags=re.M)]
    return [p for p in parts if p]


def detect_action(req: str) -> str:
    for w in ACTION_WORDS:
        if w in req:
            return w
    return "操作"


def detect_limit(req: str) -> str:
    m = LIMIT_PATTERN.search(req)
    return f"{m.group(1)} {m.group(2)}" if m else "需求给定的上限"


def detect_subject(req: str) -> str:
    """取需求冒号前的短语当主题，如「每日奖励：每个账号…」→「每日奖励」。"""
    head = re.split(r"[：:，,。]", req, maxsplit=1)[0]
    head = re.sub(r"\s+", "", head)
    return head[:12] or "需求"


def draft_cases(req: str) -> list[dict]:
    """按六类骨架生成草稿。每条都带出处，方便评审时回溯。"""
    action = detect_action(req)
    limit = detect_limit(req)
    subject = detect_subject(req)
    short = re.sub(r"\s+", "", req)[:24]
    drafts = []
    for name, tpl in SCENARIOS.items():
        drafts.append({
            "需求": short,
            "类型": name,
            "标题": f"{subject}-{name}场景",
            "步骤": tpl.format(action=action, limit=limit),
            "预期": EXPECT[name],
            "优先级": "P0" if name in ("正向", "并发") else "P1",
            "状态": "待评审",
        })
    return drafts


def load_existing_titles() -> list[str]:
    titles = []
    for f in sorted(CASES_DIR.glob("cases_part*.json")):
        for c in json.loads(f.read_text(encoding="utf-8")):
            titles.append(c["title"])
    return titles


MODULE_HINTS = [
    ("奖励", ["每日奖励", "每天", "金币袋", "签到"]),
    ("任务", ["任务", "接取", "领奖", "完成"]),
    ("背包", ["背包", "道具", "丢弃", "使用道具"]),
    ("角色", ["经验", "等级", "升级"]),
    ("账号", ["登录", "注册", "密码", "账号"]),
]


def guess_module(req: str) -> str:
    """按关键词猜模块，可能猜错；猜不到或命中多个时返回空串，由调用方标「需人工映射」。"""
    hits = [m for m, words in MODULE_HINTS if any(w in req for w in words)]
    return hits[0] if len(hits) == 1 else ""


def audit_existing(req: str) -> dict:
    """看现有用例对这条需求的场景覆盖，缺口要人补，不由生成器补齐。"""
    module = guess_module(req)
    types = set()
    hit = []
    for f in sorted(CASES_DIR.glob("cases_part*.json")):
        for c in json.loads(f.read_text(encoding="utf-8")):
            if module and c["module"] == module:
                types.add(c["type"])
                hit.append(c["id"])
    missing = [t for t in ("正向", "异常", "边界", "权限", "并发") if t not in types]
    return {"module": module or "未识别（需人工映射）", "existing": len(hit),
            "types": sorted(types), "missing": missing}


def similarity(a: str, b: str) -> float:
    """字符序列相似度：比字符集合更能反映顺序与用词，仍不是语义级判断。"""
    return difflib.SequenceMatcher(None, a, b).ratio()


def mark_duplicates(drafts: list[dict], titles: list[str], threshold: float = 0.7) -> None:
    """两条规则，都是提示而不是判定：
    1) 标题高度相似（≥0.7）→ 疑似重复，必须人工确认；
    2) 主题词出现在已有标题里 → 标「同主题已有 N 条」，提醒去对照，不算重复。
    规则引擎拿不到语义，所以这里只做筛查，不宣称能自动去重。
    """
    for d in drafts:
        subject = d["标题"].split("-")[0]
        best, score = "", 0.0
        for t in titles:
            s = similarity(d["标题"], t)
            if s > score:
                best, score = t, s
        if score >= threshold:
            d["状态"] = "疑似重复"
            d["重复于"] = best
            continue
        same = [t for t in titles if subject and subject in t]
        if same:
            d["同主题"] = len(same)
            d["同主题示例"] = same[0]


def coverage_check(drafts: list[dict]) -> dict:
    """模板完整性检查：只说明六类模板都产出了草稿，不代表需求真的被覆盖。"""
    have = {d["类型"] for d in drafts}
    return {k: ("已出草稿" if k in have else "缺草稿") for k in SCENARIOS}


def to_markdown(drafts: list[dict], checks: dict[str, dict],
                audits: dict[str, dict] | None = None) -> str:
    lines = ["# AI 辅助用例草稿（规则引擎版）", "",
             "> 草稿不是用例。只有经过人工评审、补全数据与预期、并实际执行过的条目才能进用例表。",
             "> 「模板完整性检查」只确认六类模板都出了草稿，不代表需求已被覆盖；",
             "> 「现有用例对照」按关键词猜模块，标「需人工映射」时请手动确认。", ""]
    for req, cov in checks.items():
        rows = [d for d in drafts if d["需求"] == req]
        lines.append(f"## 需求：{req}")
        lines.append("")
        lines.append("模板完整性检查（不代表需求已覆盖）：" + "、".join(f"{k}{v}" for k, v in cov.items()))
        if audits and req in audits:
            a = audits[req]
            lines.append("")
            lines.append(f"现有用例对照：模块「{a['module']}」{a['existing']} 条，"
                         f"已含类型 {'/'.join(a['types'])}；缺口 {'/'.join(a['missing']) or '无'}")
        lines.append("")
        lines.append("| 类型 | 标题 | 步骤 | 预期 | 优先级 | 状态 |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for d in rows:
            status = d["状态"]
            if d.get("重复于"):
                status += f"（近似：{d['重复于']}）"
            elif d.get("同主题"):
                status += f"（同主题已有 {d['同主题']} 条，需对照）"
            lines.append(f"| {d['类型']} | {d['标题']} | {d['步骤']} | {d['预期']} | "
                         f"{d['优先级']} | {status} |")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("req_file", help="需求文本文件，多条需求用单独一行 --- 分隔")
    ap.add_argument("-o", "--out", default=str(ROOT / "docs" / "AI用例草稿.md"))
    args = ap.parse_args()

    reqs = split_requirements(Path(args.req_file).read_text(encoding="utf-8"))
    titles = load_existing_titles()

    drafts: list[dict] = []
    checks: dict[str, dict] = {}
    audits: dict[str, dict] = {}
    for req in reqs:
        rows = draft_cases(req)
        mark_duplicates(rows, titles)
        checks[rows[0]["需求"]] = coverage_check(rows)
        audits[rows[0]["需求"]] = audit_existing(req)
        drafts.extend(rows)

    out = Path(args.out)
    out.write_text(to_markdown(drafts, checks, audits), encoding="utf-8")

    dup = sum(1 for d in drafts if d["状态"] == "疑似重复")
    print(f"需求 {len(reqs)} 条 → 草稿 {len(drafts)} 条，其中疑似重复 {dup} 条")
    for req, a in audits.items():
        print(f"  [{a['module']}] {req} → 现有 {a['existing']} 条，缺口 {a['missing'] or '无'}")
    print(f"输出：{out}")


if __name__ == "__main__":
    main()
