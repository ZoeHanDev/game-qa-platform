"""把三份 JSON 用例合并，生成带筛选、冻结、优先级配色的测试用例表。

运行：python build_cases.py
输出：测试用例.xlsx（与本脚本同目录）
"""

import json
import os

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

HERE = os.path.dirname(os.path.abspath(__file__))
PARTS = ["cases_part1.json", "cases_part2.json", "cases_part3.json"]

HEADERS = [
    ("用例ID", 15), ("模块", 8), ("功能点", 12), ("用例标题", 42), ("优先级", 8),
    ("用例类型", 9), ("前置条件", 26), ("测试步骤", 40), ("测试数据", 28),
    ("预期结果", 46), ("关联接口", 26), ("可自动化", 10), ("执行状态", 10), ("关联缺陷", 10),
]

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
BODY_FONT = Font(name="微软雅黑", size=9)
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
TOP_WRAP = Alignment(vertical="top", wrap_text=True)


def load_cases():
    cases = []
    for name in PARTS:
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            cases.extend(json.load(f))
    # 若已有自动化执行结果，则回填执行状态（以实测为准，不手填）
    exec_path = os.path.join(HERE, "execution.json")
    if os.path.exists(exec_path):
        with open(exec_path, encoding="utf-8") as f:
            results = json.load(f)
        for case in cases:
            hit = results.get(case["id"])
            if hit:
                case["status"] = hit["status"]
    return cases


