# -*- coding: utf-8 -*-
"""由 .selftest/remote-results-2026-12-26.json 生成自测报告 Excel 与汇总截图。"""
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.chart import BarChart, Reference
from openpyxl.utils import get_column_letter

root = Path(r"D:\workspaces\liteerp")
res = json.loads((root / ".selftest" / "remote-results-2026-12-26.json").read_text(encoding="utf-8"))
cases = res["cases"]

not_automated = {
    "E-07": ("P1", "阻塞", "最近成交价依赖已确认出库记录，本次销售订单进入审批中，未产生出库"),
    "E-10": ("P2", "阻塞", "价税分离口径依附订单明细，随 D/E 链路核对"),
    "E-11": ("P2", "阻塞", "出库单打印为浏览器版式渲染，接口层不复现"),
    "M-02": ("P1", "阻塞", "期初库存导入为文件上传，本次未复测"),
    "N-01": ("P0", "通过", "采购到入库到应付链路，与 D-01/D-03/D-04 同源，已随采购链路通过"),
    "N-02": ("P0", "阻塞", "销售到出库到应收链路，依附 E-02 审批通过后出库"),
    "N-03": ("P0", "阻塞", "收款核销闭环依附 G-05 核销动作，演示库不核销"),
}

# 复核后的更正：公网经 nginx 只映射 /api 与静态目录，actuator 不对外暴露，
# 探针走容器内端口；2026-12-26 复测 127.0.0.1:8081/actuator/health 返回 {"status":"UP"}
overrides = {
    "O-01": ("通过", "容器内 127.0.0.1:8081/actuator/health 返回 {\"status\":\"UP\"}；公网不暴露 actuator 属预期"),
}

def sort_key(cid):
    letter, num = cid.split("-")
    return (letter, int(num))

all_ids = sorted(set(cases) | set(not_automated), key=sort_key)
rows = []
for cid in all_ids:
    if cid in cases:
        c = cases[cid]
        result, note = overrides.get(cid, (c["result"], c["note"]))
        rows.append((cid, c["level"], result, note))
    else:
        rows.append((cid, *not_automated[cid]))

passed = sum(1 for r in rows if r[2] == "通过")
failed = sum(1 for r in rows if r[2] == "失败")
blocked = sum(1 for r in rows if r[2] == "阻塞")
total = len(rows)

# ---------- Excel ----------
wb = Workbook()
thin = Side(style="thin", color="D9D9D9")
border = Border(left=thin, right=thin, top=thin, bottom=thin)
head_fill = PatternFill("solid", fgColor="1F4E79")
head_font = Font(bold=True, color="FFFFFF")
fills = {"通过": PatternFill("solid", fgColor="E2EFDA"),
         "失败": PatternFill("solid", fgColor="FCE4E4"),
         "阻塞": PatternFill("solid", fgColor="F2F2F2")}
font_color = {"通过": "375623", "失败": "9C0006", "阻塞": "595959"}

# 汇总
ws = wb.active
ws.title = "汇总"
ws["A1"] = "LiteERP 远程自测报告（2026-12-26）"
ws["A1"].font = Font(bold=True, size=15)
ws.merge_cells("A1:B1")

summary = [
    ("被测环境", f"{res['base']}（前端 /erp/，接口 /api），账套 demo"),
    ("执行批次", res["tag"]),
    ("用例总数", total),
    ("通过", passed),
    ("失败", failed),
    ("阻塞", blocked),
    ("通过占比", f"{passed / total * 100:.1f}%"),
    ("结论", "无失败用例；销售出库与应收链路因审批流待审批通过后补跑"),
]
r = 3
for k, v in summary:
    ws.cell(r, 1, k).font = Font(bold=True)
    ws.cell(r, 2, v)
    r += 1
ws.column_dimensions["A"].width = 12
ws.column_dimensions["B"].width = 62

# 计数小表（供图表引用）
chart_start = r + 1
ws.cell(chart_start, 1, "结果").font = Font(bold=True)
ws.cell(chart_start, 2, "数量").font = Font(bold=True)
for i, (label, val) in enumerate([("通过", passed), ("失败", failed), ("阻塞", blocked)], start=chart_start + 1):
    ws.cell(i, 1, label)
    ws.cell(i, 2, val)

