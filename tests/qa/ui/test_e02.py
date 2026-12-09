"""E02：实际浏览器故障交互、原键恢复及数据库副作用。"""
from datetime import datetime, timedelta
import re
from zoneinfo import ZoneInfo

from playwright.sync_api import expect

from remaining_support import (accept_confirm, balances, click_nav, connect, edit_price, evidence, ids,
                               new_context, no_effects, order_ids, paid, pay, rows, shop, sign_in, submit)


def test_e02_01_price_changed(page):
    ctx = new_context()
    sign_in(page,ctx,"consumer")
    shop(page,ctx).click()
    other = page.context.browser.new_context(locale="zh-CN",timezone_id="Asia/Shanghai")
    try:
        edit_price(other.new_page(),ctx)
    finally:
        other.close()
    with page.expect_response(lambda r: r.url.endswith("/api/orders") and r.request.method=="POST") as result:
        page.get_by_role("button",name="提交订单",exact=True).click()
    assert result.value.status == 409 and result.value.json()["error"]["code"] == "PRICE_CHANGED"
    expect(page.get_by_role("alert")).to_contain_text("售价版本已变化")
    assert order_ids(ctx)==[]
    balances(ctx,200,0)
    page.get_by_role("button",name="刷新商品与权益").click()
    expect(page.locator(".cart .total strong")).to_have_text("¥16.00",timeout=15000)
    oid=submit(page,"¥16.00")
    no_effects(oid)
    assert rows("SELECT unit_price_cents,price_version_snapshot FROM order_items WHERE order_id=%s",oid)==[(1600,2)]
    pay(page)
    paid(ctx,oid,1600,points=16)
    evidence("E02_01",order_id=oid,price_changed="409",new_price_cents=1600,stock=199,points=16)


def test_e02_02_out_of_stock(page):
    ctx = new_context()
    sign_in(page,ctx,"consumer")
    shop(page,ctx).click()
    oid=submit(page)
    other=page.context.browser.new_context(locale="zh-CN",timezone_id="Asia/Shanghai")
    try:
        p=other.new_page()
        sign_in(p,ctx,"store_admin")
        click_nav(p,"库存管理")
        p.get_by_role("row").filter(has_text=ctx["product"]["sku"]).get_by_role("button",name="调整库存").click()
        p.get_by_label("变动数量（正数补货，负数扣减）").fill("-200")
        p.get_by_label("调整原因").fill("QA 库存被其他业务消耗前置")
        p.get_by_role("button",name="确认提交").click()
        expect(p.get_by_text("调整成功 · 当前库存 0",exact=False)).to_be_visible(timeout=15000)
    finally:
        other.close()
    accept_confirm(page)
    with page.expect_response(lambda r:r.url.endswith(f"/api/orders/{oid}/pay")) as result:
        page.get_by_role("button",name="确认支付",exact=True).click()
    assert result.value.status==409 and result.value.json()["error"]["code"]=="OUT_OF_STOCK"
    expect(page.get_by_role("alert")).to_contain_text("库存不足")
    expect(page.get_by_role("heading",name="待支付",exact=True)).to_be_visible()
    no_effects(oid)
    balances(ctx,0,0)
    accept_confirm(page)
    page.get_by_role("button",name="取消订单",exact=True).click()
    expect(page.get_by_role("heading",name="已取消",exact=True)).to_be_visible(timeout=15000)
    no_effects(oid,"CANCELLED")
    balances(ctx,0,0)
    evidence("E02_02",order_id=oid,error="OUT_OF_STOCK",status="CANCELLED",payment_count=0,stock=0,points=0)


