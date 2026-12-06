"""QA.1B：剩余 F 类业务接口测试，真实 HTTP 与 PostgreSQL 事实对账。"""
from datetime import datetime, timedelta, timezone

import pytest

from conftest import (PASSWORD, auth, balance, count_orders, email, expect,
                      inventory, key, order_body, order_facts)


# 复用 QA.1A 的消费者密码哈希构造独立身份，不改变原消费者角色。
@pytest.fixture
def make_actor(client, db, user):
    def create(role='CONSUMER', store=None):
        address = email()
        with db.transaction():
            uid = db.execute('''INSERT INTO users(email,password_hash,display_name,role)
                SELECT %s,password_hash,'QA身份',%s FROM users WHERE id=%s RETURNING id''',
                (address,role,user['id'])).fetchone()['id']
            employee = None
            if role == 'CONSUMER':
                db.execute('INSERT INTO member_accounts(user_id) VALUES(%s)', (uid,))
            elif role == 'STORE_ADMIN':
                employee = db.execute('''INSERT INTO employees(store_id,user_id,name)
                    VALUES(%s,%s,'QA员工') RETURNING id''',(store,uid)).fetchone()['id']
        session = expect(client.post('/auth/login',json={'email':address,'password':PASSWORD}),200)
        assert session['user']['role'] == role
        return {**session['user'],'token':session['access_token'],'employee':employee}
    return create


def write(client, actor, path, body=None, *, method='POST', idem=None, status=201, code=None):
    # 每次新操作使用新键；仅在验证重试时显式复用键。
    return expect(client.request(method,path,headers=auth(actor['token'],idem or key()),json=body),status,code)


def read(client, actor, path, status=200, code=None):
    return expect(client.get(path,headers=auth(actor['token'])),status,code)


def add_sku(db, store, price=1000, stock=10):
    with db.transaction():
        pid = db.execute("INSERT INTO products(sku,name,category) VALUES(%s,'QA附加商品','测试饮品') RETURNING id",(f'QA-{key()}',)).fetchone()['id']
        db.execute('''INSERT INTO store_products(store_id,product_id,price_cents,min_price_cents,max_price_cents,estimated_cost_cents)
            VALUES(%s,%s,%s,0,3000,0)''',(store,pid,price))
        db.execute('INSERT INTO inventory(store_id,product_id,available_qty) VALUES(%s,%s,%s)',(store,pid,stock))
    return {'store':store,'product':pid,'price':price,'stock':stock,'version':1}


def set_points(db, uid, value):
    # 夹具初始化也保留余额流水，不制造不一致的积分账本。
    with db.transaction():
        before = balance(db,uid)
        account = db.execute('UPDATE member_accounts SET points_balance=%s WHERE user_id=%s RETURNING id',(value,uid)).fetchone()['id']
        if value != before:
            db.execute('''INSERT INTO points_ledger(account_id,delta_points,reason,balance_before,balance_after)
                VALUES(%s,%s,'ADJUST',%s,%s)''',(account,value-before,before,value))


def template(db, store, *, minimum=1000, discount=200, active=True, timing='valid'):
    offsets = {'valid':(-2,2),'future':(1,2),'expired':(-2,-1)}
    start,end = offsets[timing]
    return db.execute('''INSERT INTO coupon_templates(name,scope,store_id,min_spend_cents,discount_cents,starts_at,ends_at,active)
        VALUES('QA券',%s,%s,%s,%s,now()+%s*interval '1 day',now()+%s*interval '1 day',%s) RETURNING id''',
        ('GLOBAL' if store is None else 'STORE',store,minimum,discount,start,end,active)).fetchone()['id']


def issue(db, uid, tid, status='AVAILABLE'):
    return db.execute('INSERT INTO user_coupons(user_id,template_id,status) VALUES(%s,%s,%s) RETURNING id',
                      (uid,tid,status)).fetchone()['id']


def coupon_fact(db, cid):
    return db.execute('SELECT status,redeemed_order_id,redeemed_at FROM user_coupons WHERE id=%s',(cid,)).fetchone()


def marker_absent(db, actor, idem):
    assert not db.execute('SELECT id FROM idempotency_requests WHERE actor_id=%s AND request_key=%s',(actor['id'],idem)).fetchall()


def create_order(client, actor, p, **kwargs):
    return write(client,actor,'/orders',order_body(p,**kwargs))


def pay(client, actor, oid):
    return write(client,actor,f'/orders/{oid}/pay',status=200)


def bundle_body(parts, price=3500):
    return {'name':'QA组合套餐','price_cents':price,'components':parts}


def part(p, qty=1):
    return {'product_id':p['product'],'quantity':qty}


def bundle_order(p, bundle, qty=1):
    body = order_body(p)
    body['items'] = [{'item_type':'BUNDLE','bundle_id':bundle['bundle_id'],'quantity':qty,
                      'expected_price_version':bundle['price_version']}]
    return body