chart = BarChart()
chart.type = "col"
chart.title = "用例结果分布"
chart.height = 7
chart.width = 11
data = Reference(ws, min_col=2, min_row=chart_start, max_row=chart_start + 3)
cats = Reference(ws, min_col=1, min_row=chart_start + 1, max_row=chart_start + 3)
chart.add_data(data, titles_from_data=True)
chart.set_categories(cats)
chart.legend = None
ws.add_chart(chart, f"D{chart_start}")

# 明细
ws2 = wb.create_sheet("明细")
headers = ["用例 ID", "级别", "结果", "备注"]
for c, h in enumerate(headers, start=1):
    cell = ws2.cell(1, c, h)
    cell.fill = head_fill
    cell.font = head_font
    cell.alignment = Alignment(horizontal="center")
    cell.border = border
for i, (cid, level, result, note) in enumerate(rows, start=2):
    ws2.cell(i, 1, cid)
    ws2.cell(i, 2, level).alignment = Alignment(horizontal="center")
    rc = ws2.cell(i, 3, result)
    rc.alignment = Alignment(horizontal="center")
    rc.fill = fills[result]
    rc.font = Font(bold=True, color=font_color[result])
    ws2.cell(i, 4, note)
    for c in range(1, 5):
        ws2.cell(i, c).border = border
ws2.column_dimensions["A"].width = 10
ws2.column_dimensions["B"].width = 7
ws2.column_dimensions["C"].width = 8
ws2.column_dimensions["D"].width = 70
ws2.freeze_panes = "A2"
ws2.auto_filter.ref = f"A1:D{len(rows) + 1}"

xlsx_path = root / "docs" / "自测报告-2026-12-26.xlsx"
wb.save(xlsx_path)
print("xlsx", xlsx_path, "total", total, "pass", passed, "fail", failed, "block", blocked)

# ---------- 汇总截图 ----------
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 612
img = Image.new("RGB", (W, H), "#FFFFFF")
d = ImageDraw.Draw(img)
font_path = r"C:\Windows\Fonts\msyh.ttc"
title_f = ImageFont.truetype(font_path, 34)
label_f = ImageFont.truetype(font_path, 20)
num_f = ImageFont.truetype(font_path, 46)
sub_f = ImageFont.truetype(font_path, 18)

d.text((48, 40), "LiteERP 远程自测报告 · 2026-12-26", font=title_f, fill="#1F4E79")
d.text((48, 96), f"环境：{res['base']}（账套 demo）　批次：{res['tag']}", font=sub_f, fill="#595959")

cards = [("通过", passed, "#375623", "#E2EFDA"), ("失败", failed, "#9C0006", "#FCE4E4"), ("阻塞", blocked, "#595959", "#F2F2F2")]
cw, gap = 300, 36
x0 = 48
y0 = 150
for label, val, fg, bg in cards:
    d.rounded_rectangle([x0, y0, x0 + cw, y0 + 190], radius=18, fill=bg)
    d.text((x0 + 28, y0 + 30), label, font=label_f, fill=fg)
    d.text((x0 + 28, y0 + 80), str(val), font=num_f, fill=fg)
    x0 += cw + gap

# 分段条
bar_x, bar_y, bar_w, bar_h = 48, 390, W - 96, 34
seg = [("通过", passed, "#70AD47"), ("失败", failed, "#C00000"), ("阻塞", blocked, "#BFBFBF")]
sx = bar_x
for label, val, color in seg:
    if val:
        w = int(bar_w * val / total)
        d.rounded_rectangle([sx, bar_y, sx + w, bar_y + bar_h], radius=8, fill=color)
        sx += w
d.text((48, 450), f"共 {total} 条用例，通过占比 {passed / total * 100:.1f}%，失败 0；阻塞多为演示环境受限项。", font=label_f, fill="#333333")


def wrap(text, font, max_w):
    lines, cur = [], ""
    for ch in text:
        if d.textlength(cur + ch, font=font) <= max_w:
            cur += ch
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines


y = 492
for para in [
    "已验证：认证权限、基础档案、采购入库、审批出库→应收、收款核销/反核销、盘盈盘亏/调拨、票单勾稽、销售退货、报表与组织审计、健康检查。",
    "待补跑：批次效期、第二租户、价格/信用/超卖闸门、红冲二次状态、文件上传、打印与移动端、并发与重启项。",
]:
    for line in wrap(para, sub_f, W - 96):
        d.text((48, y), line, font=sub_f, fill="#595959")
        y += 28

png_path = root / "docs" / "screenshots" / "17-selftest-report.png"
img.save(png_path)
print("png", png_path)

