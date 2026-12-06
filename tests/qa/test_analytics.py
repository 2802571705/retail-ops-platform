"""QA.1D：经营指标、历史时间边界和销售明细的真实 PostgreSQL 对账。"""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from threading import Barrier
from zoneinfo import ZoneInfo

import pytest

from conftest import auth, expect, key, order_body
from test_business_api import (add_sku, bundle_body, issue, make_actor, part,
                               pay, set_points, template, write)
# 复用上一阶段的真实进程内后端，覆盖率能够记录报表源码。
from test_whitebox import backend, client

TZ = ZoneInfo('Asia/Shanghai')
DAY = timedelta(days=1)
MICRO = timedelta(microseconds=1)
HQ = '/hq/analytics/'
DETAIL = '/analytics/sales-detail'


def midnight(day):
    return datetime.combine(day, time.min, tzinfo=TZ)


def historical_day(db):
    # 为本次全品牌汇总选择无其他历史记录的连续三日；不删除旧测试数据。
    day = date(2001, 1, 1)
    while db.execute('''SELECT EXISTS(SELECT 1 FROM orders WHERE paid_at >= %s AND paid_at < %s)
        OR EXISTS(SELECT 1 FROM user_coupons WHERE issued_at >= %s AND issued_at < %s)
        OR EXISTS(SELECT 1 FROM user_coupons WHERE redeemed_at >= %s AND redeemed_at < %s) AS used''',
        (midnight(day-DAY), midnight(day+4*DAY))*3).fetchone()['used']:
        day += 7*DAY
    return day


def get(client, actor, path, day=None, store=None, end=None, status=200, code=None, **params):
    if day is not None:
        params.update(date_from=day.isoformat(), date_to=(end or day+2*DAY).isoformat())
    if store is not None:
        params['store_id'] = store
    return expect(client.get(path, params=params, headers=auth(actor['token'])), status, code)


