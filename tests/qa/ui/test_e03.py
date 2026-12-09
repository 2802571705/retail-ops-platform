"""E03：Chromium/Firefox 两种桌面尺寸下的真实业务、键盘与图表。"""
from datetime import datetime,timedelta
import os
import re
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import sync_playwright,expect

from remaining_support import (click_nav,evidence,ids,new_context,paid,pay,rows,shop,sign_in,submit)


@pytest.fixture(scope="module",params=["chromium","firefox"])
def browser(request):
    with sync_playwright() as p:
        instance=getattr(p,request.param).launch(headless=os.getenv("RETAILOPS_UI_HEADLESS","1")!="0")
        yield instance
        instance.close()


@pytest.mark.parametrize("viewport",[(1280,720),(1440,1000)],ids=["1280x720","1440x1000"])
def test_e03_compatibility(page,viewport):
    ctx=new_context(long_name=True)
    sid,pid,uid=ids(ctx)
    width,height=viewport
    page.set_viewport_size({"width":width,"height":height})
    engine=page.context.browser.browser_type.name
    page.goto(ctx["base_url"],wait_until="domcontentloaded")
    email=page.get_by_label("邮箱")
    password=page.get_by_label("密码")
    button=page.get_by_role("button",name="登录",exact=True)
    email.fill(ctx["consumer"]["email"])
    email.press("Tab")
    expect(password).to_be_focused()
    password.fill(ctx["consumer"]["password"])
    password.press("Tab")
    expect(button).to_be_focused()
    button.press("Enter")
    expect(page.get_by_text("普通用户",exact=True)).to_be_visible(timeout=15000)
    add=shop(page,ctx)
    expect(page.locator("article.product").filter(has=add).get_by_role("heading",name=ctx["product"]["name"],exact=True)).to_be_visible()
    add.focus()
    expect(add).to_be_focused()
    add.press("Enter")
    expect(page.locator(".cart .cart-line strong")).to_have_text(ctx["product"]["name"])
    oid=submit(page)
    pay(page)
    paid(ctx,oid)
    page.get_by_role("button",name="退出",exact=True).click()
    sign_in(page,ctx,"store_admin")
    click_nav(page,"优惠券管理")
    page.get_by_role("button",name="新建门店券").click()
    coupon=f"兼容性中文长名称优惠券-{ctx['run_suffix']}"
    page.get_by_label("优惠券名称").fill(coupon)
    page.get_by_label("最低消费（元）").fill("10.00")
    page.get_by_label("优惠金额（元）").fill("1.00")
    now=datetime.now(ZoneInfo("Asia/Shanghai"))
    targets=(now-timedelta(days=1),now+timedelta(days=30))
    for placeholder,target in zip(("请选择开始时间","请选择结束时间"),targets):
        field=page.get_by_placeholder(placeholder,exact=True)
        field.click()
        popup=page.locator(".ant-picker-dropdown:visible")
        expect(popup).to_be_visible()
        month_delta=(target.year-now.year)*12+target.month-now.month
        for _ in range(abs(month_delta)):
            direction="next" if month_delta>0 else "prev"
            popup.locator(f".ant-picker-header-{direction}-btn").click()
        date=target.strftime("%Y-%m-%d")
        popup.locator(f'td[title="{date}"]').click()
        popup.locator("button.ant-picker-ok").click()
        expect(popup).not_to_be_visible()
        expect(field).to_have_value(re.compile(rf"^{date} \d{{2}}:\d{{2}}:\d{{2}}$"))
    page.get_by_role("button",name="确认提交",exact=True).click()
    expect(page.get_by_text("优惠券模板已保存。",exact=True)).to_be_visible(timeout=15000)
    tpl=rows("SELECT id,min_spend_cents,discount_cents,(starts_at AT TIME ZONE 'Asia/Shanghai')::date,(ends_at AT TIME ZONE 'Asia/Shanghai')::date FROM coupon_templates WHERE store_id=%s AND name=%s",sid,coupon)
    assert len(tpl)==1 and tpl[0][1:]==(1000,100,targets[0].date(),targets[1].date())
    page.get_by_role("row").filter(has_text=coupon).get_by_role("button",name="发放",exact=True).click()
    page.get_by_label("本店会员 ID").fill(str(uid))
    page.get_by_role("button",name="确认提交",exact=True).click()
    expect(page.get_by_text("发放成功",exact=False)).to_be_visible(timeout=15000)
    assert rows("SELECT status FROM user_coupons WHERE user_id=%s AND template_id=%s",uid,tpl[0][0])==[("AVAILABLE",)]
    page.get_by_role("button",name="退出",exact=True).click()
    sign_in(page,ctx,"hq_admin")
    day=rows("SELECT (paid_at AT TIME ZONE 'Asia/Shanghai')::date FROM orders WHERE id=%s",oid)[0][0].isoformat()
    filters=page.locator(".hq-filter")
    filters.get_by_label("开始日期").fill(day)
    filters.get_by_label("结束日期").fill(day)
    filters.get_by_label("门店范围").select_option(str(sid))
    filters.get_by_role("button",name="查询数据",exact=True).click()
    expect(page.locator(".hq-scope")).to_contain_text(ctx["store"]["name"])
    metric=page.locator(".hq-metric").filter(has=page.get_by_text("实付销售额",exact=True))
    expect(metric.locator("strong")).to_have_text("¥15.00",timeout=15000)
    chart=page.get_by_role("img",name="按日销售趋势图")
    expect(chart).to_be_visible(timeout=15000)
    box=chart.bounding_box()
    assert box and box["width"]>0 and box["height"]>0
    page.get_by_text("查看每日明细",exact=True).click()
    expect(page.get_by_role("row").filter(has=page.get_by_role("cell",name=day,exact=True)).get_by_role("cell")).to_have_text([day,"¥15.00","1"])
    evidence(f"E03_{engine}_{width}x{height}",browser=engine,browser_version=page.context.browser.version,viewport=list(viewport),order_id=oid,keyboard_focus=True,coupon_date_picker=True,long_chinese_text=True,chart_and_daily_values=True)