def assert_unpaid(db, oid, status='PENDING_PAYMENT'):
    order,payments,stocks,points = order_facts(db,oid)
    assert order['status']==status and order['paid_at'] is None
    assert not payments and not stocks and not points


def test_F04_catalog_and_bundle(client, db, make_product, make_actor):
    x=make_product(stock=7); y=add_sku(db,x['store'],stock=2)
    z=add_sku(db,x['store'],stock=0); hidden=add_sku(db,x['store']); inactive=add_sku(db,x['store'])
    closed=make_product(); m=make_actor('STORE_ADMIN',x['store'])
    db.execute('UPDATE store_products SET is_active=false WHERE store_id=%s AND product_id=%s',(x['store'],hidden['product']))
    db.execute("UPDATE products SET status='INACTIVE' WHERE id=%s",(inactive['product'],))
    db.execute("UPDATE stores SET status='CLOSED' WHERE id=%s",(closed['store'],))
    path=f'/stores/{x["store"]}'
    stores=expect(client.get('/stores'),200)
    assert x['store'] in {r['id'] for r in stores} and closed['store'] not in {r['id'] for r in stores}
    expect(client.get(f'/stores/{closed["store"]}/catalog'),404)
    expect(client.get(f'/stores/{closed["store"]}/bundles'),404)
    rows={r['product_id']:r for r in expect(client.get(path+'/catalog'),200)}
    assert set(rows)=={x['product'],y['product'],z['product']}
    assert rows[z['product']]['available_qty']==0 and not rows[z['product']]['available']
    b=write(client,m,f'/admin{path}/bundles',bundle_body([part(x,2),part(y)]))
    row=next(r for r in expect(client.get(path+'/bundles'),200) if r['bundle_id']==b['bundle_id'])
    assert row['available_qty']==2 and row['available']
    db.execute('UPDATE store_products SET is_active=false WHERE store_id=%s AND product_id=%s',(x['store'],y['product']))
    row=next(r for r in expect(client.get(path+'/bundles'),200) if r['bundle_id']==b['bundle_id'])
    assert row['available_qty']==0 and not row['available']


@pytest.mark.parametrize('n,status',[(0,422),(1,201),(30,201),(31,422)])
def test_F06_item_count(client,db,user,make_product,n,status):
    p=make_product(); body=order_body(p); body['items']*=n; idem=key()
    result=write(client,user,'/orders',body,idem=idem,status=status,code='INVALID_INPUT' if status==422 else None)
    assert count_orders(db,user['id'])==int(status==201) and inventory(db,p)==p['stock']
    if status==201:
        assert len(result['items'])==n and result['gross_cents']==1500*n
        assert_unpaid(db,result['id'])
    else: marker_absent(db,user,idem)


@pytest.mark.parametrize('kind',['product_both','product_missing','bundle_both','bundle_missing','version_zero','unknown_type'])
def test_F06_item_contract(client,db,user,make_product,kind):
    p=make_product(); body=order_body(p); item=body['items'][0]
    if kind=='product_both': item['bundle_id']=1
    elif kind=='product_missing': item.pop('product_id')
    elif kind=='bundle_both': item.update(item_type='BUNDLE',bundle_id=1)
    elif kind=='bundle_missing': item.update(item_type='BUNDLE'); item.pop('product_id')
    elif kind=='version_zero': item['expected_price_version']=0
    else: item['item_type']='UNKNOWN'
    idem=key(); write(client,user,'/orders',body,status=422,idem=idem,
                      code='INVALID_INPUT' if kind in ('version_zero','unknown_type') else 'INVALID_ITEM')
    assert count_orders(db,user['id'])==0 and inventory(db,p)==p['stock']; marker_absent(db,user,idem)


def test_F07_price_version(client,db,user,make_product,make_actor):
    p=make_product(); m=make_actor('STORE_ADMIN',p['store']); path=f'/admin/stores/{p["store"]}/products/{p["product"]}'
    new=write(client,m,path,{'price_cents':1600,'expected_price_version':p['version'],'reason':'QA价格修改'},method='PATCH',status=200)
    idem=key(); write(client,user,'/orders',order_body(p),idem=idem,status=409,code='PRICE_CHANGED')
    marker_absent(db,user,idem); assert count_orders(db,user['id'])==0
    catalog=expect(client.get(f'/stores/{p["store"]}/catalog'),200)
    fresh=next(r for r in catalog if r['product_id']==p['product'])
    assert fresh['price_version']==p['version']+1==new['price_version']
    o=create_order(client,user,{**p,'version':fresh['price_version']})
    assert o['payable_cents']==1600 and o['items'][0]['unit_price_cents']==1600
    assert o['items'][0]['price_version_snapshot']==fresh['price_version']; assert inventory(db,p)==p['stock']


