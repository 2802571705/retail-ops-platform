"""E05：从干净源码独立部署后的真实交易、迁移、代理静态资源及重启持久化。"""
import os
import subprocess
import time
from pathlib import Path

import psycopg
from playwright.sync_api import expect

from remaining_support import (balances,config,connect,evidence,ids,new_context,paid,pay,rows,shop,sign_in,submit)


def compose(*args):
    return subprocess.run(["docker","compose","-p",os.environ["RETAILOPS_E05_PROJECT"],"--env-file",os.environ["RETAILOPS_REMAINING_CONFIG"],"-f","docker-compose.yml","-f","compose.deploy.yml",*args],cwd=os.environ["RETAILOPS_E05_SOURCE"],check=True,capture_output=True,text=True,encoding="utf-8",errors="replace").stdout.strip()


def test_e05_clean_deployment_and_persistence(page):
    cfg=config()
    assert cfg["POSTGRES_DB"]=="retailops_e05"
    assert rows("SELECT version_num FROM alembic_version")==[("20261115_0001",)]
    assert rows("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")==[(24,)]
    assert rows("SELECT count(*) FROM stores")==[(0,)]
    assert rows("SELECT count(*) FROM orders")==[(0,)]
    migrate=compose("ps","-a","-q","migrate")
    assert migrate
    assert subprocess.check_output(["docker","inspect","--format","{{.State.ExitCode}}",migrate],text=True).strip()=="0"
    ctx=new_context()
    sid,pid,uid=ids(ctx)
    # 经同源 Nginx 真实获取提交版本中的静态图片，并核对其原始字节。
    asset=Path(os.environ["RETAILOPS_E05_SOURCE"])/"frontend/public/products/DRINK-001.jpg"
    response=page.request.get(ctx["base_url"]+"/products/DRINK-001.jpg")
    assert response.status==200 and response.body()==asset.read_bytes()
    sign_in(page,ctx,"consumer")
    shop(page,ctx).click()
    oid=submit(page)
    pay(page)
    paid(ctx,oid)
    compose("restart","db")
    deadline=time.monotonic()+90
    while True:
        try:
            with connect() as db:
                db.execute("SELECT 1")
            break
        except psycopg.OperationalError:
            if time.monotonic()>=deadline: raise
            time.sleep(1)
    compose("restart","mcp","backend","frontend")
    deadline=time.monotonic()+90
    while True:
        try:
            response=page.request.get(ctx["base_url"]+"/api/stores",timeout=5000)
            if response.ok: break
        except Exception:
            if time.monotonic()>=deadline: raise
        if time.monotonic()>=deadline: raise AssertionError("重启后同源业务接口未恢复")
        time.sleep(1)
    # 新浏览器会话读取同一真实订单，而不是使用旧页面的 React 状态。
    page.evaluate("sessionStorage.clear(); localStorage.clear()")
    sign_in(page,ctx,"consumer")
    page.get_by_role("button",name="我的订单",exact=False).click()
    record=page.locator("button.order-row").filter(has=page.get_by_text(f"订单 #{oid}",exact=True))
    # 消费者订单列表通过真实订单号进入详情。
    expect(record).to_be_visible(timeout=15000)
    expect(record).to_contain_text("已支付")
    record.click()
    expect(page.get_by_role("heading",name="已支付",exact=True)).to_be_visible(timeout=15000)
    expect(page.locator(".detail-totals .total strong")).to_have_text("¥15.00")
    paid(ctx,oid)
    assert rows("SELECT version_num FROM alembic_version")==[("20261115_0001",)]
    evidence("E05",git_commit=os.environ["RETAILOPS_E05_COMMIT"],compose_project=os.environ["RETAILOPS_E05_PROJECT"],db_port=int(cfg["POSTGRES_PORT"]),web_port=int(cfg["WEB_PORT"]),database=cfg["POSTGRES_DB"],schema_tables=24,migration="20261115_0001",static_asset="DRINK-001.jpg",order_id=oid,stock=199,points=15,persistence_after_restart=True,platform=os.name)
