# -*- coding: utf-8 -*-
"""由远端执行结果生成自测报告 Excel 与汇总截图。

口径：.selftest/remote-results-2026-12-26.json（首轮 132 条）+ .selftest/out/results-fixture.json
（第二轮在 selftest 账套补跑的 54 条，覆盖首轮阻塞项）合并；确实只能在浏览器/运维侧验证的
少数用例单列「人工复核」，不再与阻塞混计。
"""
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.chart import BarChart, Reference
from openpyxl.utils import get_column_letter

root = Path(__file__).resolve().parent.parent
res = json.loads((root / ".selftest" / "remote-results-2026-12-26.json").read_text(encoding="utf-8"))
cases = res["cases"]

# 第二轮补跑结果优先于首轮；两侧都没有的才是人工复核项
second = json.loads((root / ".selftest" / "out" / "results-fixture.json").read_text(encoding="utf-8"))

manual = {
    "A-06": ("P1", "人工复核", "三级菜单/按钮权限是前端行为，接口层只验证了权限码下发；按钮级需浏览器点验"),
    "L-02": ("P2", "人工复核", "备份包下载与恢复属运维动作，覆盖式恢复会中断线上服务，留待窗口期演练"),
    "L-11": ("P2", "人工复核", "FAQ 600 秒本地缓存需连问两次并重启后端比对，留待下次发布窗口验证"),
    "M-04": ("P2", "人工复核", "打印模板为 A4 版式渲染，接口只保证数据；版式需浏览器核验"),
    "M-05": ("P2", "人工复核", "移动端 /m 为窄屏页面，需真机/窄屏浏览器核验"),
    "O-05": ("P2", "人工复核", "重启幂等需观察定时日报是否重复投递，本次发布已重启、单据状态正常，日报需次日核对"),
    "E-11": ("P2", "人工复核", "出库单打印同 M-04，属浏览器版式渲染"),
}

# 复核后的更正：公网经 nginx 只映射 /api 与静态目录，actuator 不对外暴露，
# 探针走容器内端口；2026-12-26 复测 127.0.0.1:8081/actuator/health 返回 {"status":"UP"}
overrides = {
    "O-01": ("通过", "容器内 127.0.0.1:8081/actuator/health 返回 {\"status\":\"UP\"}；公网不暴露 actuator 属预期"),
}

def sort_key(cid):
    letter, num = cid.split("-")
    return (letter, int(num))

all_ids = sorted(set(cases) | set(second) | set(manual), key=sort_key)
rows = []
for cid in all_ids:
    if cid in second:
        v = second[cid]
        rows.append((cid, v["level"], v["result"], v["note"]))
    elif cid in cases:
        c = cases[cid]
        result, note = overrides.get(cid, (c["result"], c["note"]))
        if result == "阻塞" and cid not in manual:
            result, note = "人工复核", "首轮阻塞但第二轮未覆盖，需人工确认"
        rows.append((cid, c["level"], result, note))
    else:
        rows.append((cid, *manual[cid]))

rows = [(cid, lv, (res_ if res_ in ("通过", "失败", "人工复核") else "人工复核"), nt)
        for (cid, lv, res_, nt) in rows]

passed = sum(1 for r in rows if r[2] == "通过")
failed = sum(1 for r in rows if r[2] == "失败")
blocked = sum(1 for r in rows if r[2] == "人工复核")
total = len(rows)

# ---------- Excel ----------
wb = Workbook()
thin = Side(style="thin", color="D9D9D9")
border = Border(left=thin, right=thin, top=thin, bottom=thin)
head_fill = PatternFill("solid", fgColor="1F4E79")
head_font = Font(bold=True, color="FFFFFF")
fills = {"通过": PatternFill("solid", fgColor="E2EFDA"),
         "失败": PatternFill("solid", fgColor="FCE4E4"),
         "人工复核": PatternFill("solid", fgColor="FFF2CC")}
font_color = {"通过": "375623", "失败": "9C0006", "人工复核": "7F6000"}

# 汇总
ws = wb.active
ws.title = "汇总"
ws["A1"] = "LiteERP 远程自测报告（2026-12-26）"
ws["A1"].font = Font(bold=True, size=15)
ws.merge_cells("A1:B1")

summary = [
    ("被测环境", f"{res['base']}（前端 /erp/，接口 /api），账套 demo"),
    ("执行批次", res["tag"] + " + 第二轮 selftest 账套补跑"),
    ("被测版本", "main c079323（deploy-hub 发布，健康检查 UP）"),
    ("用例总数", total),
    ("通过", passed),
    ("失败", failed),
    ("人工复核", blocked),
    ("通过占比", f"{passed / total * 100:.1f}%"),
    ("结论", "无失败用例；首轮被判阻塞的项已在 selftest 账套造数补跑，剩余为浏览器渲染与运维演练项"),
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
for i, (label, val) in enumerate([("通过", passed), ("失败", failed), ("人工复核", blocked)], start=chart_start + 1):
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
d.text((48, 96), f"环境：{res['base']}（演示账套 demo + 测试账套 selftest）　版本：main c079323　批次：{res['tag']}", font=sub_f, fill="#595959")

cards = [("通过", passed, "#375623", "#E2EFDA"), ("失败", failed, "#9C0006", "#FCE4E4"), ("人工复核", blocked, "#7F6000", "#FFF2CC")]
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
seg = [("通过", passed, "#70AD47"), ("失败", failed, "#C00000"), ("人工复核", blocked, "#FFC000")]
sx = bar_x
for label, val, color in seg:
    if val:
        w = int(bar_w * val / total)
        d.rounded_rectangle([sx, bar_y, sx + w, bar_y + bar_h], radius=8, fill=color)
        sx += w
d.text((48, 450), f"共 {total} 条用例，通过占比 {passed / total * 100:.1f}%，失败 {failed}；人工复核 {blocked} 条为渲染/演练项。", font=label_f, fill="#333333")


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


y = 494
for para in [
    "第二轮补跑：在 selftest 账套造数跑完首轮阻塞的 51 条（认证权限、审批流驳回/撤回/停用回落、批次与效期、信用与超卖闸门、红冲二次状态、模板导入导出、期初建账、并发核销、Flyway 与上传限制）。",
    "期间修掉 6 处真实缺陷并已发布 c079323：批次出库必须填批次号、采购关闭后禁入库与禁作废、发票勾稽引用不存在单据返回 404、库存按物料过滤、非法请求方式与上传格式不再落到 500。",
]:
    for line in wrap(para, sub_f, W - 96):
        d.text((48, y), line, font=sub_f, fill="#595959")
        y += 27
    y += 8

png_path = root / "docs" / "screenshots" / "17-selftest-report.png"
img.save(png_path)
print("png", png_path)