def test_F08_bundle_snapshot(client,db,user,make_product,make_actor):
    x=make_product(stock=10); y=add_sku(db,x['store'],stock=10); m=make_actor('STORE_ADMIN',x['store']); path=f'/admin/stores/{x["store"]}/bundles'
    b=write(client,m,path,bundle_body([part(x,2),part(y)])); o=write(client,user,'/orders',bundle_order(x,b,2))
    assert o['gross_cents']==7000 and inventory(db,x)==10 and inventory(db,y)==10
    write(client,m,f'{path}/{b["bundle_id"]}',{'expected_price_version':b['price_version'],'price_cents':2000,'components':[part(y,2)]},method='PATCH',status=200)
    paid=pay(client,user,o['id']); assert paid['gross_cents']==7000
    line=paid['items'][0]; assert line['unit_price_cents']==3500 and line['price_version_snapshot']==b['price_version']
    assert {r['product_id']:r['quantity'] for r in line['components']}=={x['product']:4,y['product']:2}
    fact,payments,stocks,points=order_facts(db,o['id']); assert fact['status']=='PAID'
    assert payments==[{'amount_cents':7000,'status':'SUCCEEDED'}]
    assert {r['product_id']:r['delta_qty'] for r in stocks}=={x['product']:-4,y['product']:-2} and len(stocks)==2
    assert inventory(db,x)==6 and inventory(db,y)==8 and balance(db,user['id'])==70


@pytest.mark.parametrize('price,minimum,discount,status,expected',[(999,1000,200,409,None),(1000,1000,200,201,200),(1001,1000,200,201,200),(100,0,200,201,100)])
def test_F09_coupon_threshold(client,db,user,make_product,price,minimum,discount,status,expected):
    p=make_product(price=price); c=issue(db,user['id'],template(db,p['store'],minimum=minimum,discount=discount)); idem=key()
    o=write(client,user,'/orders',order_body(p,coupon=c),idem=idem,status=status,code='COUPON_INVALID' if status==409 else None)
    assert coupon_fact(db,c)['status']=='AVAILABLE' and inventory(db,p)==p['stock'] and balance(db,user['id'])==0
    assert count_orders(db,user['id'])==int(status==201)
    if status==201: assert o['coupon_discount_cents']==expected and o['payable_cents']==price-expected; assert_unpaid(db,o['id'])
    else: marker_absent(db,user,idem)


@pytest.mark.parametrize('condition',['valid','global','disabled','future','expired','other_store','other_user','expired_status','redeemed'])
def test_F10_coupon_decision(client,db,user,make_product,make_actor,condition):
    p=make_product(); store=p['store']; owner=user['id']
    if condition=='other_store': store=make_product()['store']
    if condition=='global': store=None
    if condition=='other_user': owner=make_actor()['id']
    t=template(db,store,active=condition!='disabled',timing=condition if condition in ('future','expired') else 'valid')
    c=issue(db,owner,t,'EXPIRED' if condition=='expired_status' else 'AVAILABLE')
    if condition=='redeemed': pay(client,user,create_order(client,user,p,coupon=c)['id'])
    before=coupon_fact(db,c); stock=inventory(db,p); pts=balance(db,user['id']); n=count_orders(db,user['id']); idem=key()
    valid=condition in ('valid','global')
    o=write(client,user,'/orders',order_body(p,coupon=c),idem=idem,status=201 if valid else 409,code=None if valid else 'COUPON_INVALID')
    assert coupon_fact(db,c)==before and inventory(db,p)==stock and balance(db,user['id'])==pts
    assert count_orders(db,user['id'])==n+int(valid)
    if valid: assert o['coupon_discount_cents']==200
    else: marker_absent(db,user,idem)


@pytest.mark.parametrize('price,used,status',[(1500,-1,422),(1500,0,201),(1500,14,201),(1500,15,201),(1500,16,409),(10,11,409),(10,10,201)])
def test_F11_points_boundary(client,db,user,make_product,price,used,status):
    p=make_product(price=price); set_points(db,user['id'],15); idem=key()
    o=write(client,user,'/orders',order_body(p,points=used),idem=idem,status=status,code={422:'INVALID_INPUT',409:'POINTS_INSUFFICIENT'}.get(status))
    assert balance(db,user['id'])==15 and inventory(db,p)==p['stock'] and count_orders(db,user['id'])==int(status==201)
    if status==201: assert o['payable_cents']==price-used; assert_unpaid(db,o['id'])
    else: marker_absent(db,user,idem)


def test_F11_points_after_coupon(client,db,user,make_product):
    p=make_product(price=1000); set_points(db,user['id'],15)
    c=issue(db,user['id'],template(db,p['store'],minimum=0,discount=990))
    idem=key(); write(client,user,'/orders',order_body(p,coupon=c,points=11),idem=idem,status=409,code='POINTS_INSUFFICIENT')
    marker_absent(db,user,idem); assert count_orders(db,user['id'])==0
    o=create_order(client,user,p,coupon=c,points=10)
    assert o['payable_cents']==0 and o['points_used']==10 and o['coupon_discount_cents']==990
    assert_unpaid(db,o['id']); assert balance(db,user['id'])==15 and inventory(db,p)==p['stock'] and coupon_fact(db,c)['status']=='AVAILABLE'


