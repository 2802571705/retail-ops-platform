"""QA.1C：真实后端进程内执行、属性测试与确定性分支测试。"""
import asyncio
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from dotenv import dotenv_values
from fastapi import HTTPException
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, example, given, settings, strategies as st
from sqlalchemy import select
from sqlalchemy.orm import Session

from conftest import ROOT, balance, count_orders, inventory, key, order_body, order_facts
from test_business_api import (add_sku, assert_unpaid, bundle_body, bundle_order,
                               coupon_fact, issue, make_actor, marker_absent,
                               part, pay, set_points, template, write)
from test_database import url_for


@pytest.fixture(scope='session')
def backend():
    # 在导入业务模块之前明确使用 QA 的数据库与签名密钥，禁止使用日常环境凭证。
    cfg = dotenv_values(ROOT / '.env.qa')
    assert cfg.get('POSTGRES_DB') == 'retailops_qa' and cfg.get('POSTGRES_PORT') == '5434'
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv('DATABASE_URL',url_for(cfg,'retailops_qa'))
        patch.setenv('JWT_SECRET',cfg['JWT_SECRET'])
        for name in ('LLM_API_KEY','LLM_MODEL','LLM_API_URL','LLM_BASE_URL','CSU_API_KEY','CSU_MODEL','DEEPSEEK_API_KEY','DEEPSEEK_MODEL'):
            patch.setenv(name,'')
        # 只有可选变异脚本使用临时源码副本；默认执行项目原始后端。
        patch.syspath_prepend(str(Path(os.environ.get('RETAILOPS_QA_BACKEND',ROOT / 'backend')).resolve()))
        from app.core.database import engine
        from app.main import app
        with engine.connect() as conn:
            from sqlalchemy import text
            assert conn.scalar(text('SELECT current_database()')) == 'retailops_qa'
        try:
            yield app, engine
        finally:
            engine.dispose()


@pytest.fixture(scope='module')
def client(backend):
    # 仅本文件替换 HTTP 客户端：真实 FastAPI 路由、依赖、ORM 和 PostgreSQL 全部执行。
    # 不经过 Nginx 或 Docker 后端进程，因此本次覆盖率只归属于本机执行路径。
    with TestClient(backend[0],base_url='http://testserver') as session:
        yield session


# 夹具复用的是连接、工厂和密码哈希来源；每个生成样本都创建新的业务实体。
# 数据库和 HTTP 操作不适合 Hypothesis 默认的单例 200ms 截止时间。
PROPERTY = settings(max_examples=40,deadline=None,
                    suppress_health_check=[HealthCheck.function_scoped_fixture],print_blob=True)


@PROPERTY
@given(price=st.integers(0,3000),qty=st.integers(1,100),discount=st.integers(0,9000),data=st.data())
def test_D03_money_property(client,db,make_actor,make_product,price,qty,discount,data):
    actor=make_actor(); p=make_product(price=price,stock=qty)
    gross=price*qty
    coupon_value=min(discount,gross)
    used=data.draw(st.integers(0,gross-coupon_value),label='抵扣积分')
    initial=used+data.draw(st.integers(0,500),label='剩余积分')
    set_points(db,actor['id'],initial)
    cid=issue(db,actor['id'],template(db,p['store'],minimum=0,discount=discount)) if discount else None
    before=coupon_fact(db,cid) if cid else None
    amount=gross-coupon_value-used; earned=amount//100
    order=write(client,actor,'/orders',order_body(p,quantity=qty,coupon=cid,points=used))
    assert order['gross_cents']==gross and order['coupon_discount_cents']==coupon_value
    assert order['points_used']==order['points_discount_cents']==used and order['payable_cents']==amount
    line=order['items'][0]
    assert (line['quantity'],line['unit_price_cents'],line['line_total_cents'])==(qty,price,gross)
    assert line['price_version_snapshot']==p['version']
    assert inventory(db,p)==qty and balance(db,actor['id'])==initial
    assert_unpaid(db,order['id'])
    if cid: assert coupon_fact(db,cid)==before
    paid=pay(client,actor,order['id'])
    fact,payments,stocks,points=order_facts(db,order['id'])
    assert paid['status']==fact['status']=='PAID' and fact['paid_at'] is not None
    assert (fact['gross_cents'],fact['coupon_discount_cents'],fact['points_discount_cents'],fact['payable_cents'])==(gross,coupon_value,used,amount)
    assert payments==[{'amount_cents':amount,'status':'SUCCEEDED'}]
    assert stocks==[{'product_id':p['product'],'delta_qty':-qty,'reason':'SALE'}]
    expected=[]
    if used: expected.append({'delta_points':-used,'reason':'REDEEM','balance_before':initial,'balance_after':initial-used})
    if earned: expected.append({'delta_points':earned,'reason':'EARN','balance_before':initial-used,'balance_after':initial-used+earned})
    assert points==expected and balance(db,actor['id'])==initial-used+earned
    assert inventory(db,p)==0
    if cid:
        coupon=coupon_fact(db,cid)
        assert coupon['status']=='REDEEMED' and coupon['redeemed_order_id']==order['id'] and coupon['redeemed_at'] is not None


