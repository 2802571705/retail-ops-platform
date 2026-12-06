"""QA.2：真实 Docker HTTP 并发、共享资源竞争及数据库对账。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier, Event
from zoneinfo import ZoneInfo

import pytest

from conftest import auth, balance, expect, inventory, key, order_body, order_facts
from test_business_api import (add_sku, assert_unpaid, coupon_fact, create_order,
                               issue, make_actor, marker_absent, set_points, template, write)
from test_analytics import midnight, sold


def race(client, requests):
    # 每个线程独立发送 HTTP 请求；屏障只协调客户端起跑，不假定数据库同时执行。
    gate = Barrier(len(requests))
    def send(spec):
        actor, method, path, body, idem = spec
        gate.wait(timeout=15)
        return client.request(method, path, json=body, headers=auth(actor['token'], idem))
    with ThreadPoolExecutor(max_workers=len(requests)) as pool:
        responses=list(pool.map(send, requests))
    print('并发响应：',[(spec[1],spec[2],r.status_code,r.headers.get('X-Request-ID')) for spec,r in zip(requests,responses)])
    return responses


def pay_spec(actor, oid):
    return (actor, 'POST', f'/orders/{oid}/pay', None, key())


def outcomes(responses, statuses):
    # 原始错误码与请求号保留在断言中，异常不能被当作正常业务拒绝。
    assert sorted(r.status_code for r in responses) == sorted(statuses), [
        (r.status_code, r.json().get('error'), r.headers.get('X-Request-ID')) for r in responses]


def assert_payment(db, oid, amount, quantities):
    order, payments, stocks, points = order_facts(db, oid)
    assert order['status'] == 'PAID' and order['paid_at'] is not None
    assert payments == [{'amount_cents': amount, 'status': 'SUCCEEDED'}]
    assert len(stocks) == len(quantities)
    assert {r['product_id']:r['delta_qty'] for r in stocks} == quantities
    assert all(r['reason']=='SALE' for r in stocks)
    assert sum(r['delta_points'] for r in points) == amount//100-order['points_used']


def assert_wallet(db, uid, expected):
    assert balance(db, uid) == expected
    row = db.execute('''SELECT COALESCE(SUM(l.delta_points),0) AS n FROM member_accounts a
                         LEFT JOIN points_ledger l ON l.account_id=a.id WHERE a.user_id=%s''',(uid,)).fetchone()
    assert row['n'] == expected


@pytest.mark.parametrize('short',[False,True],ids=['opposite_order','second_sku_short'])
def test_C06_multi_sku(client,db,user,make_actor,make_product,short):
    x=make_product(stock=1); y=add_sku(db,x['store'],stock=1); other=make_actor()
    a=order_body(x); a['items']+=order_body(y)['items']
    b={**a,'items':list(reversed(a['items']))}
    orders=[write(client,user,'/orders',a),write(client,other,'/orders',b)]
    # 建单后库存变为不足，避免建单阶段提前拒绝而没有进入支付事务。
    if short:
        manager=make_actor('STORE_ADMIN',x['store'])
        write(client,manager,f'/admin/stores/{x["store"]}/stock-adjustments',
              {'product_id':y['product'],'delta_qty':-1,'reason':'QA支付前库存变化'})
    actors=[user,other]; specs=[pay_spec(u,o['id']) for u,o in zip(actors,orders)]
    responses=race(client,specs); outcomes(responses,[409,409] if short else [200,409])
    for u,o,r,spec in zip(actors,orders,responses,specs):
        if r.status_code==200:
            expect(r,200); assert_payment(db,o['id'],2500,{x['product']:-1,y['product']:-1}); assert_wallet(db,u['id'],25)
        else:
            expect(r,409,'OUT_OF_STOCK'); assert_unpaid(db,o['id']); marker_absent(db,u,spec[-1]); assert_wallet(db,u['id'],0)
    assert inventory(db,x)==int(short) and inventory(db,y)==0


@pytest.mark.parametrize('resource',['coupon','wallet'])
def test_C07_C08_shared_benefit(client,db,user,make_product,resource):
    # 不同门店库存互不竞争，使失败直接归因于共享券或共享积分账户。
    is_coupon=resource=='coupon'; price=1500 if is_coupon else 90
    products=[make_product(price=price,stock=2) for _ in range(2)]
    cid=issue(db,user['id'],template(db,None,minimum=0,discount=200)) if is_coupon else None
    if not is_coupon: set_points(db,user['id'],15)
    orders=[create_order(client,user,p,coupon=cid,points=0 if is_coupon else 15) for p in products]
    specs=[pay_spec(user,o['id']) for o in orders]; responses=race(client,specs)
    outcomes(responses,[200,409]); amount=1300 if is_coupon else 75
    winner=None
    for p,o,r,spec in zip(products,orders,responses,specs):
        if r.status_code==200:
            expect(r,200); winner=o['id']; assert_payment(db,winner,amount,{p['product']:-1}); assert inventory(db,p)==1
        else:
            expect(r,409,'COUPON_INVALID' if is_coupon else 'POINTS_INSUFFICIENT')
            assert_unpaid(db,o['id']); marker_absent(db,user,spec[-1]); assert inventory(db,p)==2
    assert_wallet(db,user['id'],13 if is_coupon else 0)
    if cid:
        row=coupon_fact(db,cid); assert row['status']=='REDEEMED' and row['redeemed_order_id']==winner


@pytest.mark.parametrize('ordered',[True,False],ids=['cancel_first','unordered'])
def test_C09_cancel_race(client,db,user,make_product,ordered):
    p=make_product(stock=1); oid=create_order(client,user,p)['id']
    pay_req=pay_spec(user,oid); cancel_req=(user,'POST',f'/orders/{oid}/cancel',None,key())
    if ordered:
        # 两个客户端任务同时提交，但支付须等待取消接口返回已提交结果。
        # 此组验证取消胜出分支，不声称安排了数据库锁队列的内部交错。
        gate=Barrier(2); committed=Event()
        def cancel():
            gate.wait(timeout=15)
            try:
                r=client.post(cancel_req[2],headers=auth(user['token'],cancel_req[-1])); expect(r,200); return r
            finally: committed.set()
        def pay_after():
            gate.wait(timeout=15); assert committed.wait(35)
            return client.post(pay_req[2],headers=auth(user['token'],pay_req[-1]))
        with ThreadPoolExecutor(max_workers=2) as pool:
            a=pool.submit(cancel); b=pool.submit(pay_after); responses=[b.result(),a.result()]
        assert responses[0].status_code==409
    else: responses=race(client,[pay_req,cancel_req])
    outcomes(responses,[200,409])
    print('支付取消结果：', '支付胜出' if responses[0].status_code==200 else '取消胜出')
    if responses[0].status_code==200:
        expect(responses[0],200); expect(responses[1],409,'ORDER_STATE_CONFLICT')
        assert_payment(db,oid,1500,{p['product']:-1}); assert inventory(db,p)==0; assert_wallet(db,user['id'],15)
        marker_absent(db,user,cancel_req[-1])
    else:
        expect(responses[0],409,'ORDER_STATE_CONFLICT'); expect(responses[1],200)
        assert_unpaid(db,oid,'CANCELLED'); assert inventory(db,p)==1; assert_wallet(db,user['id'],0)
        marker_absent(db,user,pay_req[-1])


def setting(db,p):
    return db.execute('SELECT id,price_cents,price_version FROM store_products WHERE store_id=%s AND product_id=%s',(p['store'],p['product'])).fetchone()


def price_history(db,p):
    return db.execute('SELECT * FROM store_price_changes WHERE store_id=%s AND product_id=%s ORDER BY id',(p['store'],p['product'])).fetchall()


def price_body(p,price):
    return {'price_cents':price,'expected_price_version':p['version'],'reason':'QA并发调价'}


def price_path(p):
    return f'/admin/stores/{p["store"]}/products/{p["product"]}'


def scope_yesterday(p):
    day=datetime.now(ZoneInfo('Asia/Shanghai')).date()-timedelta(days=1)
    return day,{'store_id':p['store'],'date_from':day.isoformat(),'date_to':day.isoformat()}


def candidate(client,db,user,make_product):
    # 上期销量5、本期6、剩余2件，符合涨价5%及补货规则；均真实支付后仅调整历史时间。
    p=make_product(stock=13); day,s=scope_yesterday(p)
    sold(client,db,user,p,midnight(day-timedelta(days=1)),order_body(p,quantity=5))
    sold(client,db,user,p,midnight(day),order_body(p,quantity=6))
    assert inventory(db,p)==2
    return p,s


def assert_price_change(db,p,price,source):
    row=setting(db,p); history=price_history(db,p)
    assert row['price_cents']==price and row['price_version']==p['version']+1
    assert len(history)==1
    change=history[0]
    assert (change['old_price_cents'],change['new_price_cents'],change['old_version'],change['new_version'],change['source'])==(1500,price,p['version'],p['version']+1,source)
    logs=db.execute("SELECT action FROM audit_logs WHERE target_type='store_products' AND target_id=%s AND action='STORE_PRODUCT_EDIT'",(row['id'],)).fetchall()
    assert len(logs)==int(source=='MANUAL')
    return change


def test_C10_manual_versions(client,db,make_product,make_actor):
    p=make_product(); m=make_actor('STORE_ADMIN',p['store']); h=make_actor('HQ_ADMIN')
    specs=[(m,'PATCH',price_path(p),price_body(p,1600),key()),(h,'PATCH',price_path(p),price_body(p,1700),key())]
    responses=race(client,specs); outcomes(responses,[200,409])
    for spec,r in zip(specs,responses):
        if r.status_code==200:
            expect(r,200); assert_price_change(db,p,spec[3]['price_cents'],'MANUAL')
        else: expect(r,409,'PRICE_VERSION_CONFLICT'); marker_absent(db,spec[0],spec[-1])


def test_C10_manual_vs_approval(client,db,user,make_product,make_actor):
    p,s=candidate(client,db,user,make_product); m=make_actor('STORE_ADMIN',p['store']); h=make_actor('HQ_ADMIN')
    rec=write(client,h,'/hq/agent/recommendations',{**s,'product_id':p['product'],
        'expected_price_version':p['version'],'suggested_price_cents':1575})
    rid=rec['id']; specs=[(m,'PATCH',price_path(p),price_body(p,1600),key()),
        (h,'POST',f'/hq/agent/recommendations/{rid}/review',{'decision':'APPROVED','reason':'QA审批竞争'},key())]
    responses=race(client,specs); outcomes(responses,[200,409]); manual=responses[0].status_code==200
    # 失败审批会有意提交 STALE；它不是普通的回滚失败。
    expect(responses[0],200 if manual else 409,None if manual else 'PRICE_VERSION_CONFLICT')
    expect(responses[1],409 if manual else 200,'PRICE_VERSION_CONFLICT' if manual else None)
    change=assert_price_change(db,p,1600 if manual else 1575,'MANUAL' if manual else 'RECOMMENDATION')
    row=db.execute('SELECT status,reviewed_by,reviewed_at FROM price_recommendations WHERE id=%s',(rid,)).fetchone()
    assert row['status']==('STALE' if manual else 'APPROVED') and row['reviewed_by']==h['id'] and row['reviewed_at']
    assert change['recommendation_id']==(None if manual else rid)
    assert db.execute("SELECT count(*) AS n FROM audit_logs WHERE target_type='price_recommendations' AND target_id=%s AND action=%s",(rid,'PRICE_PROPOSAL_'+row['status'])).fetchone()['n']==1
    if not manual: marker_absent(db,m,specs[0][-1])


@pytest.mark.parametrize('sale',[False,True],ids=['two_replenishments','sale_vs_replenishment'])
def test_C11_replenishment_race(client,db,user,make_actor,make_product,sale):
    p,s=candidate(client,db,user,make_product); h=make_actor('HQ_ADMIN'); h2=make_actor('HQ_ADMIN')
    # 一日消耗6件，目标7日库存42，当前2，建议补货40件。
    body={**s,'product_id':p['product'],'expected_stock':2,'replenish_qty':40}
    restock=(h,'POST','/hq/agent/replenishments',body,key())
    oid=create_order(client,user,p)['id'] if sale else None
    other=pay_spec(user,oid) if sale else (h2,'POST','/hq/agent/replenishments',body,key())
    responses=race(client,[restock,other])
    if sale:
        expect(responses[1],200); assert_payment(db,oid,1500,{p['product']:-1})
        assert responses[0].status_code in (201,409)
    else: outcomes(responses,[201,409])
    for spec,r in zip([restock,other],responses):
        if spec[2].endswith('/replenishments'):
            if r.status_code==201: expect(r,201)
            else: expect(r,409,'STOCK_RULE_CHANGED'); marker_absent(db,spec[0],spec[-1])
    n=sum(r.status_code==201 for r in responses)
    ledgers=db.execute("SELECT id,delta_qty FROM inventory_ledger WHERE store_id=%s AND product_id=%s AND reason='RESTOCK'",(p['store'],p['product'])).fetchall()
    assert len(ledgers)==n and all(r['delta_qty']==40 for r in ledgers)
    assert inventory(db,p)==2+40*n-int(sale)
    delta=db.execute('SELECT COALESCE(SUM(delta_qty),0) AS n FROM inventory_ledger WHERE store_id=%s AND product_id=%s',(p['store'],p['product'])).fetchone()['n']
    assert inventory(db,p)==13+delta
    for row in ledgers:
        assert db.execute("SELECT count(*) AS n FROM audit_logs WHERE action='AGENT_REPLENISHMENT' AND target_type='inventory_ledger' AND target_id=%s",(row['id'],)).fetchone()['n']==1