def test_F13_cancel_transitions(client,db,user,make_product,make_actor):
    p=make_product(stock=5); m=make_actor('STORE_ADMIN',p['store']); oid=create_order(client,user,p)['id']; idem=key()
    path=f'/orders/{oid}/cancel'
    for _ in range(2): assert write(client,user,path,idem=idem,status=200)['status']=='CANCELLED'
    write(client,user,path,status=409,code='ORDER_STATE_CONFLICT')
    write(client,user,f'/orders/{oid}/pay',status=409,code='ORDER_STATE_CONFLICT')
    write(client,m,f'/orders/{oid}/complete',status=409,code='ORDER_STATE_CONFLICT')
    assert_unpaid(db,oid,'CANCELLED'); assert inventory(db,p)==5 and balance(db,user['id'])==0
    paid=create_order(client,user,p)['id']; pay(client,user,paid); before=order_facts(db,paid)
    write(client,user,f'/orders/{paid}/cancel',status=409,code='ORDER_STATE_CONFLICT')
    assert order_facts(db,paid)==before and inventory(db,p)==4


def test_F14_completion_transitions(client,db,user,make_product,make_actor):
    p=make_product(stock=5); m=make_actor('STORE_ADMIN',p['store']); oid=create_order(client,user,p)['id']; path=f'/orders/{oid}/complete'
    write(client,m,path,status=409,code='ORDER_STATE_CONFLICT'); assert_unpaid(db,oid)
    pay(client,user,oid); before=order_facts(db,oid); idem=key()
    for _ in range(2): assert write(client,m,path,idem=idem,status=200)['status']=='COMPLETED'
    write(client,m,path,status=409,code='ORDER_STATE_CONFLICT')
    after=order_facts(db,oid); assert after[0]['status']=='COMPLETED' and after[1:]==before[1:]
    assert inventory(db,p)==4 and balance(db,user['id'])==15
    assert db.execute("SELECT count(*) AS n FROM audit_logs WHERE action='ORDER_COMPLETE' AND target_id=%s",(oid,)).fetchone()['n']==1


@pytest.mark.parametrize('change,code',[('coupon_disabled','COUPON_INVALID'),('coupon_discount','COUPON_INVALID'),('points','POINTS_INSUFFICIENT'),('store_closed','STORE_UNAVAILABLE'),('product_off','PRODUCT_UNAVAILABLE')])
def test_F15_changed_basis_rollback(client,db,user,make_product,change,code):
    p=make_product(stock=5); set_points(db,user['id'],15); t=template(db,p['store']); c=issue(db,user['id'],t)
    oid=create_order(client,user,p,coupon=c,points=15)['id']
    if change=='coupon_disabled': db.execute('UPDATE coupon_templates SET active=false WHERE id=%s',(t,))
    elif change=='coupon_discount': db.execute('UPDATE coupon_templates SET discount_cents=201 WHERE id=%s',(t,))
    elif change=='points': set_points(db,user['id'],14)
    elif change=='store_closed': db.execute("UPDATE stores SET status='CLOSED' WHERE id=%s",(p['store'],))
    else: db.execute('UPDATE store_products SET is_active=false WHERE store_id=%s AND product_id=%s',(p['store'],p['product']))
    before=coupon_fact(db,c); pts=balance(db,user['id']); idem=key()
    write(client,user,f'/orders/{oid}/pay',idem=idem,status=409,code=code)
    assert_unpaid(db,oid); assert inventory(db,p)==5 and balance(db,user['id'])==pts and coupon_fact(db,c)==before; marker_absent(db,user,idem)


def test_F15_bundle_component_unavailable(client,db,user,make_product,make_actor):
    x=make_product(stock=5); y=add_sku(db,x['store'],stock=5); m=make_actor('STORE_ADMIN',x['store'])
    b=write(client,m,f'/admin/stores/{x["store"]}/bundles',bundle_body([part(x),part(y)]))
    oid=write(client,user,'/orders',bundle_order(x,b))['id']
    # Y 的 ID 大于 X，支付按 ID 排序时可能先扣 X；拒绝后两个库存都必须复原。
    db.execute('UPDATE store_products SET is_active=false WHERE store_id=%s AND product_id=%s',(y['store'],y['product']))
    idem=key(); write(client,user,f'/orders/{oid}/pay',idem=idem,status=409,code='PRODUCT_UNAVAILABLE')
    assert_unpaid(db,oid); assert inventory(db,x)==inventory(db,y)==5 and balance(db,user['id'])==0
    marker_absent(db,user,idem)