@pytest.mark.parametrize('kind',['balance','net_amount'])
@settings(max_examples=20,deadline=None,suppress_health_check=[HealthCheck.function_scoped_fixture],print_blob=True)
@given(price=st.integers(1,3000),qty=st.integers(1,10),extra=st.integers(1,100))
def test_D03_invalid_points_property(client,db,make_actor,make_product,kind,price,qty,extra):
    actor=make_actor(); p=make_product(price=price,stock=qty)
    gross=price*qty
    if kind=='balance':
        used=gross; initial=gross-1
    else:
        used=gross+extra; initial=used
    set_points(db,actor['id'],initial)
    idem=key()
    write(client,actor,'/orders',order_body(p,quantity=qty,points=used),idem=idem,status=409,code='POINTS_INSUFFICIENT')
    assert count_orders(db,actor['id'])==0 and inventory(db,p)==qty and balance(db,actor['id'])==initial
    marker_absent(db,actor,idem)


@pytest.mark.parametrize('short',[False,True],ids=['exact','short'])
@settings(max_examples=25,deadline=None,suppress_health_check=[HealthCheck.function_scoped_fixture],print_blob=True)
@given(qx=st.integers(1,4),qy=st.integers(1,4),repeat=st.integers(1,4),qb=st.integers(1,4),
       cx=st.integers(1,3),cy=st.integers(1,3),extra=st.integers(0,5))
@example(qx=1,qy=1,repeat=1,qb=1,cx=2,cy=1,extra=0)
def test_D04_inventory_property(client,db,make_actor,make_product,short,qx,qy,repeat,qb,cx,cy,extra):
    # 独立计算购物车需要的 SKU 数量，故意让单品与套餐共享 SKU。
    need_x=qx+repeat+qb*cx; need_y=qy+qb*cy
    stock_x=need_x+extra; stock_y=need_y-int(short)
    x=make_product(stock=stock_x); y=add_sku(db,x['store'],stock=stock_y)
    actor=make_actor(); manager=make_actor('STORE_ADMIN',x['store'])
    bundle=write(client,manager,f'/admin/stores/{x["store"]}/bundles',bundle_body([part(x,cx),part(y,cy)],price=2000))
    body=order_body(x,quantity=qx)
    body['items'] += [order_body(x,quantity=repeat)['items'][0],order_body(y,quantity=qy)['items'][0],bundle_order(x,bundle,qb)['items'][0]]
    expected=Counter({x['product']:need_x,y['product']:need_y})
    order=write(client,actor,'/orders',body)
    actual=Counter()
    for line in order['items']:
        for component in line['components']:
            actual[component['product_id']]+=component['quantity']
    gross=1500*(qx+repeat)+1000*qy+2000*qb
    assert actual==expected and len(order['items'])==4 and order['gross_cents']==gross
    assert inventory(db,x)==stock_x and inventory(db,y)==stock_y
    assert_unpaid(db,order['id'])
    idem=key(); path=f'/orders/{order["id"]}/pay'
    if short:
        # Y 的 ID 后于 X；Y 少一件时，已执行的 X 扣减也必须回滚。
        assert x['product']<y['product']
        write(client,actor,path,idem=idem,status=409,code='OUT_OF_STOCK')
        assert_unpaid(db,order['id']); marker_absent(db,actor,idem)
        assert inventory(db,x)==stock_x and inventory(db,y)==stock_y and balance(db,actor['id'])==0
    else:
        write(client,actor,path,idem=idem,status=200)
        fact,payments,stocks,points=order_facts(db,order['id'])
        assert fact['status']=='PAID' and payments==[{'amount_cents':gross,'status':'SUCCEEDED'}]
        assert len(stocks)==2 and all(r['reason']=='SALE' for r in stocks)
        assert Counter({r['product_id']:-r['delta_qty'] for r in stocks})==expected
        assert inventory(db,x)==extra and inventory(db,y)==0 and balance(db,actor['id'])==gross//100
        assert sum(r['delta_points'] for r in points)==gross//100