def test_e02_03_lost_responses_recover_original_keys(page):
    ctx=new_context()
    sign_in(page,ctx,"consumer")
    shop(page,ctx).click()
    requests=[]
    def lose_first(route):
        request=route.request
        if request.method!="POST":
            route.continue_(); return
        key=request.headers["idempotency-key"]
        requests.append(key)
        if len(requests)%2==1:
            # 请求真的到达服务端且提交；只丢弃返回浏览器的响应。
            response=route.fetch(max_redirects=0)
            assert response.ok, response.status
            route.abort("failed")
        else:
            route.continue_()
    page.route("**/api/orders",lose_first)
    page.get_by_role("button",name="提交订单",exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("响应未确认",timeout=15000)
    recover=page.get_by_role("button",name="恢复原建单请求",exact=True)
    expect(recover).to_be_enabled(timeout=15000)
    records=order_ids(ctx)
    assert len(records)==1
    oid=records[0][0]
    no_effects(oid)
    balances(ctx,200,0)
    recover.click()
    expect(page.get_by_role("heading",name="待支付",exact=True)).to_be_visible(timeout=15000)
    assert order_ids(ctx)==[(oid,)] and len(requests)==2 and requests[0]==requests[1]
    page.unroute("**/api/orders",lose_first)
    page.route(f"**/api/orders/{oid}/pay",lose_first)
    accept_confirm(page)
    page.get_by_role("button",name="确认支付",exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("响应未确认",timeout=15000)
    expect(page.get_by_role("heading",name="待支付",exact=True)).to_be_visible()
    paid(ctx,oid)
    pay(page)
    assert len(requests)==4 and requests[2]==requests[3] and requests[0]!=requests[2]
    assert order_ids(ctx)==[(oid,)]
    paid(ctx,oid)
    evidence("E02_03",order_id=oid,create_key_reused=True,pay_key_reused=True,order_count=1,payment_count=1,stock=199,points=15)


def test_e02_04_expired_session(page):
    ctx=new_context()
    sign_in(page,ctx,"consumer")
    shop(page,ctx).click()
    # 只破坏本地登录凭据，真实后端负责返回401；不伪造接口响应。
    page.evaluate("sessionStorage.setItem('retailops.consumer.token','invalid-expired-session')")
    with page.expect_response(lambda r:r.url.endswith("/api/auth/me")) as result:
        page.reload(wait_until="domcontentloaded")
    assert result.value.status==401
    expect(page.get_by_role("heading",name="欢迎回来")).to_be_visible(timeout=15000)
    expect(page.get_by_role("alert")).to_be_visible()
    assert order_ids(ctx)==[]
    balances(ctx,200,0)
    sign_in(page,ctx,"consumer")
    shop(page,ctx).click()
    oid=submit(page)
    pay(page)
    paid(ctx,oid)
    evidence("E02_04",order_id=oid,real_http_status=401,relogin=True)


def test_e02_05_stale_price_recommendation(page):
    ctx=new_context()
    sid,pid,uid=ids(ctx)
    # 历史经营夹具：上期5件、昨日0件，足量库存，规则应给出降价5%。
    # 通过真实交易产生完整支付/库存/积分记录，然后只平移历史时间以构造已结束业务日。
    sign_in(page,ctx,"consumer")
    add=shop(page,ctx)
    for _ in range(5): add.click()
    old=submit(page,"¥75.00")
    pay(page)
    paid(ctx,old,7500,5,195,75)
    yesterday=datetime.now(ZoneInfo("Asia/Shanghai")).date()-timedelta(days=1)
    historical=datetime.combine(yesterday-timedelta(days=1),datetime.min.time(),ZoneInfo("Asia/Shanghai"))+timedelta(hours=12)
    with connect(False) as db:
        db.execute("UPDATE orders SET created_at=%s,paid_at=%s WHERE id=%s",(historical,historical,old))
        db.execute("UPDATE payments SET paid_at=%s WHERE order_id=%s",(historical,old))
        for table in ("points_ledger","inventory_ledger"):
            db.execute(f"UPDATE {table} SET created_at=%s WHERE order_id=%s",(historical,old))
    page.get_by_role("button",name="退出",exact=True).click()
    sign_in(page,ctx,"hq_admin")
    click_nav(page,"智能经营")
    scope=page.locator("section.panel").filter(has=page.get_by_role("heading",name="经营分析范围",exact=True))
    scope.get_by_label("开始日期").fill(yesterday.isoformat())
    scope.get_by_label("结束日期").fill(yesterday.isoformat())
    store_select=scope.locator(".agent-fields select")
    store_select.select_option(str(sid))
    expect(store_select).to_have_value(str(sid))
    rules=page.locator("section.panel").filter(has=page.get_by_role("heading",name="确定性经营规则",exact=True))
    rules.get_by_role("button",name="查询实际数据",exact=True).click()
    row=rules.get_by_role("row").filter(has_text=ctx["product"]["name"])
    expect(row).to_contain_text("¥14.25",timeout=15000)
    accept_confirm(page)
    row.get_by_role("button",name="创建待审核建议").click()
    expect(page.get_by_role("status")).to_contain_text("尚未生效",timeout=15000)
    recs=rows("SELECT id,status,baseline_price_version,suggested_price_cents FROM price_recommendations WHERE store_id=%s AND product_id=%s",sid,pid)
    assert len(recs)==1 and recs[0][1:]==("PENDING",1,1425)
    rid=recs[0][0]
    other=page.context.browser.new_context(locale="zh-CN",timezone_id="Asia/Shanghai")
    try: edit_price(other.new_page(),ctx)
    finally: other.close()
    approval=page.locator("section.panel").filter(has=page.get_by_role("heading",name="总部调价审批",exact=True))
    r=approval.get_by_role("row").filter(has=page.get_by_role("cell",name=str(rid),exact=True))
    r.get_by_role("button",name="批准",exact=True).click()
    approval.get_by_label("审核原因").fill("QA 审核旧版本建议")
    with page.expect_response(lambda r:r.url.endswith(f"/api/hq/agent/recommendations/{rid}/review")) as result:
        approval.get_by_role("button",name="确认批准",exact=True).click()
    assert result.value.status==409 and result.value.json()["error"]["code"]=="PRICE_VERSION_CONFLICT"
    expect(page.get_by_role("alert")).to_contain_text("建议已失效",timeout=15000)
    approval.locator(".agent-fields select").select_option("STALE")
    expect(r).to_contain_text("已失效",timeout=15000)
    assert rows("SELECT status,reviewed_by,reviewed_at IS NOT NULL FROM price_recommendations WHERE id=%s",rid)==[("STALE",ctx["hq_admin"]["id"],True)]
    assert rows("SELECT price_cents,price_version FROM store_products WHERE store_id=%s AND product_id=%s",sid,pid)==[(1600,2)]
    assert rows("SELECT source,old_price_cents,new_price_cents,old_version,new_version FROM store_price_changes WHERE store_id=%s AND product_id=%s",sid,pid)==[("MANUAL",1500,1600,1,2)]
    balances(ctx,195,75)
    evidence("E02_05",recommendation_id=rid,conflict="PRICE_VERSION_CONFLICT",status="STALE",price_cents=1600,price_version=2)