def test_F16_counter_order(client,db,user,make_product,make_actor):
    p=make_product(stock=5); m=make_actor('STORE_ADMIN',p['store']); path=f'/stores/{p["store"]}/counter-orders'; body={**order_body(p),'customer_user_id':user['id']}
    write(client,m,path,{**body,'store_id':make_product()['store']},status=422,code='INVALID_INPUT')
    o=write(client,m,path,body); oid=o['id']; fact=order_facts(db,oid)[0]
    assert (fact['order_source'],fact['employee_id'],fact['user_id'])==('COUNTER',m['employee'],user['id'])
    pay(client,m,oid); write(client,m,f'/orders/{oid}/complete',status=200)
    fact,payments,stocks,points=order_facts(db,oid)
    assert fact['status']=='COMPLETED' and payments==[{'amount_cents':1500,'status':'SUCCEEDED'}]
    assert inventory(db,p)==4 and balance(db,user['id'])==15 and len(stocks)==1 and len(points)==1
    online=create_order(client,user,p)['id']; write(client,m,f'/orders/{online}/pay',status=403,code='FORBIDDEN'); assert_unpaid(db,online)


def test_F17_attach_product(client,db,make_product,make_actor):
    p=make_product(); other=make_product(); m=make_actor('STORE_ADMIN',p['store']); path=f'/admin/stores/{p["store"]}/products'
    body={'product_id':other['product'],'price_cents':1500,'min_price_cents':1000,'max_price_cents':2000}
    idem=key(); a=write(client,m,path,body,idem=idem); assert write(client,m,path,body,idem=idem)['id']==a['id']
    write(client,m,path,body,status=409,code='PRODUCT_EXISTS')
    write(client,m,path,{**body,'price_cents':999},status=422,code='INVALID_PRICE')
    write(client,m,path,{**body,'price_cents':2001},status=422,code='INVALID_PRICE')
    write(client,m,path,{**body,'price_cents':1600},idem=idem,status=409,code='IDEMPOTENCY_CONFLICT')
    row=db.execute('SELECT price_cents,price_version FROM store_products WHERE store_id=%s AND product_id=%s',(p['store'],other['product'])).fetchone()
    assert row=={'price_cents':1500,'price_version':1} and inventory(db,{'store':p['store'],'product':other['product']})==0
    assert db.execute("SELECT count(*) AS n FROM audit_logs WHERE action='STORE_PRODUCT_ATTACH' AND target_id=%s",(a['id'],)).fetchone()['n']==1


@pytest.mark.parametrize('price,cost,status',[(999,0,422),(1000,0,200),(1001,0,200),(1999,0,200),(2000,0,200),(2001,0,422),(1100,1200,422)])
def test_F18_price_limits(client,db,make_product,make_actor,price,cost,status):
    p=make_product(); m=make_actor('STORE_ADMIN',p['store']); path=f'/admin/stores/{p["store"]}/products/{p["product"]}'
    db.execute('UPDATE store_products SET min_price_cents=1000,max_price_cents=2000,estimated_cost_cents=%s WHERE store_id=%s AND product_id=%s',(cost,p['store'],p['product']))
    body={'price_cents':price,'expected_price_version':p['version'],'reason':'QA价格边界'}; idem=key()
    write(client,m,path,body,method='PATCH',idem=idem,status=status,code='INVALID_PRICE' if status==422 else None)
    if status==200:
        write(client,m,path,body,method='PATCH',idem=idem,status=200)
        write(client,m,path,body,method='PATCH',status=409,code='PRICE_VERSION_CONFLICT')
        write(client,m,path,{**body,'reason':'不同参数'},method='PATCH',idem=idem,status=409,code='IDEMPOTENCY_CONFLICT')
    else: marker_absent(db,m,idem)
    row=db.execute('SELECT price_cents,price_version FROM store_products WHERE store_id=%s AND product_id=%s',(p['store'],p['product'])).fetchone()
    assert row=={'price_cents':price if status==200 else 1500,'price_version':p['version']+int(status==200)}
    history=db.execute('SELECT source,old_price_cents,new_price_cents,old_version,new_version FROM store_price_changes WHERE store_id=%s AND product_id=%s',(p['store'],p['product'])).fetchall()
    assert history==([{'source':'MANUAL','old_price_cents':1500,'new_price_cents':price,'old_version':p['version'],'new_version':p['version']+1}] if status==200 else [])


@pytest.mark.parametrize('n,status',[(0,422),(1,201),(30,201),(31,422)])
def test_F19_bundle_count(client,db,make_product,make_actor,n,status):
    p=make_product(); m=make_actor('STORE_ADMIN',p['store']); path=f'/admin/stores/{p["store"]}/bundles'
    parts=[part(p)]+[part(add_sku(db,p['store'])) for _ in range(max(0,n-1))] if n else []
    idem=key(); b=write(client,m,path,bundle_body(parts),idem=idem,status=status,code='INVALID_INPUT' if status==422 else None)
    rows=db.execute('SELECT id FROM bundles WHERE store_id=%s',(p['store'],)).fetchall()
    assert len(rows)==int(status==201)
    if status==201: assert b['components']==parts
    else: marker_absent(db,m,idem)


@pytest.mark.parametrize('qty,status',[(0,422),(1,201),(100,201),(101,422)])
def test_F19_bundle_quantity(client,db,make_product,make_actor,qty,status):
    p=make_product(); m=make_actor('STORE_ADMIN',p['store']); path=f'/admin/stores/{p["store"]}/bundles'; idem=key()
    b=write(client,m,path,bundle_body([part(p,qty)]),idem=idem,status=status,code='INVALID_INPUT' if status==422 else None)
    if status==201: assert b['components']==[part(p,qty)]
    else: marker_absent(db,m,idem); assert not db.execute('SELECT id FROM bundles WHERE store_id=%s',(p['store'],)).fetchall()