def test_D05_claim_key_scope_and_hash(backend,make_actor):
    from app.api.orders import claim_key
    from app.models import IdempotencyRequest
    a=make_actor(); b=make_actor(); idem=key(); payload={'amount':1500,'name':'饮品'}
    with Session(backend[1]) as session:
        row,replay=claim_key(session,a['id'],'qa:claim:a',idem,payload)
        assert not replay and row.status=='IN_PROGRESS'
        with pytest.raises(HTTPException) as exc:
            claim_key(session,a['id'],'qa:claim:a',idem,payload)
        assert exc.value.status_code==409 and exc.value.detail['code']=='ORDER_STATE_CONFLICT'
        row.status='COMPLETED'; session.flush()
        with pytest.raises(HTTPException) as exc:
            claim_key(session,a['id'],'qa:claim:a',idem,payload)
        assert exc.value.detail['code']=='ORDER_STATE_CONFLICT'
        row.resource_id=a['id']; session.flush()
        # JSON 键顺序变化不应改变规范化哈希；资源与状态均相同才算重放。
        again,replay=claim_key(session,a['id'],'qa:claim:a',idem,{'name':'饮品','amount':1500})
        assert replay and again.id==row.id and again.resource_id==a['id']
        with pytest.raises(HTTPException) as exc:
            claim_key(session,a['id'],'qa:claim:a',idem,{'amount':1501,'name':'饮品'})
        assert exc.value.status_code==409 and exc.value.detail['code']=='IDEMPOTENCY_CONFLICT'
        other_scope,replay=claim_key(session,a['id'],'qa:claim:b',idem,payload)
        assert not replay and other_scope.id!=row.id
        other_actor,replay=claim_key(session,b['id'],'qa:claim:a',idem,payload)
        assert not replay and other_actor.id not in (row.id,other_scope.id)
        assert len(session.scalars(select(IdempotencyRequest).where(IdempotencyRequest.request_key==idem)).all())==3
        session.rollback()
        # 回滚之后同一个键可以重新取得，不遗留失败标记。
        assert not session.scalars(select(IdempotencyRequest).where(IdempotencyRequest.request_key==idem)).all()
        fresh,replay=claim_key(session,a['id'],'qa:claim:a',idem,payload)
        assert not replay and fresh.status=='IN_PROGRESS'
        session.rollback()


OBSERVED=datetime(2026,11,27,12,tzinfo=timezone.utc)
PRICE_CASES=[
    ('valid',{},2100,True),('old_zero',{'price_cents':0},2100,False),
    ('new_zero',{},0,False),('new_negative',{},-1,False),('same_price',{},2000,False),
    ('no_cost',{'estimated_cost_cents':None},2100,False),
    ('raise_exact_10',{},2200,True),('raise_over_10',{},2201,False),
    ('drop_exact_10',{},1800,True),('drop_over_10',{},1799,False),
    ('margin_exact_20',{'estimated_cost_cents':1680},2100,True),
    ('margin_below_20',{'estimated_cost_cents':1681},2100,False),
    ('lower_equal',{'min_price_cents':2100},2100,True),('below_lower',{'min_price_cents':2101},2100,False),
    ('upper_equal',{'max_price_cents':2100},2100,True),('above_upper',{'max_price_cents':2099},2100,False),
    ('cooldown_before',{'last_price_changed_at':OBSERVED-timedelta(hours=24)+timedelta(microseconds=1)},2100,False),
    ('cooldown_exact',{'last_price_changed_at':OBSERVED-timedelta(hours=24)},2100,True),
    ('cooldown_after',{'last_price_changed_at':OBSERVED-timedelta(hours=24)-timedelta(microseconds=1)},2100,True),
]


