"""E01：真实三端混合订单、权益、履约及独立 PostgreSQL 对账。"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from playwright.sync_api import Page, expect

from test_ui import accept_confirm, click_nav, login

ROOT = Path(__file__).resolve().parents[3]


def test_e01_mixed_order_fulfillment_and_reconciliation(page: Page, ui_context: dict) -> None:
    """单品+双份SKU套餐，券和积分抵扣；门店履约，总部精确统计。"""
    ctx = ui_context
    cfg = dotenv_values(ROOT / ".env.qa")
    assert cfg.get("POSTGRES_DB") == "retailops_qa" and cfg.get("POSTGRES_PORT") == "5434"
    assert ctx["database"] == "retailops_qa" and ctx["base_url"] == "http://127.0.0.1:5174"
    sid, pid, uid = ctx["store"]["id"], ctx["product"]["id"], ctx["consumer"]["id"]
    product = ctx["product"]["name"]
    bundle = f"QA E01 双份套餐-{ctx['run_suffix']}"
    coupon = f"QA E01 门店券-{ctx['run_suffix']}"
    args = dict(host="127.0.0.1", port=5434, dbname="retailops_qa",
                user=cfg["POSTGRES_USER"], password=cfg["POSTGRES_PASSWORD"])

    # 仅准备本轮独立门店的套餐和券模板；交易与券发放均由浏览器完成。
    with psycopg.connect(**args) as db:
        assert db.execute("SELECT current_database()").fetchone() == ("retailops_qa",)
        bid = db.execute("INSERT INTO bundles(store_id,name,price_cents) VALUES (%s,%s,2500) RETURNING id",
                          (sid, bundle)).fetchone()[0]
        db.execute("INSERT INTO bundle_items(bundle_id,product_id,quantity) VALUES (%s,%s,2)", (bid, pid))
        tid = db.execute("""INSERT INTO coupon_templates(name,scope,store_id,min_spend_cents,discount_cents,starts_at,ends_at)
            VALUES (%s,'STORE',%s,1000,100,now()-interval '1 day',now()+interval '30 days') RETURNING id""",
                         (coupon, sid)).fetchone()[0]

    def sign_in(account: str, role: str) -> None:
        if page.get_by_role("button", name="退出", exact=True).is_visible():
            page.get_by_role("button", name="退出", exact=True).click()
        login(page, ctx, ctx[account], role)

    def shop() -> None:
        store = page.locator(".store-panel h2")
        expect(store).not_to_have_text("暂无营业门店", timeout=15000)
        select = page.get_by_label("切换门店")
        select.select_option(str(sid))
        expect(select).to_have_value(str(sid))
        expect(store).to_have_text(ctx["store"]["name"], timeout=15000)
        expect(page.get_by_role("button", name=f"添加{product}", exact=True)).to_be_enabled(timeout=15000)

    def submit_order(amount: str) -> int:
        expect(page.locator(".cart .total strong")).to_have_text(amount)
        page.get_by_role("button", name="提交订单", exact=True).click()
        expect(page.get_by_role("heading", name="待支付", exact=True)).to_be_visible(timeout=15000)
        expect(page.locator(".detail-totals .total strong")).to_have_text(amount)
        return int(re.search(r"\d+", page.locator(".detail-head .eyebrow").inner_text()).group())

    def pay() -> None:
        accept_confirm(page)
        page.get_by_role("button", name="确认支付", exact=True).click()
        expect(page.get_by_role("heading", name="已支付", exact=True)).to_be_visible(timeout=15000)

    # 判定器仅能读取真实数据库；预期值来自固定夹具和业务规则，而非接口返回值。
    with psycopg.connect(**args, autocommit=True, options="-c default_transaction_read_only=on") as db:
        def rows(sql: str, *params):
            return db.execute(sql, params).fetchall()

        def balances(stock: int, points: int) -> None:
            assert rows("SELECT available_qty FROM inventory WHERE store_id=%s AND product_id=%s", sid, pid) == [(stock,)]
            assert rows("SELECT points_balance FROM member_accounts WHERE user_id=%s", uid) == [(points,)]

        def order(oid: int, status: str, gross: int, discount: int, used: int, due: int, cid: int | None) -> None:
            assert rows("""SELECT store_id,user_id,employee_id,order_source,status,gross_cents,coupon_discount_cents,
                points_used,points_discount_cents,payable_cents,user_coupon_id,paid_at IS NOT NULL
                FROM orders WHERE id=%s""", oid) == [(sid, uid, None, "ONLINE", status, gross, discount, used, used, due, cid,
                                                       status in ("PAID", "COMPLETED"))]

        def no_payment(oid: int) -> None:
            for table in ("payments", "inventory_ledger", "points_ledger"):
                assert rows(f"SELECT count(*) FROM {table} WHERE order_id=%s", oid) == [(0,)]

        balances(200, 0)
        sign_in("consumer", "普通用户")
        shop()
        page.get_by_role("button", name=f"添加{product}", exact=True).click()
        first = submit_order("¥15.00")
        order(first, "PENDING_PAYMENT", 1500, 0, 0, 1500, None)
        no_payment(first)
        balances(200, 0)
        pay()
        order(first, "PAID", 1500, 0, 0, 1500, None)
        balances(199, 15)
        assert rows("SELECT amount_cents,status FROM payments WHERE order_id=%s", first) == [(1500, "SUCCEEDED")]
        assert rows("SELECT product_id,delta_qty,reason FROM inventory_ledger WHERE order_id=%s", first) == [(pid, -1, "SALE")]
        assert rows("SELECT delta_points,reason,balance_before,balance_after FROM points_ledger WHERE order_id=%s", first) == [(15, "EARN", 0, 15)]

        # 已消费会员由门店通过真实界面发券。
        sign_in("store_admin", "门店管理员")
        click_nav(page, "优惠券管理")
        row = page.get_by_role("row").filter(has_text=coupon)
        row.get_by_role("button", name="发放", exact=True).click()
        page.get_by_label("本店会员 ID").fill(str(uid))
        page.get_by_role("button", name="确认提交", exact=True).click()
        expect(page.get_by_text("发放成功", exact=False)).to_be_visible(timeout=15000)
        issued = rows("SELECT id,status,redeemed_order_id FROM user_coupons WHERE user_id=%s AND template_id=%s", uid, tid)
        assert len(issued) == 1 and issued[0][1:] == ("AVAILABLE", None)
        cid = issued[0][0]

        sign_in("consumer", "普通用户")
        shop()
        page.get_by_role("button", name=f"添加{product}", exact=True).click()
        page.get_by_role("button", name=f"添加{bundle}", exact=True).click()
        page.get_by_label("优惠券").select_option(str(cid))
        page.locator('.cart input[type="number"]').fill("10")
        mixed = submit_order("¥38.90")
        expect(page.locator(".detail .order-items").get_by_text(product, exact=True)).to_be_visible()
        expect(page.locator(".detail .order-items").get_by_text(bundle, exact=True)).to_be_visible()
        order(mixed, "PENDING_PAYMENT", 4000, 100, 10, 3890, cid)
        balances(199, 15)
        no_payment(mixed)
        assert rows("SELECT status,redeemed_order_id FROM user_coupons WHERE id=%s", cid) == [("AVAILABLE", None)]

        expected_lines = [("BUNDLE", None, bid, bundle, 1, 1, 2500, 2500),
                          ("PRODUCT", pid, None, product, 1, 1, 1500, 1500)]
        def mixed_snapshots() -> None:
            assert rows("""SELECT item_type,product_id,bundle_id,item_name_snapshot,price_version_snapshot,quantity,
                unit_price_cents,line_total_cents FROM order_items WHERE order_id=%s ORDER BY item_type""", mixed) == expected_lines
            assert rows("""SELECT i.item_type,c.product_id,c.quantity FROM order_item_components c
                JOIN order_items i ON i.id=c.order_item_id WHERE i.order_id=%s ORDER BY i.item_type""", mixed) == [("BUNDLE", pid, 2), ("PRODUCT", pid, 1)]

        def paid_effects() -> None:
            balances(196, 43)
            mixed_snapshots()
            assert rows("SELECT amount_cents,status FROM payments WHERE order_id=%s", mixed) == [(3890, "SUCCEEDED")]
            assert rows("SELECT product_id,delta_qty,reason FROM inventory_ledger WHERE order_id=%s", mixed) == [(pid, -3, "SALE")]
            assert rows("SELECT reason,delta_points,balance_before,balance_after FROM points_ledger WHERE order_id=%s ORDER BY id", mixed) == [("REDEEM", -10, 15, 5), ("EARN", 38, 5, 43)]
            assert rows("SELECT status,redeemed_order_id,redeemed_at IS NOT NULL FROM user_coupons WHERE id=%s", cid) == [("REDEEMED", mixed, True)]

        mixed_snapshots()
        pay()
        order(mixed, "PAID", 4000, 100, 10, 3890, cid)
        paid_effects()
        click_nav(page, "会员中心")
        expect(page.locator(".points-value")).to_have_text(re.compile(r"^43\s*积分$"), timeout=15000)
        expect(page.locator("article.coupon").filter(has_text=coupon).get_by_text("已核销", exact=True)).to_be_visible(timeout=15000)

        # 门店完成同一笔线上订单，不产生第二次支付、扣库或积分变化。
        sign_in("store_admin", "门店管理员")
        click_nav(page, "订单履约")
        row = page.get_by_role("row").filter(has=page.get_by_role("cell", name=f"#{mixed}", exact=True))
        row.get_by_role("button", name="查看订单", exact=True).click()
        expect(page.get_by_role("heading", name=f"订单 #{mixed}", exact=True)).to_be_visible()
        accept_confirm(page)
        page.get_by_role("button", name="完成制作", exact=True).click()
        expect(page.get_by_text("已完成", exact=True)).to_be_visible(timeout=15000)
        order(mixed, "COMPLETED", 4000, 100, 10, 3890, cid)
        paid_effects()

        # 同一独立门店的全部交易；日期按数据库真实支付日（北京时间）选择。
        summary = rows("""SELECT count(*),sum(gross_cents),sum(coupon_discount_cents),sum(points_discount_cents),sum(payable_cents)
            FROM orders WHERE store_id=%s AND status IN ('PAID','COMPLETED')""", sid)
        assert summary == [(2, 5500, 100, 10, 5390)]
        dates = rows("""SELECT min((paid_at AT TIME ZONE 'Asia/Shanghai')::date),max((paid_at AT TIME ZONE 'Asia/Shanghai')::date)
            FROM orders WHERE store_id=%s AND status IN ('PAID','COMPLETED')""", sid)[0]
        sign_in("hq_admin", "总部管理员")
        filters = page.locator(".hq-filter")
        filters.get_by_label("开始日期").fill(dates[0].isoformat())
        filters.get_by_label("结束日期").fill(dates[1].isoformat())
        filters.get_by_label("门店范围").select_option(str(sid))
        filters.get_by_role("button", name="查询数据", exact=True).click()
        expect(page.locator(".hq-scope")).to_contain_text(ctx["store"]["name"])
        for label, value in (("实付销售额", "¥53.90"), ("已支付订单", "2"), ("客单价", "¥26.95"), ("优惠前金额", "¥55.00")):
            metric = page.locator(".hq-metric").filter(has=page.get_by_text(label, exact=True))
            expect(metric.locator("strong")).to_have_text(value, timeout=15000)
        expect(page.locator(".hq-discounts span").filter(has_text="优惠券减免").locator("b")).to_have_text("¥1.00")
        expect(page.locator(".hq-discounts span").filter(has_text="积分抵扣").locator("b")).to_have_text("¥0.10")
        detail = page.locator(".sales-detail")
        detail.get_by_role("button", name="查看销售明细", exact=True).click()
        detail.get_by_role("button", name="逐笔成交明细", exact=True).click()
        table = detail.locator(".sales-detail-scroll")
        expect(table.locator("tbody tr")).to_have_count(3, timeout=15000)
        for oid, name, kind, qty, price in ((first, product, "单品", "1", "¥15.00"), (mixed, product, "单品", "1", "¥15.00"), (mixed, bundle, "套餐", "1", "¥25.00")):
            row = table.get_by_role("row").filter(has=page.get_by_role("cell", name=f"#{oid}", exact=True)).filter(has=page.get_by_role("cell", name=name, exact=True))
            expect(row.get_by_role("cell").nth(2)).to_have_text(ctx["store"]["name"])
            expect(row.get_by_role("cell").nth(4)).to_have_text(kind)
            expect(row.get_by_role("cell").nth(5)).to_have_text(qty)
            expect(row.get_by_role("cell").nth(6)).to_have_text(price)
            expect(row.get_by_role("cell").nth(7)).to_have_text(price)
        detail.get_by_role("button", name="商品汇总", exact=True).click()
        expect(table.locator("tbody tr")).to_have_count(2, timeout=15000)
        expect(table.get_by_role("row").filter(has=page.get_by_role("cell", name=product, exact=True)).get_by_role("cell")).to_have_text([product, "单品", "2", "2", "¥30.00"])
        expect(table.get_by_role("row").filter(has=page.get_by_role("cell", name=bundle, exact=True)).get_by_role("cell")).to_have_text([bundle, "套餐", "1", "1", "¥25.00"])

        evidence = {"case": "E01", "store_id": sid, "first_order_id": first, "mixed_order_id": mixed,
                    "date_from": dates[0].isoformat(), "date_to": dates[1].isoformat(), "paid_orders": 2,
                    "gross_cents": 5500, "payable_cents": 5390, "coupon_discount_cents": 100,
                    "points_discount_cents": 10, "initial_stock": 200, "final_stock": 196, "final_points": 43,
                    "mixed_status": "COMPLETED", "coupon_status": "REDEEMED", "database_reconciliation": "PASS", "hq_ui_reconciliation": "PASS"}
        out = Path(os.environ["RETAILOPS_UI_EVIDENCE_DIR"])
        out.mkdir(parents=True, exist_ok=True)
        (out / "E01_reconciliation.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(evidence, ensure_ascii=False))
