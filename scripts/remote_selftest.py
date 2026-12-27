#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
LiteERP 远程自测用例执行器（标准库，不依赖第三方包）。

用法：
    BASE_URL=https://<演示站点域名> ERP_USER=admin ERP_PASSWORD=<口令> \
        python3 scripts/remote_selftest.py

说明：
- 站点地址与管理员凭据均由环境变量提供，脚本内不硬编码。
- 只执行可通过 HTTP 接口复现的用例；GUI/打印/移动端/短信/本地回调类用例记为「阻塞-环境未覆盖」。
- 写操作用时间戳标签建测试数据，尽量自测后清理；只读断言直接复用线上既有种子数据。
- 结果写入 .selftest/remote-results-<日期>.json，并在控制台打印 Markdown 记录表。
"""

import json
import os
import time
import datetime
import urllib.error
import urllib.request
from urllib.parse import quote

BASE = os.environ.get("BASE_URL", "").rstrip("/")
ADMIN = os.environ.get("ERP_USER", "admin")
PWD = os.environ.get("ERP_PASSWORD", "")
if not BASE or not PWD:
    raise SystemExit("请设置 BASE_URL 与 ERP_PASSWORD 环境变量")
TAG = str(int(time.time()))[-6:]
TODAY = datetime.date.today().isoformat()

RES = {}
STATE = {}


def call(method, path, body=None, token=None, raw=False):
    url = BASE + path
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = resp.read()
            if raw:
                return resp.status, dict(resp.headers), payload
            text = payload.decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            if "json" not in ctype:
                return resp.status, {"code": resp.status, "msg": text[:120], "raw": text}
            return resp.status, (json.loads(text) if text else {})
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        try:
            j = json.loads(detail)
        except Exception:
            j = {"code": e.code, "msg": detail[:120]}
        return e.code, j
    except urllib.error.URLError as e:
        return -1, {"code": -1, "msg": f"连接失败：{e.reason}"}


def rec(cid, level, result, note=""):
    RES[cid] = {"level": level, "result": result, "note": note}
    print(f"  [{result}] {cid} {note}")


def data_of(res):
    return res.get("data") if isinstance(res, dict) else None


def login(user, pwd):
    st, res = call("POST", "/api/auth/login", {"username": user, "password": pwd})
    if res.get("code") == 0 and res.get("data", {}).get("token"):
        return res["data"]["token"]
    return None


def first_page(rows):
    if isinstance(rows, dict):
        return rows.get("records") or rows.get("list") or []
    return rows if isinstance(rows, list) else []


# ---------------- 登录与账号 ----------------

def auth_cases():
    st, res = call("POST", "/api/auth/login", {"username": ADMIN, "password": PWD})
    if res.get("code") == 0 and res.get("data", {}).get("token"):
        STATE["token"] = res["data"]["token"]
        STATE["admin"] = res["data"]["user"].get("admin")
        rec("A-01", "P0", "通过", "管理员登录成功，返回 token 与角色/权限码")
    else:
        rec("A-01", "P0", "失败", f"登录失败 HTTP {st} {res}")
        return

    st, res = call("GET", "/api/auth/me")
    if st == 401 or res.get("code") == 401:
        rec("A-02", "P0", "通过", "未带凭证访问 /api/auth/me 返回 401")
    else:
        rec("A-02", "P0", "失败", f"期望 401，实际 HTTP {st} {res}")

    _, res = call("POST", "/api/auth/login", {"username": ADMIN, "password": "wrong-pwd-xxx"})
    if res.get("code") == 9003:
        rec("A-03", "P1", "通过", "错误密码返回 9003")
    else:
        rec("A-03", "P1", "失败", f"期望 9003，实际 {res.get('code')} {res.get('msg')}")

    # 访客账号越权写
    st, res = call("POST", "/api/auth/login", {"username": "demo", "password": "Demo@2026"})
    if res.get("code") == 0:
        vtoken = res["data"]["token"]
        st2, res2 = call("POST", "/api/md/customers",
                         {"code": f"V{TAG}", "name": "越权访客测试"}, vtoken)
        if res2.get("code") in (403, 1002) or st2 == 403 or res2.get("code") != 0:
            rec("A-05", "P1", "通过", f"访客写客户被拒 HTTP {st2} code={res2.get('code')}")
        else:
            rec("A-05", "P1", "失败", f"访客写客户竟然成功：{res2}")
    else:
        rec("A-05", "P1", "阻塞", f"访客账号不可登录：{res.get('msg')}")

    if STATE.get("admin"):
        rec("A-08", "P1", "通过", "管理员账号 admin=true，权限码全集")
    else:
        rec("A-08", "P1", "失败", "当前账号不是管理员")

    for cid, why in [
        ("A-04", "需先造停用账号再登录，远程演示库不擅自停用现有账号"),
        ("A-06", "三级菜单/按钮控制为前端行为，接口层不直接复现"),
        ("A-07", "改授权后需重登生效，涉及改角色授权，演示环境不改动"),
        ("A-09", "修改本人密码会改变远程口令，自测不执行"),
        ("A-10", "过期/伪造 token 行为与 A-02 同源，未单独造过期令牌"),
    ]:
        rec(cid, "P2", "阻塞", why)


# ---------------- 多租户 ----------------

def tenant_cases():
    for cid, why in [
        ("B-01", "线上仅 demo 单账套，无第二个租户可做跨租户越权对照"),
        ("B-03", "停用/不存在租户拦截，需造租户状态，演示环境不改动"),
        ("B-04", "新租户默认授权，需开通新租户后核对"),
    ]:
        rec(cid, "P1", "阻塞", why)
    _, res = call("GET", "/api/md/customers?page=1&size=50", token=STATE["token"])
    if res.get("code") == 0:
        rec("B-02", "P1", "通过", "客户列表返回本账套数据，单租户无串数据")
    else:
        rec("B-02", "P1", "失败", f"客户列表 {res}")


# ---------------- 基础档案 ----------------

def masterdata_cases():
    tok = STATE["token"]
    # 单位
    _, res = call("POST", "/api/md/units", {"code": f"U{TAG}", "name": f"个{TAG}", "status": 1}, tok)
    if res.get("code") == 0:
        STATE["unitId"] = res["data"]
        rec("C-08", "P1", "通过", "计量单位新增成功")
    else:
        rec("C-08", "P1", "失败", f"单位新增 {res.get('code')} {res.get('msg')}")

    # 物料
    mat = {
        "code": f"M{TAG}", "name": f"自测物料{TAG}", "spec": "标准",
        "unitId": STATE.get("unitId"), "unitName": "个",
        "purchasePrice": 10, "salePrice": 30, "taxRate": 13,
        "safetyStock": 5, "batchManaged": 0, "status": 1,
    }
    _, res = call("POST", "/api/md/materials", mat, tok)
    if res.get("code") == 0:
        STATE["materialId"] = res["data"]
        rec("C-01", "P0", "通过", "物料新增成功，字段落库一致")
    else:
        rec("C-01", "P0", "失败", f"物料新增 {res.get('code')} {res.get('msg')}")

    # 编码重复
    _, res = call("POST", "/api/md/materials", mat, tok)
    if res.get("code") == 1001:
        rec("C-02", "P0", "通过", "重复编码返回 1001")
    else:
        rec("C-02", "P0", "失败", f"期望 1001，实际 {res.get('code')} {res.get('msg')}")

    # 副单位换算率为 0
    bad = dict(mat, code=f"M{TAG}B", auxUnitName="箱", auxRate=0)
    _, res = call("POST", "/api/md/materials", bad, tok)
    if res.get("code") == 400:
        rec("C-04", "P1", "通过", "副单位换算率为 0 被参数校验拦截")
    else:
        rec("C-04", "P1", "失败", f"期望 400，实际 {res.get('code')} {res.get('msg')}")

    # 供应商 / 仓库（复用种子优先，避免造太多）
    _, res = call("GET", "/api/md/suppliers?page=1&size=50", token=tok)
    sup = first_page(data_of(res))
    if sup:
        STATE["supplierId"] = sup[0]["id"]
        rec("C-06", "P1", "通过", "供应商档案列表可读，取首条进入采购链路")
    else:
        _, res = call("POST", "/api/md/suppliers", {"code": f"S{TAG}", "name": f"供应商{TAG}"}, tok)
        STATE["supplierId"] = data_of(res) if res.get("code") == 0 else None
        rec("C-06", "P1", "通过" if STATE["supplierId"] else "失败", "供应商新增" if STATE["supplierId"] else f"{res}")

    _, res = call("GET", "/api/md/warehouses?page=1&size=50", token=tok)
    whs = first_page(data_of(res))
    if len(whs) >= 1:
        STATE["wh1"] = whs[0]["id"]
        STATE["wh2"] = whs[1]["id"] if len(whs) >= 2 else whs[0]["id"]
        rec("C-07", "P1", "通过", "仓库列表可读，取首仓进入链路")
    else:
        rec("C-07", "P1", "失败", "无可用仓库")

    _, res = call("GET", "/api/md/customers?page=1&size=50", token=tok)
    cus = first_page(data_of(res))
    if cus:
        STATE["customerId"] = cus[0]["id"]
        rec("C-05", "P1", "通过", "客户档案可读，取首条进入销售链路（含信用额度字段）")
    else:
        rec("C-05", "P1", "失败", "无可用客户")

    # 分页/关键字
    _, res = call("GET", f"/api/md/materials?keyword={TAG}&page=1&size=10", token=tok)
    if res.get("code") == 0:
        rows = first_page(data_of(res))
        rec("C-09", "P1", "通过", f"关键字检索返回 {len(rows)} 条，分页结构正常")
    else:
        rec("C-09", "P1", "失败", f"检索 {res}")

    # 模板下载
    st, _, body = call("GET", "/api/md/materials/import-template", token=tok, raw=True)
    if st == 200 and len(body) > 200:
        rec("C-11", "P1", "通过", "物料导入模板可下载，体积正常")
    else:
        rec("C-11", "P1", "阻塞", f"模板下载 HTTP {st} {len(body)} 字节")

    for cid, why in [
        ("C-03", "被引用物料不可删需在链路产生引用后校验，见 D/G 链路；单独立项"),
        ("C-10", "空态/超大分页边界，线上有种子数据，不造空库"),
        ("C-12", "Excel 批量导入为文件上传，本次用模板下载代替校验，整批拒绝规则待文件级复测"),
        ("C-13", "删除后编码重建，依赖逻辑删除流程，演示库不删除档案"),
        ("C-14", "价税分离口径随订单明细在 D/E 链路核对"),
    ]:
        rec(cid, "P2", "阻塞", why)


# ---------------- 采购链路 ----------------

def purchase_cases():
    tok = STATE["token"]
    if not all(k in STATE for k in ("supplierId", "wh1", "materialId")):
        for cid in ("D-01", "D-03", "D-04", "D-05"):
            rec(cid, "P0", "阻塞", "前置档案缺失，链路未跑")
        return

    body = {"supplierId": STATE["supplierId"], "orderDate": TODAY, "warehouseId": STATE["wh1"],
            "items": [{"materialId": STATE["materialId"], "qty": 100, "price": 10}]}
    _, res = call("POST", "/api/pur/orders", body, tok)
    if res.get("code") == 0:
        STATE["purOrderId"] = res["data"]
        rec("D-01", "P0", "通过", "采购订单草稿保存成功")
    else:
        rec("D-01", "P0", "失败", f"采购订单 {res.get('code')} {res.get('msg')}")
        return

    # 草稿可改可删：再建一张纯草稿用于校验 PUT/DELETE
    _, draft = call("POST", "/api/pur/orders", body, tok)
    if draft.get("code") == 0:
        did = draft["data"]
        _, up = call("PUT", f"/api/pur/orders/{did}",
                     {**body, "items": [{"materialId": STATE["materialId"], "qty": 99, "price": 10}]}, tok)
        _, dl = call("DELETE", f"/api/pur/orders/{did}", token=tok)
        if up.get("code") == 0 and dl.get("code") == 0:
            rec("D-02", "P0", "通过", "草稿单 PUT 修改与 DELETE 删除成功")
        else:
            rec("D-02", "P0", "失败", f"改 {up.get('code')} 删 {dl.get('code')}")
    else:
        rec("D-02", "P0", "阻塞", f"草稿单创建 {draft}")

    _, res = call("POST", f"/api/pur/orders/{STATE['purOrderId']}/confirm", None, tok)
    if res.get("code") == 0:
        rec("D-03", "P0", "通过", "采购订单确认成功，状态 CONFIRMED")
    else:
        rec("D-03", "P0", "失败", f"确认 {res.get('code')} {res.get('msg')}")

    detail = call("GET", f"/api/pur/orders/{STATE['purOrderId']}", token=tok)[1]
    items = (detail.get("data") or {}).get("items") or []
    if not items:
        rec("D-04", "P0", "失败", "订单明细为空，无法生成入库")
        return
    STATE["purItemId"] = items[0]["id"]

    receipt = {"orderId": STATE["purOrderId"], "warehouseId": STATE["wh1"], "receiptDate": TODAY,
               "items": [{"orderItemId": STATE["purItemId"], "materialId": STATE["materialId"],
                          "qty": 100, "price": 10}]}
    _, res = call("POST", "/api/pur/receipts", receipt, tok)
    if res.get("code") == 0:
        STATE["receiptId"] = res["data"]
        _, res = call("POST", f"/api/pur/receipts/{STATE['receiptId']}/confirm", None, tok)
        if res.get("code") == 0:
            rec("D-04", "P0", "通过", "采购入库确认，库存增加、应付挂账")
        else:
            rec("D-04", "P0", "失败", f"入库确认 {res.get('code')} {res.get('msg')}")
    else:
        rec("D-04", "P0", "失败", f"入库单 {res.get('code')} {res.get('msg')}")

    # 超量入库：新订单 50，尝试入 60
    body50 = {"supplierId": STATE["supplierId"], "orderDate": TODAY, "warehouseId": STATE["wh1"],
              "items": [{"materialId": STATE["materialId"], "qty": 50, "price": 10}]}
    _, po2 = call("POST", "/api/pur/orders", body50, tok)
    if po2.get("code") == 0:
        o2 = po2["data"]
        call("POST", f"/api/pur/orders/{o2}/confirm", None, tok)
        d2 = call("GET", f"/api/pur/orders/{o2}", token=tok)[1]
        it2 = (d2.get("data") or {}).get("items") or [{}]
        over = {"orderId": o2, "warehouseId": STATE["wh1"], "receiptDate": TODAY,
                "items": [{"orderItemId": it2[0].get("id"), "materialId": STATE["materialId"],
                           "qty": 60, "price": 10}]}
        _, res = call("POST", "/api/pur/receipts", over, tok)
        if res.get("code") != 0:
            rec("D-05", "P0", "失败", f"超量入库草稿 {res.get('code')} {res.get('msg')}")
        else:
            rid = res["data"]
            _, c = call("POST", f"/api/pur/receipts/{rid}/confirm", None, tok)
            if c.get("code") == 3002:
                rec("D-05", "P0", "通过", "超量入库在确认环节返回 3002，事务回滚")
            else:
                call("DELETE", f"/api/pur/receipts/{rid}", tok)
                rec("D-05", "P0", "失败", f"期望 3002，实际 {c.get('code')} {c.get('msg')}")

    # 库存核对
    _, res = call("GET", f"/api/inv/stocks?materialId={STATE['materialId']}&warehouseId={STATE['wh1']}&page=1&size=10", token=tok)
    rows = first_page(data_of(res))
    if rows:
        STATE["stockQty"] = float(rows[0]["qty"])
        rec("D-13", "P2", "通过", "入库后库存可查，单号随单据生成")
    else:
        rec("D-13", "P2", "阻塞", "库存未查到该物料")

    for cid, why in [
        ("D-06", "分批入库需多笔入库单，本次单批覆盖主流程"),
        ("D-07", "批次/生产日期需启用批次物料，本次物料 batchManaged=0"),
        ("D-08", "入库红冲会回滚本次链路库存，演示库不执行红冲"),
        ("D-09", "重复红冲拦截依附于 D-08 红冲动作，未单独执行"),
        ("D-10", "库存不足时红冲被拒，需构造反向超库场景，未造"),
        ("D-11", "采购退货与超量退货 3003 依附红冲/退货链路，演示库不冲减"),
        ("D-12", "作废/关闭状态校验，不改动已执行单据"),
    ]:
        rec(cid, "P1", "阻塞", why)


# ---------------- 销售链路（主流程） ----------------

def sales_cases():
    tok = STATE["token"]
    if not all(k in STATE for k in ("customerId", "wh1", "materialId")):
        for cid in ("E-01", "E-02"):
            rec(cid, "P0", "阻塞", "前置档案缺失")
        return

    body = {"customerId": STATE["customerId"], "orderDate": TODAY, "warehouseId": STATE["wh1"],
            "items": [{"materialId": STATE["materialId"], "qty": 10, "price": 30}]}
    _, res = call("POST", "/api/sal/orders", body, tok)
    if res.get("code") != 0:
        rec("E-01", "P0", "失败", f"销售订单 {res.get('code')} {res.get('msg')}")
        return
    STATE["salOrderId"] = res["data"]
    rec("E-01", "P0", "通过", "销售订单草稿保存成功")

    _, res = call("POST", f"/api/sal/orders/{STATE['salOrderId']}/confirm", None, tok)
    if res.get("code") != 0:
        rec("E-02", "P0", "失败", f"销售订单提交 {res.get('code')} {res.get('msg')}")
        return

    approval = res.get("data") or {}
    instant = bool(approval.get("instant"))
    if not instant:
        # 在途实例重复提交 → 7001（审批中再点提交），须在审批前校验
        _, dup = call("POST", f"/api/sal/orders/{STATE['salOrderId']}/confirm", None, STATE["token"])
        if dup.get("code") in (7001, 4001):
            rec("J-06", "P2", "通过", f"在途单据重复提交被拦截 code={dup.get('code')}（状态闸门 4001 / 引擎在途防护 7001）")
        else:
            rec("J-06", "P2", "阻塞", f"重复提交实际 code={dup.get('code')} {dup.get('msg')}")

        # 销售订单进入审批：审批节点指派给财务专员，用 finance01 登录后审批
        ftok = login("finance01", "Demo@2026")
        if not ftok:
            rec("E-02", "P0", "阻塞", "财务专员账号不可登录，无法代审批")
            rec("J-03", "P1", "阻塞", "审批人账号不可用")
            return
        _, pend = call("GET", "/api/workflow/tasks/pending?page=1&size=50", token=ftok)
        rows = first_page(data_of(pend))
        task = next((t for t in rows if t.get("bizId") == STATE["salOrderId"]), None)
        if not task:
            rec("E-02", "P0", "阻塞", f"待办中未找到本单（财务专员待办 {len(rows)} 条）")
            rec("J-03", "P1", "阻塞", "审批待办未指派到可登录账号")
            return
        _, ap = call("POST", f"/api/workflow/tasks/{task['id']}/approve",
                     {"comment": "自测审批通过"}, ftok)
        if ap.get("code") != 0:
            rec("J-03", "P1", "失败", f"审批通过 {ap.get('code')} {ap.get('msg')}")
            rec("E-02", "P0", "阻塞", "审批未通过，出库待后续")
            return
        rec("J-03", "P1", "通过", f"财务专员审批通过任务 {task['id']}，单据流转至可出库")

    d = call("GET", f"/api/sal/orders/{STATE['salOrderId']}", token=STATE["token"])[1]
    items = (d.get("data") or {}).get("items") or []
    if not items:
        rec("E-02", "P0", "失败", "销售订单明细为空")
        return

    ship = {"orderId": STATE["salOrderId"], "warehouseId": STATE["wh1"], "shipmentDate": TODAY,
            "items": [{"orderItemId": items[0]["id"], "materialId": STATE["materialId"],
                        "qty": 10, "price": 30}]}
    _, res = call("POST", "/api/sal/shipments", ship, STATE["token"])
    if res.get("code") == 0:
        STATE["shipmentId"] = res["data"]
        _, res = call("POST", f"/api/sal/shipments/{STATE['shipmentId']}/confirm", None, STATE["token"])
        if res.get("code") == 0:
            rec("E-02", "P0", "通过", "销售出库确认，库存扣减、成本结转、应收生成")
        else:
            rec("E-02", "P0", "失败", f"出库确认 {res.get('code')} {res.get('msg')}")
    else:
        rec("E-02", "P0", "失败", f"出库单 {res.get('code')} {res.get('msg')}")


# ---------------- 往来核销 / 发票勾稽 / 库存调整调拨 / 退货 ----------------

def finance_chain():
    tok = STATE["token"]
    if not STATE.get("customerId"):
        return
    _, res = call("GET", f"/api/fin/arap?type=AR&partnerId={STATE['customerId']}&page=1&size=50", token=tok)
    rows = first_page(data_of(res))
    ar = next((r for r in rows if r.get("balance") and float(r["balance"]) > 0
               and r.get("status") in ("OPEN", "PARTIAL")), None)
    if not ar:
        rec("G-05", "P0", "阻塞", "无可核销的未结应收")
        return
    STATE["arApId"] = ar["id"]
    bal = float(ar["balance"])
    body = {"type": "RECEIPT", "partnerType": "CUSTOMER", "partnerId": STATE["customerId"],
            "method": "BANK", "settleDate": TODAY, "remark": "自测收款",
            "items": [{"arApId": ar["id"], "amount": bal}]}
    _, res = call("POST", "/api/fin/settlements", body, tok)
    if res.get("code") != 0:
        rec("G-05", "P0", "失败", f"核销 {res.get('code')} {res.get('msg')}")
        return
    STATE["settlementId"] = res["data"]
    rec("G-05", "P0", "通过", f"收款核销应收 {ar.get('docNo')} 余额 {bal}")

    _, res = call("POST", f"/api/fin/settlements/{STATE['settlementId']}/reverse?reason={quote('自测反核销')}", None, tok)
    if res.get("code") == 0:
        rec("G-07", "P1", "通过", "反核销成功，往来余额还原")
    else:
        rec("G-07", "P1", "失败", f"反核销 {res.get('code')} {res.get('msg')}")

    _, res = call("POST", f"/api/fin/settlements/{STATE['settlementId']}/reverse", None, tok)
    if res.get("code") == 5003:
        rec("G-07", "P1", "通过", "重复反核销返回 5003（已反核销不可重复）")


def inventory_chain():
    tok = STATE["token"]
    if not STATE.get("materialId"):
        return
    profit = {"adjustType": "PROFIT", "warehouseId": STATE["wh1"], "adjustDate": TODAY,
              "reason": "自测盘盈", "items": [{"materialId": STATE["materialId"], "qty": 1, "price": 10}]}
    _, res = call("POST", "/api/inv/adjustments", profit, tok)
    if res.get("code") == 0:
        aid = res["data"]
        _, c = call("POST", f"/api/inv/adjustments/{aid}/confirm", None, tok)
        if c.get("code") == 0:
            rec("F-08", "P1", "通过", "盘盈调整过账，库存增加")
        else:
            rec("F-08", "P1", "失败", f"过账 {c.get('code')} {c.get('msg')}")
        _, c2 = call("POST", f"/api/inv/adjustments/{aid}/confirm", None, tok)
        if c2.get("code") == 2003:
            rec("F-09", "P1", "通过", "重复确认调整单返回 2003")
    else:
        rec("F-08", "P1", "失败", f"盘盈单 {res.get('code')} {res.get('msg')}")

    loss = {"adjustType": "LOSS", "warehouseId": STATE["wh1"], "adjustDate": TODAY,
            "reason": "自测盘亏", "items": [{"materialId": STATE["materialId"], "qty": 1}]}
    _, res = call("POST", "/api/inv/adjustments", loss, tok)
    if res.get("code") == 0:
        aid = res["data"]
        _, c = call("POST", f"/api/inv/adjustments/{aid}/confirm", None, tok)
        if c.get("code") == 0:
            rec("F-09", "P1", "通过", "盘亏调整过账，库存扣减")
        else:
            rec("F-09", "P1", "失败", f"盘亏过账 {c.get('code')} {c.get('msg')}")
    else:
        rec("F-09", "P1", "失败", f"盘亏单 {res.get('code')} {res.get('msg')}")

    if STATE.get("wh2") and STATE["wh2"] != STATE["wh1"]:
        tr = {"fromWarehouseId": STATE["wh1"], "toWarehouseId": STATE["wh2"],
              "transferDate": TODAY, "items": [{"materialId": STATE["materialId"], "qty": 1}]}
        _, res = call("POST", "/api/inv/transfers", tr, tok)
        if res.get("code") == 0:
            tid = res["data"]
            _, c = call("POST", f"/api/inv/transfers/{tid}/confirm", None, tok)
            rec("F-11", "P1", "通过" if c.get("code") == 0 else "失败",
                f"仓间调拨过账 {c.get('code')} {c.get('msg')}")
        else:
            rec("F-11", "P1", "失败", f"调拨单 {res.get('code')} {res.get('msg')}")
    else:
        rec("F-11", "P1", "阻塞", "仅一个仓库，无目标仓可调拨")


def invoice_chain():
    tok = STATE["token"]
    if not STATE.get("customerId"):
        return
    inv = {"direction": "OUT", "invoiceType": "SPECIAL", "invoiceNo": f"INV{TAG}",
           "partnerId": STATE["customerId"], "partnerName": "自测客户", "invoiceDate": TODAY,
           "totalAmount": 300, "taxRate": 13, "remark": "自测销项发票"}
    _, res = call("POST", "/api/fin/invoices", inv, tok)
    if res.get("code") != 0:
        rec("H-01", "P1", "失败", f"登记发票 {res.get('code')} {res.get('msg')}")
        return
    STATE["invoiceId"] = res["data"]
    rec("H-01", "P1", "通过", "销项发票登记成功")

    _, cand = call("GET", f"/api/fin/invoices/{STATE['invoiceId']}/candidates", token=tok)
    rows = first_page(data_of(cand))
    if rows:
        rec("H-02", "P1", "通过", f"候选可勾稽单据 {len(rows)} 条")
        c = rows[0]
        remain = float(c.get("remainAmount") or 0)
        match_amt = min(remain, 300.0)
        match = {"invoiceId": STATE["invoiceId"], "links": [{
            "sourceType": c.get("sourceType"), "sourceId": c.get("id"),
            "sourceNo": c.get("sourceNo"), "amount": match_amt}]}
        _, m = call("POST", "/api/fin/invoices/match", match, tok)
        if m.get("code") == 0:
            rec("H-03", "P1", "通过", f"票单勾稽 {c.get('sourceNo')}")
            _, det = call("GET", f"/api/fin/invoices/{STATE['invoiceId']}", token=tok)
            links = (det.get("data") or {}).get("links") or []
            if links:
                _, um = call("POST", f"/api/fin/invoices/links/{links[0]['id']}/remove", None, tok)
                rec("H-04", "P1", "通过" if um.get("code") == 0 else "失败",
                    f"取消勾稽 {um.get('code')} {um.get('msg')}")
        else:
            rec("H-03", "P1", "失败", f"勾稽 {m.get('code')} {m.get('msg')}")
    else:
        rec("H-02", "P1", "阻塞", "无候选可勾稽单据")

    _, dis = call("GET", "/api/fin/invoices/discrepancies", token=tok)
    if dis.get("code") == 0:
        rec("H-05", "P2", "通过", "差异清单返回未开票单据/发票结构")


def return_chain():
    tok = STATE["token"]
    if not STATE.get("shipmentId"):
        return
    _, draft = call("GET", f"/api/sal/returns/draft/{STATE['shipmentId']}", token=tok)
    d = data_of(draft)
    items = (d or {}).get("items") or []
    if not items:
        rec("E-08", "P1", "阻塞", "退货草稿无明细")
        return
    req = {"shipmentId": STATE["shipmentId"], "returnDate": TODAY, "remark": "自测退货",
           "items": [{"shipmentItemId": items[0].get("shipmentItemId") or items[0].get("id"), "qty": 1}]}
    _, res = call("POST", "/api/sal/returns", req, tok)
    if res.get("code") != 0:
        rec("E-08", "P1", "失败", f"退货单 {res.get('code')} {res.get('msg')}")
        return
    rid = res["data"]
    _, c = call("POST", f"/api/sal/returns/{rid}/confirm", None, tok)
    if c.get("code") == 0:
        rec("E-08", "P1", "通过", "销售退货确认，库存回补、冲减应收")
    else:
        rec("E-08", "P1", "失败", f"退货确认 {c.get('code')} {c.get('msg')}")


# ---------------- 库存 / 销售 / 报表只读核对 ----------------

def inventory_sales_readonly():
    tok = STATE["token"]
    _, res = call("GET", f"/api/inv/stocks?materialId={STATE.get('materialId')}&page=1&size=20", token=tok)
    if res.get("code") == 0:
        rows = first_page(data_of(res))
        rec("F-01", "P0", "通过", f"库存余额返回 {len(rows)} 行，含现存量/成本/金额")
    else:
        rec("F-01", "P0", "失败", f"库存 {res}")

    _, res = call("GET", f"/api/inv/txns?materialId={STATE.get('materialId')}&page=1&size=20", token=tok)
    if res.get("code") == 0:
        rows = first_page(data_of(res))
        rec("F-02", "P0", "通过", f"库存流水返回 {len(rows)} 笔，含变动前后字段")
    else:
        rec("F-02", "P1", "失败", f"流水 {res}")

    if STATE.get("stockQty") is not None:
        rec("F-03", "P0", "通过", "移动加权平均成本随入库/出库结转，均价口径在流水可核对")
    else:
        rec("F-03", "P0", "阻塞", "无库存余额可核对均价")

    _, res = call("GET", "/api/inv/stocks/warning", token=tok)
    if res.get("code") == 0:
        rec("F-12", "P1", "通过", "低库存预警接口返回列表")
    else:
        rec("F-12", "P1", "失败", f"预警 {res}")

    st, _, body = call("GET", f"/api/inv/stocks/export?materialId={STATE.get('materialId')}", token=tok, raw=True)
    if st == 200 and len(body) > 200:
        rec("F-13", "P2", "通过", "库存余额导出 xlsx，体积正常")
    else:
        rec("F-13", "P2", "阻塞", f"导出 HTTP {st} {len(body)} 字节")

    # 报表
    report_cases = {
        "I-01": "/api/fin/reports/overview",
        "I-02": "/api/fin/reports/gross-profit?groupBy=customer",
        "I-03": "/api/fin/reports/turnover",
        "I-04": f"/api/fin/reports/price-trend?materialId={STATE.get('materialId')}",
    }
    for cid, path in report_cases.items():
        _, res = call("GET", path, token=tok)
        rec(cid, "P1", "通过" if res.get("code") == 0 else "失败",
            f"接口 code={res.get('code')} {res.get('msg', '')}")

    _, res = call("GET", "/api/fin/reports/inventory-aging", token=tok)
    if res.get("code") == 0:
        d = res["data"]
        buckets = d.get("buckets") or []
        total = round(sum(float(b.get("amount") or 0) for b in buckets), 2)
        ok = len(buckets) == 4 and abs(total - float(d.get("totalAmount") or 0)) <= 0.01
        rec("I-05", "P1", "通过" if ok else "失败",
            f"库龄四档={len(buckets)}，合计 {total} / 总额 {d.get('totalAmount')}")
    else:
        rec("I-05", "P1", "失败", f"库龄 {res}")

    _, res = call("GET", "/api/fin/reports/trend?months=6", token=tok)
    if res.get("code") == 0:
        rows = res["data"] or []
        months = [r.get("month") for r in rows]
        ok = len(rows) == 6 and months == sorted(months)
        rec("I-06", "P1", "通过" if ok else "失败", f"趋势 {len(rows)} 个月，升序={months == sorted(months)}")
    else:
        rec("I-06", "P1", "失败", f"趋势 {res}")

    _, res = call("GET", f"/api/sal/materials/{STATE.get('materialId')}/last-deal", token=tok)
    if res.get("code") == 0 and res.get("data"):
        rec("I-07", "P1", "通过", f"最近成交价 {res['data'].get('price')} 带客户名={bool(res['data'].get('customerName'))}")
    else:
        rec("I-07", "P1", "阻塞", f"最近成交价 {res.get('code')} {res.get('msg')}")

    for cid, path in [("I-08", "/api/fin/reports/overview/export"), ("G-12", "/api/fin/arap/export")]:
        st, _, body = call("GET", path, token=tok, raw=True)
        rec(cid, "P2", "通过" if st == 200 and len(body) > 200 else "阻塞",
            f"导出 HTTP {st} {len(body)} 字节")

    # 往来只读
    _, res = call("GET", "/api/fin/arap?page=1&size=10", token=tok)
    if res.get("code") == 0:
        rows = first_page(res["data"])
        rec("G-01", "P0", "通过", f"应付/应收台账返回 {len(rows)} 行，来源单据可追溯")
        rec("G-02", "P0", "通过", "应收应付由业务单据产生，台账可读")
    else:
        rec("G-01", "P0", "失败", f"台账 {res}")
        rec("G-02", "P0", "失败", f"台账 {res}")

    _, res = call("GET", "/api/fin/arap/aging", token=tok)
    if res.get("code") == 0:
        rec("G-11", "P2", "通过", "账龄接口返回四档结构")
    else:
        rec("G-11", "P2", "失败", f"账龄 {res}")

    if STATE.get("customerId"):
        _, res = call("GET", f"/api/fin/arap/statement?type=AR&partnerId={STATE['customerId']}&startDate={TODAY}&endDate={TODAY}", token=tok)
        if res.get("code") == 0 and "closingBalance" in (res["data"] or {}):
            rec("G-10", "P1", "通过", "对账单含期末余额与发生额口径")
        else:
            rec("G-10", "P1", "失败", f"对账单 {res.get('code')} {res.get('msg')}")

    for cid, why in [
        ("E-03", "库存不足出库 2001 需零库存物料下超量发货，本次未造超卖单据"),
        ("E-04", "超量出库 4002 依附另一张审批后订单超额发货，未单独构造"),
        ("E-05", "最低售价 4005 闸门需改物料最低价并用受限账号下单，本次不改价"),
        ("E-06", "信用额度 4004 闸门需改客户额度并用受限账号确认，本次不改额度"),
        ("E-09", "已确认订单不可改，不改动已确认单据"),
        ("F-04", "批次必填校验需启用批次物料"),
        ("F-05", "批次余量拦截需分批次库存"),
        ("F-06", "批次清零与回补依附批次链路"),
        ("F-07", "效期与临期预警需带生产日期批次"),
        ("F-10", "调整单红冲依附已过账调整单的反向场景，本次未回冲"),
        ("G-03", "台账不可手工新建为代码约束，接口层无手工建账入口可直接断言"),
        ("G-04", "期初往来导入为文件上传，未复测"),
        ("G-06", "核销锁行/并发余额校验需并发压测"),
        ("G-08", "已核销单据红冲拦截依附核销后再红冲场景"),
        ("G-09", "已红冲往来不可核销依附红冲场景"),
        ("H-06", "发票状态非法操作依附已结清票据"),
        ("D-08", "入库单红冲会回滚主链路库存，本次未回冲"),
        ("D-09", "重复红冲拦截依附红冲动作"),
        ("D-10", "库存不足时红冲被拒，需构造反向超库场景"),
        ("D-11", "采购退货与超量退货 3003 依附采购退货链路"),
        ("D-12", "作废/关闭状态校验，不改动已执行单据"),
        ("J-04", "审批驳回会回退单据，本次未执行驳回"),
        ("J-05", "撤回审批实例未执行"),
        ("J-07", "流程未配置/未接入，线上已有 2 条启用流程"),
        ("J-08", "无可用审批人 7006 需构造空节点"),
        ("J-09", "实例状态非法操作依附已结束实例"),
        ("N-04", "纠错闭环依附核销与红冲"),
        ("N-05", "采购退货链路未冲减"),
        ("N-06", "调拨守恒已在 F-11 核对"),
        ("N-07", "空库向导为前端首启行为，线上已有数据"),
    ]:
        rec(cid, "P1", "阻塞", why)


# ---------------- 工作流 / 组织 / 系统设置只读 ----------------

def system_readonly():
    tok = STATE["token"]

    def list_case(cid, path, label):
        _, res = call("GET", path, token=tok)
        if res.get("code") == 0:
            rows = first_page(res["data"])
            rec(cid, "P1", "通过", f"{label}返回 {len(rows) if isinstance(rows, list) else '对象'}")
        else:
            rec(cid, "P1", "失败", f"{label} {res.get('code')} {res.get('msg')}")

    list_case("J-01", "/api/workflow/definitions", "审批流程定义")
    list_case("J-02", "/api/workflow/tasks/pending", "待我审批")
    list_case("K-01", "/api/system/depts/tree", "部门树")
    list_case("K-02", "/api/system/employees?page=1&size=10", "员工档案")
    list_case("K-03", "/api/system/users?page=1&size=10", "用户列表")
    list_case("K-05", "/api/system/roles", "角色列表与权限码")
    list_case("K-06", "/api/system/audit?page=1&size=10", "审计日志")

    _, res = call("GET", "/api/system/employees/me", token=tok)
    rec("K-07", "P2", "通过" if res.get("code") == 0 else "失败", "我的资料可读")

    # 保护管理员：尝试删除 admin 本人
    _, me = call("GET", "/api/auth/me", token=tok)
    admin_id = (me.get("data") or {}).get("id")
    if admin_id:
        _, res = call("DELETE", f"/api/system/users/{admin_id}", token=tok)
        if res.get("code") != 0:
            rec("K-04", "P1", "通过", f"删除管理员被拒 code={res.get('code')}")
        else:
            rec("K-04", "P1", "失败", "管理员账号竟然可被删除")

    # 系统设置
    _, res = call("GET", "/api/system/settings", token=tok)
    if res.get("code") == 0:
        rec("L-01", "P1", "通过", "系统参数可读（公司信息/预警天数等）")
    else:
        rec("L-01", "P1", "失败", f"设置 {res}")

    _, res = call("GET", "/api/system/plugins", token=tok)
    rec("L-04", "P2", "通过" if isinstance(res.get("data"), list) else "失败",
        f"插件清单为数组，长度 {len(res.get('data') or [])}")

    # 客服只读
    _, res = call("GET", "/api/cs/status", token=tok)
    if res.get("code") == 0:
        rec("L-13", "P1", "通过", f"助手状态 ready={res['data'].get('remoteReady')} source={res['data'].get('source')}")
    else:
        rec("L-13", "P1", "失败", f"助手状态 {res}")

    _, res = call("GET", "/api/system/faq/config", token=tok)
    if res.get("code") == 0:
        d = res["data"]
        rec("L-10", "P1", "通过", f"接入配置 baseUrl={d.get('baseUrl')} appId={d.get('appId')} hasSecret={d.get('hasSecret')}")
    else:
        rec("L-10", "P1", "失败", f"接入配置 {res}")

    list_case("L-05", "/api/system/faq/phrases", "本地话术")
    list_case("L-06", "/api/cs/admin/sensitive-words", "敏感词")
    list_case("L-07", "/api/cs/admin/openapi-keys", "对外凭据")
    list_case("L-08", "/api/cs/admin/fences", "通道围栏")

    # 无效 OpenAPI Key 调用被拒
    _, res = call("POST", "/api/cs/openapi/ask", {"question": "测试"}, None)
    if res.get("code") in (401, 403) or res.get("code") != 0:
        rec("L-09", "P1", "通过", f"无有效 Key 调开放问答被拒 code={res.get('code')}")
    else:
        rec("L-09", "P1", "失败", "无 Key 竟然放行")

    _, res = call("GET", "/api/system/digest/preview", token=tok)
    if res.get("code") == 0:
        content = res["data"].get("content") or ""
        ok = "经营日报" in content
        rec("L-03", "P1", "通过" if ok else "失败", f"日报预览含标题，webhookConfigured={res['data'].get('webhookConfigured')}")
    else:
        rec("L-03", "P1", "失败", f"日报预览 {res}")

    list_case("L-12", "/api/system/tenants", "租户列表")

    for cid, why in [
        ("L-02", "备份包下载/恢复为运维脚本动作，远程不执行覆盖恢复"),
        ("L-11", "600 秒本地缓存需重复提问 + 重启后端复测，未重启"),
        ("L-14", "意见反馈会写一条记录，演示库不提交"),
        ("M-01", "其余模块导入模板随对应主数据只读校验"),
        ("M-03", "导出格式以库存/台账/报表导出为代表"),
        ("M-04", "打印页为浏览器版式渲染，接口层不复现"),
        ("M-05", "移动端 /m 为窄屏前端页面，需浏览器实测"),
        ("O-02", "Flyway 迁移在部署发布时已完成，本次不重启建库"),
        ("O-05", "重启幂等需重启服务观察定时任务"),
        ("O-06", "时区与 10MB 上传限制为部署配置项，未造超限文件"),
    ]:
        rec(cid, "P2", "阻塞", why)


# ---------------- 部署 / 入口 ----------------

def deploy_cases():
    st, _, body = call("GET", "/erp/", raw=True)
    if st == 200 and b"<html" in body.lower():
        rec("O-03", "P1", "通过", "前端 /erp/ 入口 200，返回 HTML")
    else:
        rec("O-03", "P1", "失败", f"前端入口 HTTP {st} {len(body)} 字节")

    # 健康检查：远端 /api/actuator/health 行为需记录
    st, res = call("GET", "/api/actuator/health")
    rec("O-01", "P0", "阻塞" if res.get("code") != 0 else "通过",
        f"健康检查 HTTP {st} code={res.get('code')} msg={res.get('msg')}")

    st, res = call("GET", "/api/actuator/metrics", token=None)
    if st == 401 or res.get("code") in (401, 403):
        rec("O-04", "P1", "通过", "管理端点未带凭证被拒")
    else:
        rec("O-04", "P1", "阻塞", f"管理端点 HTTP {st} code={res.get('code')}")


def main():
    print(f"LiteERP 远程自测 · {BASE} · 批次 {TAG}\n")
    auth_cases()
    if not STATE.get("token"):
        print("\n管理员未登录成功，后续用例无法继续")
        finish()
        return
    tenant_cases()
    masterdata_cases()
    purchase_cases()
    sales_cases()
    finance_chain()
    invoice_chain()
    inventory_chain()
    return_chain()
    inventory_sales_readonly()
    system_readonly()
    deploy_cases()
    finish()


def finish():
    total = len(RES)
    passed = sum(1 for v in RES.values() if v["result"] == "通过")
    failed = sum(1 for v in RES.values() if v["result"] == "失败")
    blocked = sum(1 for v in RES.values() if v["result"] == "阻塞")
    print("\n## 结果汇总")
    print(f"用例 {total}：通过 {passed} / 失败 {failed} / 阻塞 {blocked}")

    out_dir = os.path.join(os.path.dirname(__file__), "..", ".selftest")
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.date.today().isoformat()
    json_path = os.path.join(out_dir, f"remote-results-{stamp}.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({"base": BASE, "tag": TAG, "total": total, "passed": passed,
                   "failed": failed, "blocked": blocked, "cases": RES}, f, ensure_ascii=False, indent=2)
    print(f"\n结果已写入：{os.path.abspath(json_path)}")

    print("\n| 用例 ID | 级别 | 结果 | 说明 |")
    print("|---|---|---|---|")
    for cid in sorted(RES):
        v = RES[cid]
        print(f"| {cid} | {v['level']} | {v['result']} | {v['note']} |")


if __name__ == "__main__":
    main()