def test_F19_bundle_edit(client,db,make_product,make_actor):
    p=make_product(); y=add_sku(db,p['store']); foreign=make_product(); m=make_actor('STORE_ADMIN',p['store']); path=f'/admin/stores/{p["store"]}/bundles'
    for parts in ([part(p),part(p)],[part(foreign)]): write(client,m,path,bundle_body(parts),status=422,code='INVALID_BUNDLE')
    create_key=key(); b=write(client,m,path,bundle_body([part(p)]),idem=create_key)
    assert write(client,m,path,bundle_body([part(p)]),idem=create_key)==b
    write(client,m,path,bundle_body([part(p)],price=3000),idem=create_key,status=409,code='IDEMPOTENCY_CONFLICT')
    edit=f'{path}/{b["bundle_id"]}'; v=b['price_version']
    write(client,m,edit,{'expected_price_version':v,'components':[part(foreign)]},method='PATCH',status=422,code='INVALID_BUNDLE')
    assert read(client,m,path)==[b]
    body={'expected_price_version':v,'price_cents':2000,'components':[part(y,2)]}; idem=key()
    updated=write(client,m,edit,body,method='PATCH',idem=idem,status=200)
    assert updated['price_version']==v+1 and updated['components']==[part(y,2)] and updated['price_cents']==2000
    assert write(client,m,edit,body,method='PATCH',idem=idem,status=200)==updated
    write(client,m,edit,body,method='PATCH',status=409,code='PRICE_VERSION_CONFLICT')
    write(client,m,edit,{**body,'price_cents':2100},method='PATCH',idem=idem,status=409,code='IDEMPOTENCY_CONFLICT')
    assert db.execute('SELECT product_id,quantity FROM bundle_items WHERE bundle_id=%s',(b['bundle_id'],)).fetchall()==[part(y,2)]


@pytest.mark.parametrize('delta,status',[(-6,409),(-5,201),(0,422),(1,201)])
def test_F20_stock_adjustment(client,db,make_product,make_actor,delta,status):
    p=make_product(stock=5); m=make_actor('STORE_ADMIN',p['store']); path=f'/admin/stores/{p["store"]}/stock-adjustments'
    body={'product_id':p['product'],'delta_qty':delta,'reason':'QA库存调整'}; idem=key()
    r=write(client,m,path,body,idem=idem,status=status,code={409:'OUT_OF_STOCK',422:'INVALID_INPUT'}.get(status))
    if status==201:
        assert write(client,m,path,body,idem=idem)==r
        write(client,m,path,{**body,'reason':'其他参数'},idem=idem,status=409,code='IDEMPOTENCY_CONFLICT')
    else: marker_absent(db,m,idem)
    assert inventory(db,p)==5+(delta if status==201 else 0)
    rows=db.execute('SELECT delta_qty,reason FROM inventory_ledger WHERE store_id=%s AND product_id=%s',(p['store'],p['product'])).fetchall()
    assert rows==([{'delta_qty':delta,'reason':'RESTOCK' if delta>0 else 'ADJUSTMENT'}] if status==201 else [])


@pytest.mark.parametrize('delta,status',[(-16,409),(-15,201),(0,422),(1,201)])
def test_F21_member_adjustment(client,db,user,make_product,make_actor,delta,status):
    p=make_product(); m=make_actor('STORE_ADMIN',p['store']); other=make_actor(); other_store=make_product()
    pay(client,user,create_order(client,user,p)['id']); create_order(client,other,p); pay(client,other,create_order(client,other,other_store)['id'])
    path=f'/admin/stores/{p["store"]}'; assert read(client,m,path+'/members')['total']==1
    member=read(client,m,path+f'/members/{user["id"]}'); assert member['brand_points_balance']==15 and member['paid_spend_cents']==1500
    read(client,m,path+f'/members/{other["id"]}',403,'FORBIDDEN')
    write(client,m,path+'/points-adjustments',{'user_id':other['id'],'delta_points':1,'reason':'QA越范围'},status=403,code='FORBIDDEN')
    body={'user_id':user['id'],'delta_points':delta,'reason':'QA积分调整'}; idem=key()
    r=write(client,m,path+'/points-adjustments',body,idem=idem,status=status,code={409:'POINTS_INSUFFICIENT',422:'INVALID_INPUT'}.get(status))
    if status==201:
        assert write(client,m,path+'/points-adjustments',body,idem=idem)==r
        write(client,m,path+'/points-adjustments',{**body,'reason':'其他参数'},idem=idem,status=409,code='IDEMPOTENCY_CONFLICT')
    else: marker_absent(db,m,idem)
    assert balance(db,user['id'])==15+(delta if status==201 else 0) and balance(db,other['id'])==15
    rows=db.execute("SELECT delta_points,balance_before,balance_after FROM points_ledger WHERE account_id=(SELECT id FROM member_accounts WHERE user_id=%s) AND reason='ADJUST'",(user['id'],)).fetchall()
    assert rows==([{'delta_points':delta,'balance_before':15,'balance_after':15+delta}] if status==201 else [])


