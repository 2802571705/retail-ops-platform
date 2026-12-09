"""RetailOps 三类角色真实浏览器业务旅程。"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from playwright.sync_api import Page, expect


def login(page: Page, ctx: dict, account: dict, role_label: str) -> None:
    page.goto(ctx["base_url"], wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="欢迎回来")).to_be_visible()
    page.get_by_label("邮箱").fill(account["email"])
    page.get_by_label("密码").fill(account["password"])
    page.get_by_role("button", name="登录", exact=True).click()
    expect(page.get_by_text(role_label, exact=True)).to_be_visible(timeout=15000)


def click_nav(page: Page, label: str) -> None:
    page.get_by_role("button", name=re.compile(re.escape(label))).click()


def accept_confirm(page: Page) -> None:
    page.once("dialog", lambda dialog: dialog.accept())


def test_01_consumer_registration_and_login(page: Page, ui_context: dict) -> None:
    """从注册页面创建真实消费者账号，再使用新账号登录。"""
    email = f"qa-ui-register-{uuid.uuid4().hex[:10]}@retailops.com"
    password = "QaUiRegister_2026!"
    page.goto(ui_context["base_url"], wait_until="domcontentloaded")
    page.get_by_role("button", name="没有账号？注册会员").click()
    page.get_by_label("昵称").fill("QA 浏览器注册会员")
    page.get_by_label("邮箱").fill(email)
    page.get_by_label("密码").fill(password)
    page.get_by_role("button", name="注册", exact=True).click()
    expect(page.get_by_text("注册成功，请使用该账号登录。", exact=True)).to_be_visible(timeout=15000)
    page.get_by_label("邮箱").fill(email)
    page.get_by_label("密码").fill(password)
    page.get_by_role("button", name="登录", exact=True).click()
    expect(page.get_by_text("普通用户", exact=True)).to_be_visible(timeout=15000)
    expect(page.get_by_role("heading", name="门店点单")).to_be_visible()


def test_02_store_admin_bundle_and_inventory(page: Page, ui_context: dict) -> None:
    """门店管理员创建套餐并调整库存，验证业务数据回显。"""
    login(page, ui_context, ui_context["store_admin"], "门店管理员")
    product_name = ui_context["product"]["name"]

    click_nav(page, "商品管理")
    expect(page.get_by_text(product_name, exact=True)).to_be_visible(timeout=15000)

    click_nav(page, "套餐管理")
    page.get_by_role("button", name="新建套餐").click()
    expect(page.get_by_role("heading", name="创建套餐")).to_be_visible()
    bundle_name = f"QA端到端套餐-{ui_context['run_suffix']}"
    page.get_by_label("套餐名称").fill(bundle_name)
    page.get_by_label("售价（元）").fill("25.00")
    page.get_by_label(re.compile(re.escape(product_name))).fill("1")
    page.get_by_role("button", name="确认提交").click()
    expect(page.get_by_text("套餐已保存。", exact=True)).to_be_visible(timeout=15000)
    ui_context["bundle"] = {"name": bundle_name, "price_cents": 2500}

    click_nav(page, "库存管理")
    row = page.get_by_role("row").filter(has_text=product_name)
    row.get_by_role("button", name="调整库存").click()
    page.get_by_label("变动数量（正数补货，负数扣减）").fill("5")
    page.get_by_label("调整原因").fill("QA 浏览器端到端库存调整")
    page.get_by_role("button", name="确认提交").click()
    expect(page.get_by_text("调整成功 · 当前库存 205", exact=False)).to_be_visible(timeout=15000)


def test_03_consumer_bundle_order_payment_and_member(page: Page, ui_context: dict) -> None:
    """消费者通过真实前端浏览套餐、建单、支付并查看会员积分。"""
    login(page, ui_context, ui_context["consumer"], "普通用户")
    page.get_by_label("切换门店").select_option(str(ui_context["store"]["id"]))
    bundle_name = ui_context["bundle"]["name"]
    add_button = page.get_by_role("button", name=f"添加{bundle_name}")
    expect(add_button).to_be_enabled(timeout=15000)
    add_button.click()
    submit = page.get_by_role("button", name="提交订单")
    expect(submit).to_be_enabled(timeout=10000)
    submit.click()
    expect(page.get_by_role("heading", name="待支付")).to_be_visible(timeout=15000)
    expect(page.get_by_text(bundle_name, exact=True)).to_be_visible()
    accept_confirm(page)
    page.get_by_role("button", name="确认支付").click()
    expect(page.get_by_role("heading", name="已支付")).to_be_visible(timeout=15000)

    click_nav(page, "会员中心")
    points_text = page.locator(".points-value").inner_text(timeout=15000)
    points = int(re.search(r"\d+", points_text).group())
    assert points > 0, f"支付完成后会员积分应大于0，实际为：{points_text}"


def test_04_store_admin_points_coupon_create_and_issue(page: Page, ui_context: dict) -> None:
    """门店管理员调整已消费会员积分，创建门店券并向该会员发放。"""
    login(page, ui_context, ui_context["store_admin"], "门店管理员")
    consumer_id = str(ui_context["consumer"]["id"])
    display_name = ui_context["consumer"]["display_name"]

    click_nav(page, "会员与积分")
    row = page.get_by_role("row").filter(has_text=consumer_id)
    expect(row).to_be_visible(timeout=15000)
    row.get_by_role("button", name="详情 / 调整").click()
    page.get_by_label("积分变动（正数增加，负数扣减）").fill("10")
    page.get_by_label("调整原因").fill("QA 浏览器端到端积分调整")
    page.get_by_role("button", name="确认提交").click()
    expect(page.get_by_text("积分调整成功", exact=False)).to_be_visible(timeout=15000)

    click_nav(page, "优惠券管理")
    page.get_by_role("button", name="新建门店券").click()
    coupon_name = f"QA端到端优惠券-{ui_context['run_suffix']}"
    page.get_by_label("优惠券名称").fill(coupon_name)
    page.get_by_label("最低消费（元）").fill("10.00")
    page.get_by_label("优惠金额（元）").fill("1.00")
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    start = (now - timedelta(days=1)).replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S")
    end = (now + timedelta(days=30)).replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S")
    start_input = page.locator("input[placeholder='请选择开始时间']")
    end_input = page.locator("input[placeholder='请选择结束时间']")
    start_input.fill(start)
    start_input.press("Enter")
    end_input.fill(end)
    end_input.press("Enter")
    page.get_by_role("button", name="确认提交").click()
    expect(page.get_by_text("优惠券模板已保存。", exact=True)).to_be_visible(timeout=15000)

    coupon_row = page.get_by_role("row").filter(has_text=coupon_name)
    coupon_row.get_by_role("button", name="发放").click()
    expect(page.get_by_role("heading", name=f"发放 · {coupon_name}")).to_be_visible()
    page.get_by_label("本店会员 ID").fill(consumer_id)
    page.get_by_role("button", name="确认提交").click()
    expect(page.get_by_text("发放成功", exact=False)).to_be_visible(timeout=15000)
    ui_context["coupon"] = {"name": coupon_name, "discount_cents": 100}


def test_05_consumer_coupon_redemption_and_cancel(page: Page, ui_context: dict) -> None:
    """消费者使用已发放优惠券完成支付，并取消另一笔待支付订单。"""
    login(page, ui_context, ui_context["consumer"], "普通用户")
    page.get_by_label("切换门店").select_option(str(ui_context["store"]["id"]))
    product_name = ui_context["product"]["name"]
    page.get_by_role("button", name=f"添加{product_name}").click()
    coupon_select = page.get_by_label("优惠券")
    expect(coupon_select).to_be_enabled(timeout=15000)
    coupon_select.select_option(label=f"{ui_context['coupon']['name']} · 减¥1.00")
    page.get_by_role("button", name="提交订单").click()
    expect(page.get_by_role("heading", name="待支付")).to_be_visible(timeout=15000)
    expect(page.get_by_text("¥14.00", exact=True)).to_be_visible()
    accept_confirm(page)
    page.get_by_role("button", name="确认支付").click()
    expect(page.get_by_role("heading", name="已支付")).to_be_visible(timeout=15000)

    click_nav(page, "门店点单")
    page.get_by_role("button", name=f"添加{product_name}").click()
    page.get_by_role("button", name="提交订单").click()
    expect(page.get_by_role("heading", name="待支付")).to_be_visible(timeout=15000)
    accept_confirm(page)
    page.get_by_role("button", name="取消订单").click()
    expect(page.get_by_role("heading", name="已取消")).to_be_visible(timeout=15000)


def test_06_store_counter_order_payment_and_fulfillment(page: Page, ui_context: dict) -> None:
    """门店管理员通过柜台代下单、支付并完成履约。"""
    login(page, ui_context, ui_context["store_admin"], "门店管理员")
    click_nav(page, "柜台代下单")
    page.get_by_label("消费者 ID（首次到店可直接输入）").fill(str(ui_context["consumer"]["id"]))
    page.get_by_label(f"{ui_context['product']['name']} 数量").fill("1")
    page.get_by_role("button", name="确认提交").click()
    expect(page.get_by_role("heading", name=re.compile(r"订单 #\d+"))).to_be_visible(timeout=15000)

    accept_confirm(page)
    page.get_by_role("button", name="确认支付").click()
    expect(page.get_by_text("已支付", exact=True)).to_be_visible(timeout=15000)
    accept_confirm(page)
    page.get_by_role("button", name="完成制作").click()
    expect(page.get_by_text("已完成", exact=True)).to_be_visible(timeout=15000)


def test_07_hq_sales_detail_and_analytics_pages(page: Page, ui_context: dict) -> None:
    """总部管理员查看商品销售明细并进入七类经营分析页面。"""
    login(page, ui_context, ui_context["hq_admin"], "总部管理员")
    expect(page.get_by_role("heading", name="经营总览")).to_be_visible(timeout=15000)
    page.get_by_role("button", name="查看销售明细").click()
    page.get_by_role("button", name="逐笔成交明细").click()
    expect(page.get_by_text(ui_context["product"]["name"], exact=True)).to_be_visible(timeout=15000)

    for label in ["门店业绩", "商品销量", "会员消费", "员工业绩", "促销效果", "库存预警"]:
        click_nav(page, label)
        expect(page.get_by_role("heading", name=label)).to_be_visible(timeout=15000)
        expect(page.locator("main")).to_be_visible()


def test_08_hq_store_employee_management_and_employee_login(page: Page, ui_context: dict) -> None:
    """总部创建门店与员工账号，再使用新员工账号验证门店角色路由。"""
    login(page, ui_context, ui_context["hq_admin"], "总部管理员")
    click_nav(page, "门店管理")
    page.get_by_role("button", name="新增门店").click()
    new_store_name = f"QA总部新建门店-{ui_context['run_suffix']}"
    page.get_by_label("门店名称").fill(new_store_name)
    page.get_by_label("城市").fill("长沙")
    page.get_by_label("地址").fill("QA 总部管理页面创建地址")
    page.get_by_label("营业状态").select_option("OPEN")
    page.get_by_role("button", name="确认保存").click()
    expect(page.get_by_text("门店信息已保存。", exact=True)).to_be_visible(timeout=15000)

    click_nav(page, "员工管理")
    page.get_by_role("button", name="新增员工").click()
    employee = ui_context["employee_to_create"]
    page.get_by_label("员工姓名").fill(employee["name"])
    page.get_by_label("所属门店").select_option(str(ui_context["store"]["id"]))
    page.get_by_label("登录账号").select_option("true")
    page.get_by_label("登录邮箱").fill(employee["email"])
    page.get_by_label("初始密码").fill(employee["password"])
    page.get_by_role("button", name="确认保存").click()
    expect(page.get_by_text(employee["email"], exact=True)).to_be_visible(timeout=15000)

    page.get_by_role("button", name="退出").click()
    page.get_by_label("邮箱").fill(employee["email"])
    page.get_by_label("密码").fill(employee["password"])
    page.get_by_role("button", name="登录", exact=True).click()
    expect(page.get_by_text("门店管理员", exact=True)).to_be_visible(timeout=15000)
    expect(page.get_by_role("heading", name="门店工作台")).to_be_visible(timeout=15000)


def test_09_mobile_consumer_catalog_and_cart(page: Page, ui_context: dict) -> None:
    """在移动端视口完成登录、商品选择和购物车交互。"""
    page.set_viewport_size({"width": 390, "height": 844})
    login(page, ui_context, ui_context["consumer"], "普通用户")
    page.get_by_label("切换门店").select_option(str(ui_context["store"]["id"]))
    product_name = ui_context["product"]["name"]
    add = page.get_by_role("button", name=f"添加{product_name}")
    expect(add).to_be_visible(timeout=15000)
    add.click()
    expect(page.get_by_role("heading", name="购物车")).to_be_visible()
    expect(page.get_by_role("button", name="提交订单")).to_be_enabled()
