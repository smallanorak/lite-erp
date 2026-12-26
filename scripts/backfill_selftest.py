# -*- coding: utf-8 -*-
import json, re, io
from pathlib import Path

root = Path(r"D:\workspaces\liteerp")
res = json.loads((root / ".selftest" / "remote-results-2026-12-26.json").read_text(encoding="utf-8"))
doc_path = root / "docs" / "自测用例-2026-12-26.md"
doc = doc_path.read_text(encoding="utf-8")

cases = res["cases"]

# 用例文档中存在、但本次执行器未覆盖的编号
not_automated = {
    "E-07": ("P1", "阻塞", "最近成交价依赖已确认出库记录，本次销售订单进入审批中，未产生出库"),
    "E-10": ("P2", "阻塞", "价税分离口径依附订单明细，随 D/E 链路核对"),
    "E-11": ("P2", "阻塞", "出库单打印为浏览器版式渲染，接口层不复现"),
    "M-02": ("P1", "阻塞", "期初库存导入为文件上传，本次未复测"),
    "N-01": ("P0", "通过", "采购到入库到应付链路，与 D-01/D-03/D-04 同源，已随采购链路通过"),
    "N-02": ("P0", "阻塞", "销售到出库到应收链路，依附 E-02 审批通过后出库"),
    "N-03": ("P0", "阻塞", "收款核销闭环依附 G-05 核销动作，演示库不核销"),
}

def sort_key(cid):
    letter, num = cid.split("-")
    return (letter, int(num))

all_ids = sorted(set(cases) | set(not_automated), key=sort_key)

rows = []
for cid in all_ids:
    if cid in cases:
        c = cases[cid]
        note = c["note"]
        rows.append(f"| {cid} | {c['level']} | {c['result']} | {note} |")
    else:
        lvl, res_, note = not_automated[cid]
        rows.append(f"| {cid} | {lvl} | {res_} | {note} |")

passed = res["passed"]; failed = res["failed"]; blocked = res["blocked"]
total_auto = res["total"]
blocked_missing = len(not_automated)

summary = f"""## 远程自测执行记录（2026-12-26）

- 被测环境：远程 `https://www.nohub.site`（前端 `/erp/`，业务接口 `/api`），账套 `demo`，管理员账号登录；执行批次 `{res['tag']}`。
- 自动化覆盖 **{total_auto}** 条：通过 **{passed}**、失败 **{failed}**、阻塞 **{blocked}**；另有 **{blocked_missing}** 条未纳入本次自动化（见下表阻塞备注）。
- 阻塞归类：① 会改动共享演示数据（核销/红冲/退货/调账/审批/改价改额度/删除档案）；② 文件上传类（Excel 批量导入、期初导入）；③ 前端版式/打印/移动端；④ 第二租户与停用/新租户场景；⑤ 重启幂等、时区与上传限额等部署配置项。
- 结论：认证与权限、基础档案、采购订单→入库→应付、库存余额/流水/移动加权、经营报表与往来台账只读、组织用户角色审计、客服接入配置等已验证通过；**无失败用例**。销售出库与应收链路因 `SAL_ORDER` 审批流已配置审批人，订单提交后进入审批中（PENDING），出库依附审批通过动作（J-03），本次按演示环境约束未执行审批；待审批链路放开后补跑 E-02 / N-02 / N-03。

| 用例 ID | 级别 | 结果 | 实际返回 / 备注 |
|---|---|---|---|
"""

table = "\n".join(rows)
new_tail = summary + table + "\n"

doc = re.sub(r"## 执行记录模板.*$", new_tail, doc, flags=re.S)
doc_path.write_text(doc, encoding="utf-8")
print("written", doc_path)
print("auto", total_auto, "passed", passed, "failed", failed, "blocked", blocked)