def build():
    cases = load_cases()
    wb = Workbook()
    ws = wb.active
    ws.title = "测试用例"

    ws.append([h for h, _ in HEADERS])
    for idx, (_, width) in enumerate(HEADERS, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
        cell = ws.cell(row=1, column=idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = BORDER
    ws.row_dimensions[1].height = 26

    keys = ["id", "module", "feature", "title", "priority", "type", "pre", "steps", "data",
            "expected", "api", "auto", "status", "defect"]
    for r, case in enumerate(cases, start=2):
        for c, key in enumerate(keys, start=1):
            cell = ws.cell(row=r, column=c, value=case.get(key, ""))
            cell.font = BODY_FONT
            cell.alignment = TOP_WRAP
            cell.border = BORDER
        ws.row_dimensions[r].height = 34

    last = len(cases) + 1
    ws.freeze_panes = "E2"
    ws.auto_filter.ref = f"A1:N{last}"

    # 优先级着色：P0 红、P1 橙、P2 灰蓝
    for level, color in (("P0", "F8CBAD"), ("P1", "FFE699"), ("P2", "DDEBF7")):
        ws.conditional_formatting.add(
            f"E2:E{last}",
            CellIsRule(operator="equal", formula=[f'"{level}"'],
                       fill=PatternFill("solid", fgColor=color)),
        )
    # 未执行灰字、失败红字、通过绿字
    ws.conditional_formatting.add(f"M2:M{last}", FormulaRule(
        formula=['$M2="失败"'], font=Font(name="微软雅黑", size=9, color="C00000", bold=True)))
    ws.conditional_formatting.add(f"M2:M{last}", FormulaRule(
        formula=['$M2="通过"'], font=Font(name="微软雅黑", size=9, color="2E7D32", bold=True)))

    dv_status = DataValidation(type="list", formula1='"未执行,通过,失败,阻塞,不适用"', allow_blank=True)
    ws.add_data_validation(dv_status)
    dv_status.add(f"M2:M{last}")
    dv_auto = DataValidation(type="list", formula1='"是,否"', allow_blank=True)
    ws.add_data_validation(dv_auto)
    dv_auto.add(f"L2:L{last}")

    # 统计页
    st = wb.create_sheet("统计")
    st.column_dimensions["A"].width = 16
    for col in "BCDEFGH":
        st.column_dimensions[col].width = 13
    st["A1"] = "按模块统计"
    st["A1"].font = Font(name="微软雅黑", size=11, bold=True)
    header = ["模块", "用例数", "P0", "P1", "P2", "可自动化", "自动化已执行", "通过"]
    for i, h in enumerate(header, start=1):
        cell = st.cell(row=2, column=i, value=h)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center")
        cell.border = BORDER
    modules = []
    for case in cases:
        if case["module"] not in modules:
            modules.append(case["module"])
    for r, module in enumerate(modules, start=3):
        st.cell(row=r, column=1, value=module).font = BODY_FONT
        st.cell(row=r, column=2, value=f'=COUNTIF(测试用例!$B:$B,$A{r})')
        for c, level in ((3, "P0"), (4, "P1"), (5, "P2")):
            st.cell(row=r, column=c,
                    value=f'=COUNTIFS(测试用例!$B:$B,$A{r},测试用例!$E:$E,"{level}")')
        st.cell(row=r, column=6, value=f'=COUNTIFS(测试用例!$B:$B,$A{r},测试用例!$L:$L,"是")')
        st.cell(row=r, column=7,
                value=f'=COUNTIFS(测试用例!$B:$B,$A{r},测试用例!$M:$M,"通过")'
                      f'+COUNTIFS(测试用例!$B:$B,$A{r},测试用例!$M:$M,"失败")')
        st.cell(row=r, column=8, value=f'=COUNTIFS(测试用例!$B:$B,$A{r},测试用例!$M:$M,"通过")')
        for c in range(1, 9):
            st.cell(row=r, column=c).border = BORDER
            st.cell(row=r, column=c).alignment = Alignment(horizontal="center")
            if c > 1:
                st.cell(row=r, column=c).font = BODY_FONT
    total_row = len(modules) + 3
    st.cell(row=total_row, column=1, value="合计").font = Font(name="微软雅黑", size=10, bold=True)
    for c in range(2, 9):
        col = get_column_letter(c)
        st.cell(row=total_row, column=c, value=f"=SUM({col}3:{col}{total_row - 1})")
        st.cell(row=total_row, column=c).font = Font(name="微软雅黑", size=10, bold=True)
        st.cell(row=total_row, column=c).alignment = Alignment(horizontal="center")
        st.cell(row=total_row, column=c).border = BORDER

    info = wb.create_sheet("说明")
    info.column_dimensions["A"].width = 110
    lines = [
        "游戏核心功能测试与自动化测试平台 · 测试用例表",
        "",
        "被测服务：本地 Mock 游戏服务（FastAPI + SQLite），接口文档 http://127.0.0.1:8000/docs",
        "用例来源：按接口契约与业务状态机逐条推导，覆盖正向、异常、边界、并发、权限五类",
        "优先级定义：P0 主流程与资金/资产安全，必须每次回归；P1 重要分支；P2 体验与健壮性",
        "执行状态：未执行 / 通过 / 失败 / 阻塞 / 不适用，执行后人工或脚本回填",
        "关联缺陷：与 docs/缺陷记录.md 中的缺陷编号对应，用于验证缺陷修复后回归是否通过",
        "可自动化：是 = 已纳入 pytest 接口自动化；否 = 需人工或环境操作（如数据库核验、服务重启）",
        "",
        "注意：用例中的数字（容量 50、升级 100 经验、单次上限 1000、等级上限 60、锁定阈值 5 次）",
        "均以当前服务实现为准；服务配置变化时须同步修订用例。",
    ]
    for i, text in enumerate(lines, start=1):
        cell = info.cell(row=i, column=1, value=text)
        cell.font = Font(name="微软雅黑", size=10, bold=(i == 1))
        cell.alignment = Alignment(wrap_text=True, vertical="top")

    out = os.path.join(HERE, "测试用例.xlsx")
    wb.save(out)
    print(f"saved {out}  cases={len(cases)}  modules={len(modules)}")
    from collections import Counter
    print(Counter(c["priority"] for c in cases))
    print(Counter(c["type"] for c in cases))


if __name__ == "__main__":
    build()