def pages(client, actor, path, day=None, store=None, size=100, **params):
    # 只对静态数据作跨分页一致性断言，不假定多个 HTTP 请求共享快照。
    first = get(client, actor, path, day, store, page=1, page_size=size, **params)
    total = first.get('total', first.get('total_sku_rows'))
    result = list(first['items'])
    for n in range(2, (total+size-1)//size+1):
        page = get(client, actor, path, day, store, page=n, page_size=size, **params)
        assert page.get('total', page.get('total_sku_rows')) == total
        assert page['page'] == n and page['page_size'] == size
        result.extend(page['items'])
    assert len(result) == total
    return result


def shift_paid(db, oid, when):
    # 先真实支付，再仅调整合成历史事实的时间；不重新实现支付算法。
    with db.transaction():
        db.execute('UPDATE orders SET created_at=%s,paid_at=%s WHERE id=%s', (when-MICRO, when, oid))
        db.execute('UPDATE payments SET paid_at=%s WHERE order_id=%s', (when, oid))
        db.execute('UPDATE inventory_ledger SET created_at=%s WHERE order_id=%s', (when, oid))
        db.execute('UPDATE points_ledger SET created_at=%s WHERE order_id=%s', (when, oid))
        db.execute('UPDATE user_coupons SET redeemed_at=%s WHERE redeemed_order_id=%s', (when, oid))


def sold(client, db, actor, product, when, body=None, manager=None, complete=False):
    body = body or order_body(product)
    if manager:
        order = write(client, manager, f'/stores/{product["store"]}/counter-orders',
                      {**body, 'customer_user_id': actor['id']})
    else:
        order = write(client, actor, '/orders', body)
    oid = order['id']
    pay(client, manager or actor, oid)
    if complete:
        write(client, manager, f'/orders/{oid}/complete', status=200)
    shift_paid(db, oid, when)
    return oid


@pytest.fixture
def facts(client, db, make_product, make_actor, user):
    day = historical_day(db)
    start, stop = midnight(day), midnight(day+3*DAY)
    x = make_product(price=1500, stock=100)
    y = add_sku(db, x['store'], price=1000, stock=100)
    b = make_product(price=1000, stock=100)
    empty = make_product(stock=10)
    hq = make_actor('HQ_ADMIN')
    manager = make_actor('STORE_ADMIN', x['store'])
    idle = make_actor('STORE_ADMIN', x['store'])
    buyer2 = make_actor()
    # 单品和套餐故意重名，且单品重复出现在同一订单的两行。
    db.execute("UPDATE products SET name='QA同名' WHERE id IN (%s,%s)", (x['product'], y['product']))
    bundle = write(client, manager, f'/admin/stores/{x["store"]}/bundles',
                   {**bundle_body([part(x,2),part(y)],3500), 'name':'QA同名'})
    set_points(db, user['id'], 15)
    tid = template(db, x['store'], minimum=0, discount=200)
    cid = issue(db, user['id'], tid)
    body = order_body(x, quantity=2, coupon=cid, points=15)
    body['items'] += [order_body(x)['items'][0], order_body(y)['items'][0],
                      {'item_type':'BUNDLE','bundle_id':bundle['bundle_id'],'quantity':1,
                       'expected_price_version':bundle['price_version']}]
    a1 = sold(client, db, user, x, start, body)
    db.execute('UPDATE user_coupons SET issued_at=%s WHERE id=%s', (start-DAY,cid))
    db.execute('UPDATE coupon_templates SET starts_at=%s,ends_at=%s WHERE id=%s', (start-2*DAY,stop,tid))
    a2 = sold(client, db, user, x, stop-MICRO, manager=manager, complete=True)
    b1 = sold(client, db, buyer2, b, midnight(day+2*DAY))
    sold(client, db, user, x, start-MICRO)
    sold(client, db, user, x, stop)
    pending = write(client,user,'/orders',order_body(x))['id']
    cancelled = write(client,user,'/orders',order_body(x))['id']
    write(client,user,f'/orders/{cancelled}/cancel',status=200)
    db.execute('UPDATE orders SET created_at=%s WHERE id IN (%s,%s)',(start,pending,cancelled))
    return dict(day=day, start=start, stop=stop, x=x, y=y, b=b, empty=empty,
                hq=hq, manager=manager, idle=idle, buyer=user, buyer2=buyer2,
                bundle=bundle, a1=a1, a2=a2, b1=b1)


def raw_paid(db, f, store=None):
    # 查询原始订单事实，聚合由独立 Python 判定器完成，不复用生产查询。
    rows = db.execute('SELECT * FROM orders WHERE paid_at >= %s AND paid_at < %s',
                      (f['start'],f['stop'])).fetchall()
    return [r for r in rows if r['status'] in ('PAID','COMPLETED') and
            (store is None or r['store_id']==store)]


def totals(rows):
    return dict(paid_order_count=len(rows), paid_sales_cents=sum(r['payable_cents'] for r in rows),
                gross_cents=sum(r['gross_cents'] for r in rows),
                coupon_discount_cents=sum(r['coupon_discount_cents'] for r in rows),
                points_discount_cents=sum(r['points_discount_cents'] for r in rows))


def assert_sales(data, expected):
    assert data['gross_order_amount_cents'] == expected['gross_cents']
    assert all(data[k]==v for k,v in expected.items() if k!='gross_cents')
    n, net = expected['paid_order_count'],expected['paid_sales_cents']
    # 对非负整数金额使用整数式四舍五入，独立于生产 Decimal 实现。
    assert data['avg_order_value_cents'] == ((2*net+n)//(2*n) if n else None)


def test_Q01_sales_totals(client, db, facts):
    f=facts; a=f['x']['store']; b=f['b']['store']
    expected = {a:(2,10285,10500,200,15), b:(1,1000,1000,0,0),
                f['empty']['store']:(0,0,0,0,0), None:(3,11285,11500,200,15)}
    for store, values in expected.items():
        oracle=totals(raw_paid(db,f,store))
        assert tuple(oracle.values()) == values
        assert_sales(get(client,f['hq'],HQ+'sales',f['day'],store),oracle)
    assert {r['id'] for r in raw_paid(db,f)} == {f['a1'],f['a2'],f['b1']}


@pytest.mark.parametrize('span,status',[(0,200),(366,200),(367,422),(-1,422)])
def test_Q02_date_range(client, db, make_product, make_actor, user, span, status):
    p=make_product(); hq=make_actor('HQ_ADMIN'); day=historical_day(db)
    start=midnight(day)
    sold(client,db,user,p,start)
    sold(client,db,user,p,start+DAY-MICRO)
    sold(client,db,user,p,start+DAY)
    result=get(client,hq,HQ+'sales',day,p['store'],end=day+span*DAY,status=status,
               code='INVALID_DATE_RANGE' if status==422 else None)
    if status==200:
        assert result['paid_order_count']==(2 if span==0 else 3)
        assert result['paid_sales_cents']==1500*result['paid_order_count']
        assert datetime.fromisoformat(result['period']['end_exclusive'])==midnight(day+(span+1)*DAY)
        assert result['period']['timezone']=='Asia/Shanghai'


def test_Q03_daily_trend(client, db, facts):
    f=facts
    for store, expected in [(f['x']['store'],[(1,8785),(0,0),(1,1500)]),
                            (None,[(1,8785),(0,0),(2,2500)])]:
        report=get(client,f['hq'],HQ+'sales-trend',f['day'],store)
        assert [r['date'] for r in report['items']]==[(f['day']+i*DAY).isoformat() for i in range(3)]
        actual=[(r['paid_order_count'],r['paid_sales_cents']) for r in report['items']]
        assert actual==expected
        oracle=totals(raw_paid(db,f,store))
        assert tuple(map(sum,zip(*actual)))==(oracle['paid_order_count'],oracle['paid_sales_cents'])
        assert_sales(get(client,f['hq'],HQ+'sales',f['day'],store),oracle)


def test_Q04_products(client, facts):
    f=facts; store=f['x']['store']; hq=f['hq']
    rows=pages(client,hq,HQ+'products',f['day'],store,size=1)
    expected={('PRODUCT',f['x']['product'],None):(4,6000,2),
              ('PRODUCT',f['y']['product'],None):(1,1000,1),
              ('BUNDLE',None,f['bundle']['bundle_id']):(1,3500,1)}
    actual={(r['item_type'],r['product_id'],r['bundle_id']):
            (r['sold_qty'],r['gross_line_amount_cents'],r['order_count']) for r in rows}
    assert len(rows)==len(actual)==3 and actual==expected
    assert all(r['display_name']=='QA同名' for r in rows)
    assert rows[0]['product_id']==f['x']['product'] and rows[1]['item_type']=='BUNDLE'
    assert sum(r['gross_line_amount_cents'] for r in rows)==10500
    extra=get(client,hq,HQ+'products',f['day'],store,page=4,page_size=1)
    assert extra['items']==[] and extra['total']==3


def test_Q05_stores_members_employees(client, db, facts):
    f=facts; hq=f['hq']; a=f['x']['store']; b=f['b']['store']
    all_stores=pages(client,hq,HQ+'stores',f['day'])
    stores={r['store_id']:r for r in all_stores}
    assert len(stores)==len(all_stores)
    assert set(stores)=={r['id'] for r in db.execute('SELECT id FROM stores').fetchall()}
    assert sum(r['paid_sales_cents'] for r in stores.values())==11285
    for sid,n,net in [(a,2,10285),(b,1,1000),(f['empty']['store'],0,0)]:
        assert (stores[sid]['paid_order_count'],stores[sid]['paid_sales_cents'])==(n,net)
        assert get(client,hq,HQ+'stores',f['day'],sid)['items']==[stores[sid]]
    assert stores[a]['avg_order_value_cents']==5143 and stores[f['empty']['store']]['avg_order_value_cents'] is None
    members=pages(client,hq,HQ+'members',f['day'],size=1)
    assert [(r['user_id'],r['paid_order_count'],r['paid_spend_cents']) for r in members]==[
        (f['buyer']['id'],2,10285),(f['buyer2']['id'],1,1000)]
    assert datetime.fromisoformat(members[0]['last_paid_at'])==f['stop']-MICRO
    assert len(get(client,hq,HQ+'members',f['day'],a)['items'])==1
    employees=pages(client,hq,HQ+'employees',f['day'],a,size=1)
    assert [(r['id'],r['counter_paid_orders'],r['counter_paid_sales_cents']) for r in employees]==[
        (f['manager']['employee'],1,1500),(f['idle']['employee'],0,0)]


def test_Q06_promotions(client, db, make_product, make_actor, user):
    day=historical_day(db); start=midnight(day); stop=midnight(day+3*DAY)
    p=make_product(stock=20); other=make_product(stock=20); hq=make_actor('HQ_ADMIN')
    local=template(db,p['store'],minimum=0,discount=200)
    global_id=template(db,None,minimum=0,discount=300)
    unused=template(db,p['store'],minimum=0,discount=100)
    foreign=template(db,other['store'],minimum=0,discount=100)
    # 本期发券本期核销、本期发券期后核销、期前发券本期核销、本期发券未核销。
    for issued,redeemed in [(start,start),(start,stop),(start-DAY,start),(start,None)]:
        cid=issue(db,user['id'],local)
        if redeemed is not None:
            sold(client,db,user,p,redeemed,order_body(p,coupon=cid))
        db.execute('UPDATE user_coupons SET issued_at=%s WHERE id=%s',(issued,cid))
    for product in (p,other):
        cid=issue(db,user['id'],global_id)
        sold(client,db,user,product,start,order_body(product,coupon=cid))
        db.execute('UPDATE user_coupons SET issued_at=%s WHERE id=%s',(start,cid))
    for tid in (local,global_id,unused,foreign):
        db.execute('UPDATE coupon_templates SET starts_at=%s,ends_at=%s WHERE id=%s',(start-2*DAY,stop+DAY,tid))
    def pick(r):
        return tuple(r[k] for k in ('issued_in_period','issue_cohort_redeemed_by_period_end',
                     'cohort_redemption_rate_percent','paid_redemptions_in_period','paid_coupon_discount_cents'))
    brand={r['template_id']:pick(r) for r in pages(client,hq,HQ+'promotions',day)}
    store={r['template_id']:pick(r) for r in pages(client,hq,HQ+'promotions',day,p['store'])}
    assert brand[local]==store[local]==(3,1,'33.33',2,400)
    assert brand[global_id]==(2,2,'100.00',2,600)
    assert store[global_id]==(None,None,None,1,300)
    assert brand[unused]==store[unused]==(0,0,None,0,0)
    assert foreign in brand and foreign not in store
    beyond=get(client,hq,HQ+'promotions',day,p['store'],page=len(store)+1,page_size=100)
    assert beyond['items']==[] and beyond['total']==len(store)


@pytest.mark.parametrize('threshold',[0,10,11])
def test_Q07_inventory_threshold(client, db, make_product, make_actor, threshold):
    p=make_product(stock=9); y=add_sku(db,p['store'],stock=10); z=add_sku(db,p['store'],stock=11)
    make_product(stock=0); hq=make_actor('HQ_ADMIN')
    db.execute('UPDATE store_products SET is_active=false WHERE store_id=%s AND product_id=%s',(p['store'],y['product']))
    report=get(client,hq,HQ+'inventory',store=p['store'],threshold=threshold,page_size=1)
    rows=pages(client,hq,HQ+'inventory',store=p['store'],size=1,threshold=threshold)
    assert report['total_sku_rows']==3 and report['low_stock_sku_rows']==sum(n<threshold for n in (9,10,11))
    assert [(r['product_id'],r['available_qty'],r['low_stock'],r['is_active']) for r in rows]==[
        (p['product'],9,9<threshold,True),(y['product'],10,10<threshold,False),(z['product'],11,11<threshold,True)]
    assert '当前库存' in report['as_of'] and 'period' not in report
    all_report=get(client,hq,HQ+'inventory',threshold=threshold,page_size=1)
    quantities=[r['available_qty'] for r in db.execute('SELECT available_qty FROM inventory').fetchall()]
    assert all_report['total_sku_rows']==len(quantities) and all_report['low_stock_sku_rows']==sum(n<threshold for n in quantities)


def detail_oracle(db, f, mode):
    rows=raw_paid(db,f,f['x']['store'])
    by_id={r['id']:r for r in rows}
    lines=db.execute('SELECT * FROM order_items WHERE order_id=ANY(%s)',(list(by_id),)).fetchall()
    if mode=='lines':
        return sorted([(r['id'],r['order_id'],r['item_type'],r['item_name_snapshot'],r['quantity'],
                        r['unit_price_cents'],r['line_total_cents']) for r in lines])
    groups=defaultdict(lambda:[0,0,set()])
    for r in lines:
        k=(r['item_type'],r['product_id'],r['bundle_id'],r['item_name_snapshot'])
        g=groups[k]; g[0]+=r['quantity'];g[1]+=r['line_total_cents'];g[2].add(r['order_id'])
    return {k:(v[0],v[1],len(v[2])) for k,v in groups.items()}


def detail_projection(rows, mode):
    if mode=='lines':
        return sorted([tuple(r[k] for k in ('line_id','order_id','item_type','item_name','quantity','unit_price_cents','gross_cents')) for r in rows])
    return {(r['item_type'],r['product_id'],r['bundle_id'],r['item_name']):
            (r['quantity'],r['gross_cents'],r['order_count']) for r in rows}


@pytest.mark.parametrize('mode',['products','lines'])
def test_Q08_detail_static(client, db, facts, mode):
    f=facts; sid=f['x']['store']; expected=totals(raw_paid(db,f,sid))
    oracle=detail_oracle(db,f,mode)
    rows=pages(client,f['hq'],DETAIL,f['day'],sid,size=2,mode=mode)
    assert detail_projection(rows,mode)==oracle and len(rows)==len(oracle)
    report=get(client,f['hq'],DETAIL,f['day'],sid,mode=mode,page_size=100)
    assert all(report[k]==v for k,v in expected.items())
    assert sum(r['gross_cents'] for r in report['items'])==expected['gross_cents']
    own=get(client,f['manager'],DETAIL,f['day'],sid,mode=mode,page_size=100)
    assert own==report
    brand=get(client,f['hq'],DETAIL,f['day'],mode=mode,page_size=100)
    assert all(brand[k]==v for k,v in totals(raw_paid(db,f)).items())
    assert sum(r['gross_cents'] for r in brand['items'])==11500
    assert brand['total']==report['total']+1==len(brand['items'])


@pytest.mark.parametrize('mode',['products','lines'])
def test_Q08_detail_concurrent_commit(client, db, facts, mode):
    f=facts; sid=f['x']['store']; uid=f['buyer']['id']; when=midnight(f['day']+DAY)
    p=add_sku(db,sid,price=99,stock=2)
    def query():
        return get(client,f['hq'],DETAIL,f['day'],sid,mode=mode,page_size=100)
    before=query(); assert all(before[k]==v for k,v in totals(raw_paid(db,f,sid)).items())
    # 直接构造一笔完整的99分已支付事实，无优惠、抵扣和奖励积分。
    # 写入事务未提交时，报表应不可见；随后安排真实提交和读取竞争。
    with ThreadPoolExecutor(max_workers=1) as pool:
        with db.transaction():
            oid=db.execute('''INSERT INTO orders(user_id,store_id,order_source,status,gross_cents,payable_cents,created_at,paid_at)
                VALUES(%s,%s,'ONLINE','PAID',99,99,%s,%s) RETURNING id''',(uid,sid,when-MICRO,when)).fetchone()['id']
            line=db.execute('''INSERT INTO order_items(order_id,item_type,product_id,item_name_snapshot,price_version_snapshot,quantity,unit_price_cents,line_total_cents)
                VALUES(%s,'PRODUCT',%s,'QA附加商品',1,1,99,99) RETURNING id''',(oid,p['product'])).fetchone()['id']
            db.execute('INSERT INTO order_item_components(order_item_id,product_id,quantity) VALUES(%s,%s,1)',(line,p['product']))
            db.execute("INSERT INTO payments(order_id,amount_cents,status,request_key,paid_at) VALUES(%s,99,'SUCCEEDED',%s,%s)",(oid,key(),when))
            db.execute('UPDATE inventory SET available_qty=1,updated_at=%s WHERE store_id=%s AND product_id=%s',(when,sid,p['product']))
            db.execute("INSERT INTO inventory_ledger(store_id,product_id,delta_qty,reason,order_id,operator_id,created_at) VALUES(%s,%s,-1,'SALE',%s,%s,%s)",(sid,p['product'],oid,uid,when))
            assert query()==before
            barrier=Barrier(2)
            def reader():
                barrier.wait(timeout=10)
                return query()
            future=pool.submit(reader)
            barrier.wait(timeout=10)
        raced=future.result(timeout=30)
    after=query()
    assert after['paid_order_count']==before['paid_order_count']+1
    assert after['paid_sales_cents']==before['paid_sales_cents']+99
    assert after['gross_cents']==before['gross_cents']+99 and after['total']==before['total']+1
    assert all(after[k]==v for k,v in totals(raw_paid(db,f,sid)).items())
    assert detail_projection(after['items'],mode)==detail_oracle(db,f,mode)
    assert raced in (before,after), '并发响应混合了提交前后的统计事实'
    # 只证明实际观测到的响应合法，不声称必然在 SQL 执行中途完成提交。