@pytest.mark.parametrize('name,changes,new,expected',PRICE_CASES,ids=[x[0] for x in PRICE_CASES])
def test_D06_price_allowed(backend,name,changes,new,expected):
    from app.api.agent_metrics import price_allowed
    row={'price_cents':2000,'estimated_cost_cents':1400,'min_price_cents':0,'max_price_cents':3000,
         'observed_at':OBSERVED,'last_price_changed_at':None}
    assert price_allowed({**row,**changes},new) is expected


# 模型响应仅作为确定性驱动；验证真实 LangGraph 图而不是重写一个状态机。
GRAPH_CASES=[
    ('no_tool',[0],True,'回答','NO_TOOL_EVIDENCE',0,0),
    ('tool_failed',[1,0],False,'回答','NO_TOOL_EVIDENCE',1,0),
    ('empty_answer',[1,0],True,'  ','EMPTY_ANSWER',1,1),
    ('normal',[1,0],True,'经营总结',None,1,1),
    ('fourth_summary',[1,1,1,0],True,'经营总结',None,3,3),
    ('round_limit',[1,1,1,1],True,'','ROUND_LIMIT',3,3),
    ('tool_limit',[6,1],True,'','TOOL_LIMIT',6,6),
    ('tool_overflow',[8,0],True,'经营总结',None,6,6),
]


@pytest.mark.parametrize('name,requests,ok,answer,error,calls,successful',GRAPH_CASES,ids=[x[0] for x in GRAPH_CASES])
def test_D07_graph_routes(backend,name,requests,ok,answer,error,calls,successful):
    from app.api.agent_graph import run_graph
    rounds=[]; executed=[]; latest=[]
    async def model(messages,final=False):
        n=requests[len(rounds)]
        rounds.append(final); latest[:] = messages
        return {'content':answer if not n else '', 'tool_calls':[
            {'id':f'call-{len(rounds)}-{i}','type':'function','function':{'name':'get_sales_summary','arguments':'{}'}} for i in range(n)]}
    async def tool(call):
        executed.append(call['id'])
        return {'role':'tool','tool_call_id':call['id'],'content':'{"amount":1500}' if ok else '{"error":"FAILED"}'},ok
    state=asyncio.run(run_graph([{'role':'user','content':'查询销售额'}],model,tool))
    assert state['error']==error and state['calls']==len(executed)==calls and state['successful']==successful
    assert state['rounds']==len(rounds)==len(requests) and state['rounds']<=4 and calls<=6
    assert len(set(executed))==calls
    if error is None: assert state['answer']==answer
    if name in ('fourth_summary','round_limit','tool_limit','tool_overflow'): assert rounds[-1] is True
    if name=='tool_overflow':
        responses=[m for m in latest if m['role']=='tool']
        assert len(responses)==8 and sum('TOOL_LIMIT' in m['content'] for m in responses)==2
        assert {m['tool_call_id'] for m in responses}=={f'call-1-{i}' for i in range(8)}


@pytest.mark.parametrize('locked',[False,True],ids=['create','pay'])
@pytest.mark.parametrize('offset,allowed',[(-1,False),(0,True),(1,True),(999999,True),(1000000,False),(1000001,False)])
def test_coupon_exact_clock(backend,db,make_actor,make_product,monkeypatch,locked,offset,allowed):
    from app.api import orders
    # 用固定 UTC 时间验证 [starts_at, ends_at)，不等待实际时钟，不修改系统时间。
    start=OBSERVED; end=start+timedelta(seconds=1); instant=start+timedelta(microseconds=offset)
    class FixedDateTime(datetime):
        @classmethod
        def now(cls,tz=None):
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)
    actor=make_actor(); p=make_product(); tid=template(db,p['store'],minimum=0,discount=200)
    db.execute('UPDATE coupon_templates SET starts_at=%s,ends_at=%s WHERE id=%s',(start,end,tid))
    cid=issue(db,actor['id'],tid)
    monkeypatch.setattr(orders,'datetime',FixedDateTime)
    with Session(backend[1]) as session:
        if allowed:
            assert orders.coupon_discount(session,cid,actor['id'],p['store'],1500,locked=locked)==200
        else:
            with pytest.raises(HTTPException) as exc:
                orders.coupon_discount(session,cid,actor['id'],p['store'],1500,locked=locked)
            assert exc.value.status_code==409 and exc.value.detail['code']=='COUPON_INVALID'
        session.rollback()
    assert coupon_fact(db,cid)['status']=='AVAILABLE'
