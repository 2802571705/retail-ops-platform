"""E02–E05 共用独立夹具和真实浏览器业务操作。"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from uuid import uuid4

import psycopg
from dotenv import dotenv_values
from playwright.sync_api import Page, expect
from pwdlib import PasswordHash

from test_ui import accept_confirm, click_nav, login

ROOT = Path(__file__).resolve().parents[3]


def config():
    path = Path(os.environ.get("RETAILOPS_REMAINING_CONFIG", ROOT / ".env.qa"))
    cfg = dotenv_values(path)
    name, port = cfg["POSTGRES_DB"], int(cfg["POSTGRES_PORT"])
    assert (name == "retailops_qa" and port == 5434) or (name == "retailops_e05" and port not in (5432, 5433, 5434))
    return cfg


def connect(readonly=True):
    cfg = config()
    db = psycopg.connect(host="127.0.0.1", port=int(cfg["POSTGRES_PORT"]), dbname=cfg["POSTGRES_DB"],
                        user=cfg["POSTGRES_USER"], password=cfg["POSTGRES_PASSWORD"], autocommit=readonly,
                        options="-c default_transaction_read_only=on" if readonly else "")
    assert db.execute("SELECT current_database()").fetchone() == (cfg["POSTGRES_DB"],)
    return db


def new_context(long_name=False):
    cfg = config()
    suffix = uuid4().hex[:10]
    password = f"QaUI_{uuid4().hex}!"
    digest = PasswordHash.recommended().hash(password)
    name = ("兼容性长中文商品名称用于验证不同分辨率的完整商品信息显示" if long_name else "QA剩余验收商品") + "-" + suffix
    store_name = ("兼容性长中文门店名称用于验证总部销售图表展示" if long_name else "QA剩余验收门店") + "-" + suffix
    sku = f"QAEND-{suffix}"
    ctx = {"base_url": f"http://127.0.0.1:{5174 if cfg['POSTGRES_DB']=='retailops_qa' else cfg['WEB_PORT']}",
           "database": cfg["POSTGRES_DB"], "run_suffix": suffix}
    with connect(False) as db:
        sid = db.execute("INSERT INTO stores(name,city,address) VALUES (%s,'长沙','QA 独立验收地址') RETURNING id", (store_name,)).fetchone()[0]
        pid = db.execute("INSERT INTO products(sku,name,category) VALUES (%s,%s,'QA测试饮品') RETURNING id", (sku,name)).fetchone()[0]
        db.execute("INSERT INTO store_products(store_id,product_id,price_cents,estimated_cost_cents,min_price_cents,max_price_cents) VALUES (%s,%s,1500,500,500,3000)", (sid,pid))
        db.execute("INSERT INTO inventory(store_id,product_id,available_qty) VALUES (%s,%s,200)", (sid,pid))
        for key, role in (("consumer","CONSUMER"),("store_admin","STORE_ADMIN"),("hq_admin","HQ_ADMIN")):
            email = f"qa-end-{key.replace('_','-')}-{suffix}@retailops.com"
            uid = db.execute("INSERT INTO users(email,password_hash,display_name,role,status) VALUES (%s,%s,%s,%s,'ACTIVE') RETURNING id", (email,digest,f"QA {key}",role)).fetchone()[0]
            ctx[key] = {"id":uid,"email":email,"password":password}
            if role == "CONSUMER":
                db.execute("INSERT INTO member_accounts(user_id,points_balance) VALUES (%s,0)", (uid,))
            elif role == "STORE_ADMIN":
                ctx[key]["employee_id"] = db.execute("INSERT INTO employees(store_id,user_id,name,status) VALUES (%s,%s,'QA 门店员工','ACTIVE') RETURNING id", (sid,uid)).fetchone()[0]
    ctx.update(store={"id":sid,"name":store_name},product={"id":pid,"name":name,"sku":sku})
    return ctx


def ids(ctx):
    return ctx["store"]["id"], ctx["product"]["id"], ctx["consumer"]["id"]


def rows(sql, *params):
    with connect() as db:
        return db.execute(sql, params).fetchall()


def balances(ctx, stock, points):
    sid,pid,uid = ids(ctx)
    assert rows("SELECT available_qty FROM inventory WHERE store_id=%s AND product_id=%s",sid,pid) == [(stock,)]
    assert rows("SELECT points_balance FROM member_accounts WHERE user_id=%s",uid) == [(points,)]


def order_ids(ctx):
    sid,_,uid = ids(ctx)
    return rows("SELECT id FROM orders WHERE store_id=%s AND user_id=%s ORDER BY id",sid,uid)


def no_effects(oid, status="PENDING_PAYMENT"):
    assert rows("SELECT status,paid_at FROM orders WHERE id=%s",oid) == [(status,None)]
    for table in ("payments","inventory_ledger","points_ledger"):
        assert rows(f"SELECT count(*) FROM {table} WHERE order_id=%s",oid) == [(0,)]


def paid(ctx, oid, amount=1500, qty=1, stock=199, points=15):
    _,pid,_ = ids(ctx)
    assert rows("SELECT status,payable_cents,paid_at IS NOT NULL FROM orders WHERE id=%s",oid) == [("PAID",amount,True)]
    assert rows("SELECT amount_cents,status FROM payments WHERE order_id=%s",oid) == [(amount,"SUCCEEDED")]
    assert rows("SELECT product_id,delta_qty,reason FROM inventory_ledger WHERE order_id=%s",oid) == [(pid,-qty,"SALE")]
    assert rows("SELECT delta_points,reason,balance_before,balance_after FROM points_ledger WHERE order_id=%s",oid) == [(points,"EARN",0,points)]
    balances(ctx,stock,points)


def sign_in(page, ctx, account):
    roles = {"consumer":"普通用户","store_admin":"门店管理员","hq_admin":"总部管理员"}
    login(page,ctx,ctx[account],roles[account])


def shop(page,ctx):
    store = page.locator(".store-panel h2")
    expect(store).not_to_have_text("暂无营业门店",timeout=15000)
    select = page.get_by_label("切换门店")
    select.select_option(str(ctx["store"]["id"]))
    expect(select).to_have_value(str(ctx["store"]["id"]))
    expect(store).to_have_text(ctx["store"]["name"],timeout=15000)
    add = page.get_by_role("button",name=f"添加{ctx['product']['name']}",exact=True)
    expect(add).to_be_enabled(timeout=15000)
    return add


def submit(page, amount="¥15.00"):
    expect(page.locator(".cart .total strong")).to_have_text(amount)
    page.get_by_role("button",name="提交订单",exact=True).click()
    expect(page.get_by_role("heading",name="待支付",exact=True)).to_be_visible(timeout=15000)
    expect(page.locator(".detail-totals .total strong")).to_have_text(amount)
    return int(re.search(r"\d+",page.locator(".detail-head .eyebrow").inner_text()).group())


def pay(page):
    accept_confirm(page)
    page.get_by_role("button",name="确认支付",exact=True).click()
    expect(page.get_by_role("heading",name="已支付",exact=True)).to_be_visible(timeout=15000)


def edit_price(page,ctx):
    sign_in(page,ctx,"store_admin")
    click_nav(page,"商品管理")
    page.get_by_role("row").filter(has_text=ctx["product"]["sku"]).get_by_role("button",name="编辑",exact=True).click()
    page.get_by_label("售价（元）",exact=True).fill("16.00")
    page.get_by_label("变更原因").fill("QA 真实门店调价")
    page.get_by_role("button",name="确认提交",exact=True).click()
    expect(page.get_by_text("商品配置已保存。",exact=True)).to_be_visible(timeout=15000)
    sid,pid,_ = ids(ctx)
    assert rows("SELECT price_cents,price_version FROM store_products WHERE store_id=%s AND product_id=%s",sid,pid) == [(1600,2)]


def evidence(case, **data):
    out = Path(os.environ["RETAILOPS_UI_EVIDENCE_DIR"])
    out.mkdir(parents=True,exist_ok=True)
    record = {"case":case,**data,"result":"PASS"}
    (out / f"{case}.json").write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(record,ensure_ascii=False))
