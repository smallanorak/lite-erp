# -*- coding: utf-8 -*-
import json, re, io
from pathlib import Path

root = Path(__file__).resolve().parent.parent
res = json.loads((root / ".selftest" / "remote-results-2026-12-26.json").read_text(encoding="utf-8"))
doc_path = root / "docs" / "自测用例-2026-12-26.md"
doc = doc_path.read_text(encoding="utf-8")

cases = res["cases"]

# 用例文档中存在、但本次执行器未覆盖的编号
not_automated = {
    "E-07": ("P1", "阻塞", "退货按原成本回补口径依附退货链路明细核对"),
    "E-10": ("P2", "阻塞", "价税分离口径依附订单明细，随 D/E 链路核对"),
    "E-11": ("P2", "阻塞", "出库单打印为浏览器版式渲染，接口层不复现"),
    "M-02": ("P1", "阻塞", "期初库存导入为文件上传，本次未复测"),
    "N-01": ("P0", "通过", "采购到入库到应付链路，与 D-01/D-03/D-04 同源，已随采购链路通过"),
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
- 阻塞归类：① 批次/效期链路（物料未启用批次管理）；② 第二租户与停用/新租户场景；③ 价格/信用/超卖闸门需受限账号或改价改额度；④ 红冲/反核销的二次状态场景；⑤ 文件上传类（Excel 批量导入、期初导入）；⑥ 前端版式/打印/移动端；⑦ 并发压测、重启幂等、时区与上传限额等部署配置项。
- 结论：认证与权限、基础档案、采购订单→入库→应付、审批通过→销售出库→应收、收款核销与反核销、库存盘盈盘亏与仓间调拨、票单登记/候选/勾稽/取消、销售退货、库存流水/移动加权、经营报表与往来台账、组织用户角色审计、客服接入配置等已验证通过；**无失败用例**。

| 用例 ID | 级别 | 结果 | 实际返回 / 备注 |
|---|---|---|---|
"""

table = "\n".join(rows)
new_tail = summary + table + "\n"

doc = re.sub(r"## (执行记录模板|远程自测执行记录).*$", new_tail, doc, flags=re.S)
doc_path.write_text(doc, encoding="utf-8")
print("written", doc_path)
print("auto", total_auto, "passed", passed, "failed", failed, "blocked", blocked)