def coupon_payload(store):
    now=datetime.now(timezone.utc)
    return {'name':'QA管理券','scope':'STORE' if store else 'GLOBAL','store_id':store,'min_spend_cents':1000,'discount_cents':200,
            'starts_at':(now+timedelta(days=1)).isoformat(),'ends_at':(now+timedelta(days=2)).isoformat(),'active':True}


def test_F22_coupon_management(client,db,make_product,make_actor):
    p=make_product(); m=make_actor('STORE_ADMIN',p['store']); hq=make_actor('HQ_ADMIN'); path='/admin/coupon-templates'; body=coupon_payload(p['store'])
    write(client,m,path,{**body,'store_id':None},status=422,code='INVALID_INPUT')
    write(client,m,path,{**body,'ends_at':body['starts_at']},status=422,code='INVALID_INPUT')
    write(client,m,path,{**body,'discount_cents':0},status=422,code='INVALID_INPUT')
    write(client,m,path,coupon_payload(None),status=403,code='FORBIDDEN')
    idem=key(); store=write(client,m,path,body,idem=idem); assert write(client,m,path,body,idem=idem)['id']==store['id']
    write(client,m,path,{**body,'discount_cents':250},idem=idem,status=409,code='IDEMPOTENCY_CONFLICT')
    glob=write(client,hq,path,coupon_payload(None)); write(client,m,f'{path}/{glob["id"]}',{'discount_cents':100},method='PATCH',status=403,code='FORBIDDEN')
    edit=f'{path}/{store["id"]}'; write(client,m,edit,{'ends_at':body['starts_at']},method='PATCH',status=422,code='INVALID_INPUT')
    write(client,m,edit,{'discount_cents':0},method='PATCH',status=422,code='INVALID_INPUT')
    edit_key=key(); r=write(client,m,edit,{'discount_cents':250},method='PATCH',idem=edit_key,status=200); assert r['discount_cents']==250
    assert write(client,m,edit,{'discount_cents':250},method='PATCH',idem=edit_key,status=200)==r
    write(client,m,edit,{'discount_cents':251},method='PATCH',idem=edit_key,status=409,code='IDEMPOTENCY_CONFLICT')
    assert db.execute('SELECT scope,store_id,discount_cents FROM coupon_templates WHERE id=%s',(store['id'],)).fetchone()=={'scope':'STORE','store_id':p['store'],'discount_cents':250}
    assert db.execute('SELECT scope,store_id,discount_cents FROM coupon_templates WHERE id=%s',(glob['id'],)).fetchone()=={'scope':'GLOBAL','store_id':None,'discount_cents':200}


@pytest.mark.parametrize('scenario,status,code',[('valid',201,None),('future',201,None),('disabled',409,'COUPON_INVALID'),('expired',409,'COUPON_INVALID'),('nonmember',403,'FORBIDDEN')])
def test_F23_coupon_issue(client,db,user,make_product,make_actor,scenario,status,code):
    p=make_product(); m=make_actor('STORE_ADMIN',p['store']); pay(client,user,create_order(client,user,p)['id'])
    target=make_actor() if scenario=='nonmember' else user
    t=template(db,p['store'],active=scenario!='disabled',timing=scenario if scenario in ('future','expired') else 'valid')
    body={'template_id':t,'user_id':target['id']}; idem=key(); path='/admin/coupons/issue'
    r=write(client,m,path,body,idem=idem,status=status,code=code)
    if status==201:
        assert write(client,m,path,body,idem=idem)==r
        other=make_actor(); pay(client,other,create_order(client,other,p)['id'])
        write(client,m,path,{**body,'user_id':other['id']},idem=idem,status=409,code='IDEMPOTENCY_CONFLICT')
        if scenario=='future': write(client,user,'/orders',order_body(p,coupon=r['user_coupon_id']),status=409,code='COUPON_INVALID')
    else: marker_absent(db,m,idem)
    rows=db.execute('SELECT user_id,status,redeemed_order_id FROM user_coupons WHERE template_id=%s',(t,)).fetchall()
    assert rows==([{'user_id':target['id'],'status':'AVAILABLE','redeemed_order_id':None}] if status==201 else [])


def test_F24_organization(client,db,make_actor):
    hq=make_actor('HQ_ADMIN'); body={'name':f'QA门店-{key()}','city':f'QA城市-{key()}','address':'QA地址','status':'OPEN'}; idem=key()
    s=write(client,hq,'/hq/stores',body,idem=idem); assert write(client,hq,'/hq/stores',body,idem=idem)['id']==s['id']
    write(client,hq,'/hq/stores',{**body,'address':'其他地址'},idem=idem,status=409,code='IDEMPOTENCY_CONFLICT')
    sid=s['id']; assert read(client,hq,f'/hq/stores?city={body["city"]}')['total']==1
    path='/hq/employees'; ebody={'store_id':sid,'name':'QA新员工','email':email(),'password':PASSWORD}
    write(client,hq,path,{k:v for k,v in ebody.items() if k!='password'},status=422,code='INVALID_INPUT')
    write(client,hq,path,{k:v for k,v in ebody.items() if k!='email'},status=422,code='INVALID_INPUT')
    ekey=key(); emp=write(client,hq,path,ebody,idem=ekey); assert write(client,hq,path,ebody,idem=ekey)['id']==emp['id']
    write(client,hq,path,ebody,status=409,code='EMAIL_EXISTS')
    write(client,hq,path,{**ebody,'name':'其他员工'},idem=ekey,status=409,code='IDEMPOTENCY_CONFLICT')
    no_account=write(client,hq,path,{'store_id':sid,'name':'QA无账号员工'}); assert no_account['user_id'] is None
    session=expect(client.post('/auth/login',json={'email':ebody['email'],'password':PASSWORD}),200)
    m={**session['user'],'token':session['access_token']}; assert m['role']=='STORE_ADMIN' and m['id']==emp['user_id']
    assert read(client,m,f'/admin/stores/{sid}/products')==[]
    edit_key=key(); epath=f'{path}/{emp["id"]}'
    changed=write(client,hq,epath,{'status':'INACTIVE'},method='PATCH',idem=edit_key,status=200)
    assert write(client,hq,epath,{'status':'INACTIVE'},method='PATCH',idem=edit_key,status=200)==changed
    write(client,hq,epath,{'status':'ACTIVE'},method='PATCH',idem=edit_key,status=409,code='IDEMPOTENCY_CONFLICT')
    read(client,m,f'/admin/stores/{sid}/products',403,'FORBIDDEN')
    assert db.execute('SELECT user_id,store_id,status FROM employees WHERE id=%s',(emp['id'],)).fetchone()=={'user_id':m['id'],'store_id':sid,'status':'INACTIVE'}
    edit_key=key(); spath=f'/hq/stores/{sid}'
    changed=write(client,hq,spath,{'status':'CLOSED'},method='PATCH',idem=edit_key,status=200)
    assert write(client,hq,spath,{'status':'CLOSED'},method='PATCH',idem=edit_key,status=200)==changed
    write(client,hq,spath,{'status':'OPEN'},method='PATCH',idem=edit_key,status=409,code='IDEMPOTENCY_CONFLICT')
    expect(client.get(f'/stores/{sid}/catalog'),404)
    assert sid not in {r['id'] for r in expect(client.get('/stores'),200)}


def test_F25_order_pagination(client,db,user,make_product):
    p=make_product(); ids=[create_order(client,user,p)['id'] for _ in range(3)]
    for page,size in [(0,1),(1,0),(1,51)]: read(client,user,f'/orders?page={page}&page_size={size}',422,'INVALID_INPUT')
    for page,expected in [(1,[ids[2]]),(2,[ids[1]]),(3,[ids[0]]),(4,[])]:
        data=read(client,user,f'/orders?page={page}&page_size=1'); assert data['total']==3 and [r['id'] for r in data['items']]==expected
    assert [r['id'] for r in read(client,user,'/orders?page=1&page_size=50')['items']]==ids[::-1]
    assert read(client,user,f'/orders/{ids[0]}')['id']==ids[0]
    read(client,user,'/orders/9223372036854775807',404,'ORDER_NOT_FOUND'); read(client,user,'/orders/not-an-id',422,'INVALID_INPUT')
    assert count_orders(db,user['id'])==3


def test_F26_personal_benefits(client,db,user,make_product,make_actor):
    p=make_product(); other=make_actor(); set_points(db,user['id'],15); set_points(db,other['id'],7)
    t=template(db,p['store']); available=issue(db,user['id'],t); expired=issue(db,user['id'],template(db,p['store'],timing='expired'),'EXPIRED'); foreign=issue(db,other['id'],t)
    assert read(client,user,'/me/points')['points_balance']==15 and read(client,other,'/me/points')['points_balance']==7
    assert {r['user_coupon_id']:r['status'] for r in read(client,user,'/me/coupons')}=={available:'AVAILABLE',expired:'EXPIRED'}
    oid=create_order(client,user,p,coupon=available,points=15)['id']; pay(client,user,oid)
    assert read(client,user,'/me/points')['points_balance']==12==balance(db,user['id'])
    assert {r['user_coupon_id']:r['status'] for r in read(client,user,'/me/coupons')}=={available:'REDEEMED',expired:'EXPIRED'}
    assert {r['user_coupon_id']:r['status'] for r in read(client,other,'/me/coupons')}=={foreign:'AVAILABLE'}
    assert read(client,other,'/me/points')['points_balance']==7 and coupon_fact(db,available)['redeemed_order_id']==oid
