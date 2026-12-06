"""QA.3：经营工具真值、MCP 契约、审批状态及模型故障处理。"""
import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from conftest import auth, expect, inventory, key, order_body
from test_business_api import (add_sku, bundle_body, bundle_order, issue, make_actor,
                               marker_absent, part, template, write)
from test_analytics import midnight, sold, TZ
from test_concurrency import (candidate, price_body, price_path, price_history,
                              scope_yesterday, setting, assert_price_change)
from test_agent_privacy import (TOOLS, ask, business_snapshot, calls_message,
                                mcp_endpoint, model_stub)
from test_whitebox import backend, client

BASE='/hq/agent'
DAY=timedelta(days=1)


def get(client,h,path,params=None,status=200,code=None):
    return expect(client.get(BASE+path,params=params,headers=auth(h['token'])),status,code)


def rules(client,h,s,mode='sku_sales'):
    return get(client,h,'/rules',{**s,'mode':mode})


def item(result,p):
    return next(r for r in result['items'] if r['product_id']==p['product'] and r['store_id']==p['store'])


def mcp_int(value):
    # 聚合金额可能以 Decimal 序列化后的整数字符串返回；严格校验，不截断小数或接受布尔值。
    if type(value) is int:
        return value
    assert type(value) is str and value.isascii() and value.isdecimal(), f'非法整数值：{value!r}'
    return int(value)


def mcp_results(h,s,names):
    from app.api import mcp_client
    async def run():
        async with mcp_client.open_mcp('Bearer '+h['token']) as session:
            listing=await session.list_tools()
            assert {t.name for t in listing.tools}==set(TOOLS)
            for t in listing.tools:
                assert t.annotations.readOnlyHint is True and t.annotations.destructiveHint is False
                assert {'date_from','date_to','store_id'} <= set(t.inputSchema['properties'])
            schemas=await mcp_client.discover_tools(session,dict.fromkeys(TOOLS,'QA'))
            assert {t['function']['name'] for t in schemas}==set(TOOLS)
            assert all(t['function']['parameters']=={'type':'object','properties':{},'additionalProperties':False} for t in schemas)
            return {n:await mcp_client.call_mcp_tool(session,n,s) for n in names}
    return asyncio.run(run())


def full_scope(s):
    return {**s,'days':(datetime.fromisoformat(s['date_to'])-datetime.fromisoformat(s['date_from'])).days+1,'timezone':'Asia/Shanghai'}


@pytest.mark.parametrize('case',['missing','cursor','extra'])
def test_A01_discovery_contract(backend,case):
    from app.api.mcp_client import discover_tools
    tools=[SimpleNamespace(name=n,description=n) for n in TOOLS]
    if case=='missing': tools.pop()
    if case=='extra': tools.append(SimpleNamespace(name='unapproved',description='不在允许集合'))
    session=SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(tools=tools,nextCursor='next' if case=='cursor' else None)))
    if case=='extra':
        schemas=asyncio.run(discover_tools(session,dict.fromkeys(TOOLS,'QA')))
        assert {s['function']['name'] for s in schemas}==set(TOOLS)
    else:
        with pytest.raises(RuntimeError,match='MCP_TOOLSET_MISMATCH'):
            asyncio.run(discover_tools(session,dict.fromkeys(TOOLS,'QA')))


@pytest.mark.parametrize('case',['structured','text','error','missing_id','wrong_scope','bad_json','two_blocks','not_dict'])
def test_A03_result_contract(backend,case):
    from app.api.mcp_client import call_mcp_tool
    s={'date_from':'2026-01-01','date_to':'2026-01-01','store_id':1,'days':1,'timezone':'Asia/Shanghai'}
    data={'scope':dict(s),'mcp_request_id':'qa-contract','paid_sales_cents':1500}
    result=SimpleNamespace(isError=case=='error',structuredContent=data,content=[])
    if case=='missing_id': data.pop('mcp_request_id')
    if case=='wrong_scope': data['scope']['store_id']=2
    if case=='not_dict': result.structuredContent=[]
    if case in ('text','bad_json','two_blocks'):
        result.structuredContent=None
        result.content=[SimpleNamespace(type='text',text='{' if case=='bad_json' else json.dumps(data))]
        if case=='two_blocks': result.content*=2
    session=SimpleNamespace(call_tool=AsyncMock(return_value=result))
    if case in ('structured','text'):
        assert asyncio.run(call_mcp_tool(session,'get_sales_summary',s))==data
    else:
        error=json.JSONDecodeError if case=='bad_json' else RuntimeError
        with pytest.raises(error,match=None if case=='bad_json' else 'MCP_TOOL_FAILED' if case=='error' else 'MCP_INVALID_RESULT'):
            asyncio.run(call_mcp_tool(session,'get_sales_summary',s))
    session.call_tool.assert_awaited_once_with('get_sales_summary',arguments={k:s[k] for k in ('date_from','date_to','store_id')})


@pytest.fixture
def seven_day(client,db,user,make_product,make_actor):
    # 7天本期单品12、上期10；套餐再消耗2件，期末库存6，覆盖恰好3天。
    p=make_product(stock=28); h=make_actor('HQ_ADMIN'); m=make_actor('STORE_ADMIN',p['store'])
    day,s=scope_yesterday(p); s['date_from']=(day-6*DAY).isoformat()
    y=add_sku(db,p['store'],price=1000,stock=10)
    b=write(client,m,f'/admin/stores/{p["store"]}/bundles',bundle_body([part(p,2),part(y)],3500))
    sold(client,db,user,p,midnight(day-7*DAY),order_body(p,quantity=10))
    tid=template(db,p['store'],minimum=0,discount=200); cid=issue(db,user['id'],tid)
    sold(client,db,user,p,midnight(day),order_body(p,quantity=12,coupon=cid))
    db.execute('UPDATE user_coupons SET issued_at=%s WHERE id=%s',(midnight(day),cid))
    sold(client,db,user,p,midnight(day),bundle_order(p,b))
    # 初始28 - 10 - 12 - 2 = 4；另补2作为夹具事实，保留库存流水。
    write(client,m,f'/admin/stores/{p["store"]}/stock-adjustments',{'product_id':p['product'],'delta_qty':2,'reason':'QA期末库存'})
    assert inventory(db,p)==6 and inventory(db,y)==9
    return p,y,h,m,s,b,tid


def test_A04_nine_tool_truth(client,db,user,seven_day,mcp_endpoint):
    p,y,h,m,s,b,tid=seven_day
    # 调价历史使用附加商品，避免改变待测涨价候选的冷却条件。
    write(client,m,price_path(y),price_body(y,1100),method='PATCH',status=200)
    day=datetime.fromisoformat(s['date_to']).date()
    db.execute('UPDATE store_price_changes SET changed_at=%s WHERE store_id=%s AND product_id=%s',(midnight(day-DAY),p['store'],y['product']))
    before=business_snapshot(db,p)
    results=mcp_results(h,full_scope(s),TOOLS)
    sales=results['get_sales_summary']
    assert (sales['paid_order_count'],mcp_int(sales['paid_sales_cents']),mcp_int(sales['gross_order_amount_cents']),mcp_int(sales['coupon_discount_cents']),sales['avg_order_value_cents'])==(2,21300,21500,200,10650)
    store=results['get_store_performance']['items']; assert len(store)==1 and mcp_int(store[0]['paid_sales_cents'])==21300
    sku=item(results['get_sku_sales'],p)
    assert (sku['sold_qty'],sku['previous_qty'],sku['consumed_qty'],sku['available_qty'],sku['cover_days'],sku['growth_percent'])==(12,10,14,6,3,20)
    assert item(results['get_replenishment'],p)['replenish_qty']==8
    assert item(results['get_pricing_candidates'],p)['suggested_price_cents']==1575
    assert {r['product_id']:r['available_qty'] for r in results['get_low_stock_products']['items']}=={p['product']:6,y['product']:9}
    prod=results['get_product_sales']['items']; assert {(r['item_type'],mcp_int(r['sold_qty']),mcp_int(r['gross_line_amount_cents'])) for r in prod}=={('PRODUCT',12,18000),('BUNDLE',1,3500)}
    promo=results['get_promotion_effect']
    # 全局券也占分页位置，按独立数据库事实确定本店券是否处于首50条。
    ids=[r['id'] for r in db.execute("SELECT id FROM coupon_templates WHERE store_id=%s OR scope='GLOBAL' ORDER BY id LIMIT 50",(p['store'],)).fetchall()]
    assert [r['template_id'] for r in promo['items']]==ids
    if tid in ids:
        row=next(r for r in promo['items'] if r['template_id']==tid)
        assert (row['issued_in_period'],row['paid_redemptions_in_period'],mcp_int(row['paid_coupon_discount_cents']),row['cohort_redemption_rate_percent'])==(1,1,200,'100.00')
    else:
        # 本店券不在首屏时，完整报表仍需给出准确真值；不能将截断误报为工具数据错误。
        assert promo['truncated'] is True
        page=1+db.execute("SELECT count(*) AS n FROM coupon_templates WHERE (store_id=%s OR scope='GLOBAL') AND id<%s",(p['store'],tid)).fetchone()['n']//50
        data=expect(client.get('/hq/analytics/promotions',headers=auth(h['token']),params={**s,'page':page,'page_size':50}),200)
        row=next(r for r in data['items'] if r['template_id']==tid); assert mcp_int(row['paid_coupon_discount_cents'])==200
    hist=results['get_price_change_history']['items']; assert len(hist)==1
    assert (hist[0]['old_price_cents'],hist[0]['new_price_cents'],hist[0]['effect']['days'])==(1000,1100,1)
    assert hist[0]['effect']['after']['sold_qty']==0 and hist[0]['effect']['after']['gross_cents']==0
    assert '不是因果' in results['get_price_change_history']['metric_notes']
    for name,r in results.items():
        assert r['scope']==full_scope(s)
        logs=db.execute("SELECT detail FROM audit_logs WHERE action='MCP_TOOL_READ' AND detail->>'request_id'=%s",(r['mcp_request_id'],)).fetchall()
        assert len(logs)==1 and logs[0]['detail']['tool_name']==name and logs[0]['detail']['scope']==r['scope']
    assert business_snapshot(db,p)==before


def test_A04_truncation(client,db,user,make_product,make_actor,mcp_endpoint):
    p=make_product(stock=1); h=make_actor('HQ_ADMIN'); m=make_actor('STORE_ADMIN',p['store']); day,s=scope_yesterday(p)
    extras=[add_sku(db,p['store'],stock=1) for _ in range(50)]
    # 两笔订单覆盖51个独立SKU，避免单笔超过30行的业务限制。
    all_skus=[p]+extras
    for batch in (all_skus[:30],all_skus[30:]):
        body=order_body(batch[0]); body['items']=[order_body(q)['items'][0] for q in batch]
        sold(client,db,user,p,midnight(day),body)
    # 11个真实人工调价，历史工具只应展示最近10条。
    for q in [p]+extras[:10]:
        write(client,m,price_path(q),price_body(q,q['price']+1),method='PATCH',status=200)
    db.execute('UPDATE store_price_changes SET changed_at=%s WHERE store_id=%s',(midnight(day),p['store']))
    results=mcp_results(h,full_scope(s),('get_sku_sales','get_low_stock_products','get_product_sales','get_replenishment','get_price_change_history'))
    for name in ('get_sku_sales','get_low_stock_products','get_product_sales','get_replenishment'):
        assert results[name]['total']==51 and len(results[name]['items'])==50 and results[name]['truncated'] is True
    hist=results['get_price_change_history']; assert len(hist['items'])==10 and hist['truncated'] is True
    assert [r['id'] for r in hist['items']]==[r['id'] for r in db.execute('SELECT id FROM store_price_changes WHERE store_id=%s ORDER BY id DESC LIMIT 10',(p['store'],)).fetchall()]


@pytest.mark.parametrize('days,used,stock,expected',[(7,14,3,11),(7,0,3,0),(3,5,1,11)])
def test_A05_replenishment_formula(client,db,user,make_product,make_actor,days,used,stock,expected):
    p=make_product(stock=used+stock); h=make_actor('HQ_ADMIN'); day,s=scope_yesterday(p); s['date_from']=(day-(days-1)*DAY).isoformat()
    if used: sold(client,db,user,p,midnight(day),order_body(p,quantity=used))
    row=item(rules(client,h,s),p)
    assert row['consumed_qty']==used and row['cover_days']==(round(stock*days/used,2) if used else None)
    rec=rules(client,h,s,'replenishment')
    if expected: assert item(rec,p)['replenish_qty']==expected
    else: assert rec['items']==[] and rec['total']==0


@pytest.mark.parametrize('prev,qty,stock,direction,price',[(10,12,5,'PRICE_INCREASE',1575),(10,11,4,None,None),(10,12,6,None,None),(10,8,16,'DISCOUNT_PRICE',1425),(10,8,15,None,None),(10,9,20,None,None),(5,0,1,'DISCOUNT_PRICE',1425),(0,12,1,None,None),(4,5,1,'PRICE_INCREASE',1575),(4,4,1,None,None)])
def test_A06_candidate_selection(client,db,user,make_product,make_actor,prev,qty,stock,direction,price):
    p=make_product(stock=prev+qty+stock); h=make_actor('HQ_ADMIN'); day,s=scope_yesterday(p); s['date_from']=(day-6*DAY).isoformat()
    if prev: sold(client,db,user,p,midnight(day-7*DAY),order_body(p,quantity=prev))
    if qty: sold(client,db,user,p,midnight(day),order_body(p,quantity=qty))
    row=item(rules(client,h,s),p); assert (row['sold_qty'],row['previous_qty'],row['available_qty'])==(qty,prev,stock)
    assert row['growth_percent']==(round((qty-prev)*100/prev,2) if prev else None)
    candidates=rules(client,h,s,'price_candidates')['items']
    if direction: assert len(candidates)==1 and (candidates[0]['direction'],candidates[0]['suggested_price_cents'])==(direction,price)
    else: assert candidates==[]


@pytest.mark.parametrize('days,end_offset,status',[(1,1,200),(30,1,200),(31,1,422),(1,0,422),(1,2,200),(0,1,422)])
def test_A07_scope(client,make_actor,make_product,days,end_offset,status):
    p=make_product(); h=make_actor('HQ_ADMIN'); today=datetime.now(TZ).date(); end=today-end_offset*DAY
    s={'store_id':p['store'],'date_from':(end-(days-1)*DAY).isoformat(),'date_to':end.isoformat()}
    get(client,h,'/rules',s,status,'INVALID_DATE_RANGE' if status==422 else None)


@pytest.mark.parametrize('length,blank,status',[(0,False,422),(1,False,201),(1000,False,201),(1001,False,422),(3,True,422)])
def test_A07_question(client,db,make_product,make_actor,model_stub,length,blank,status):
    p=make_product(); h=make_actor('HQ_ADMIN'); _,s=scope_yesterday(p); captured,scripts=model_stub
    if status==201: scripts.extend([calls_message([('get_sales_summary','{}')]),{'role':'assistant','content':'无销售记录。'}])
    result=expect(client.post(BASE+'/runs',headers=auth(h['token']),json={**s,'question':(' ' if blank else '问')*length}),status)
    if status==201: assert result['status']=='SUCCEEDED' and len(captured)==2
    else: assert not captured and not db.execute('SELECT id FROM agent_runs WHERE operator_id=%s',(h['id'],)).fetchall()


def proposal(p,s,run=None):
    return {**s,'product_id':p['product'],'expected_price_version':p['version'],'suggested_price_cents':1575,'agent_run_id':run}


def submit(client,h,p,s,run=None,**kw):
    return write(client,h,BASE+'/recommendations',proposal(p,s,run),**kw)


def audit_count(db,action,target):
    return db.execute('SELECT count(*) AS n FROM audit_logs WHERE action=%s AND target_id=%s',(action,target)).fetchone()['n']


@pytest.mark.parametrize('linked',[False,True])
def test_A09_propose(client,db,user,make_product,make_actor,model_stub,linked):
    p,s=candidate(client,db,user,make_product); h=make_actor('HQ_ADMIN'); run=None
    if linked:
        _,scripts=model_stub; scripts.extend([calls_message([('get_pricing_candidates','{}')]),{'role':'assistant','content':'建议1575分。'}])
        r=ask(client,h,s,'请查询调价候选。'); assert r['status']=='SUCCEEDED'; run=r['id']
    idem=key(); before=setting(db,p); r=submit(client,h,p,s,run,idem=idem)
    assert r['status']=='PENDING' and r['agent_run_id']==run and r['metrics_snapshot']['metrics']['suggested_price_cents']==1575
    assert submit(client,h,p,s,run,idem=idem)==r
    submit(client,h,p,s,run,status=409,code='PENDING_EXISTS')
    listing=get(client,h,'/recommendations',{'store_id':p['store'],'status':'PENDING'})
    assert [x['id'] for x in listing['items']]==[r['id']]
    assert setting(db,p)==before and not price_history(db,p) and audit_count(db,'PRICE_PROPOSAL_CREATE',r['id'])==1


@pytest.mark.parametrize('mismatch',['date','product','version','price','failed'])
def test_A10_evidence(client,db,user,make_product,make_actor,model_stub,mismatch):
    p,s=candidate(client,db,user,make_product); h=make_actor('HQ_ADMIN'); _,scripts=model_stub
    scripts.extend([calls_message([('get_pricing_candidates','{}')]),{'role':'assistant','content':'规则候选。'}])
    r=ask(client,h,s,'查询候选。'); assert r['status']=='SUCCEEDED'
    # 故意修改本测试自己生成的工具证据，隔离验证证据关联判断，不冒充真实模型记录。
    evidence=r['tools'][0]['result']
    if mismatch=='date': evidence['scope']['date_from']='2000-01-01'
    elif mismatch=='product': evidence['items'][0]['product_id']+=10000000
    elif mismatch=='version': evidence['items'][0]['price_version']+=1
    elif mismatch=='price': evidence['items'][0]['suggested_price_cents']+=1
    db.execute('UPDATE agent_tool_calls SET result=%s::jsonb,status=%s WHERE run_id=%s',(json.dumps(evidence),'FAILED' if mismatch=='failed' else 'SUCCEEDED',r['id']))
    before=business_snapshot(db,p); idem=key()
    submit(client,h,p,s,r['id'],idem=idem,status=422,code='INVALID_AGENT_EVIDENCE')
    assert business_snapshot(db,p)==before; marker_absent(db,h,idem)


@pytest.mark.parametrize('decision',['APPROVED','REJECTED'])
def test_A11_review(client,db,user,make_product,make_actor,decision):
    p,s=candidate(client,db,user,make_product); h=make_actor('HQ_ADMIN'); reviewer=make_actor('HQ_ADMIN'); r=submit(client,h,p,s)
    path=f'/recommendations/{r["id"]}/review'; body={'decision':decision,'reason':'QA独立审批'}; before=setting(db,p)
    result=write(client,reviewer,BASE+path,body,status=200)
    assert result['status']==decision and result['reviewed_by']==reviewer['id'] and result['reviewed_at']
    assert write(client,reviewer,BASE+path,body,status=200)==result
    write(client,reviewer,BASE+path,{**body,'decision':'REJECTED' if decision=='APPROVED' else 'APPROVED'},status=409,code='RECOMMENDATION_STATE_CONFLICT')
    if decision=='APPROVED': assert assert_price_change(db,p,1575,'RECOMMENDATION')['recommendation_id']==r['id']
    else: assert setting(db,p)==before and not price_history(db,p)
    assert audit_count(db,'PRICE_PROPOSAL_'+decision,r['id'])==1


@pytest.mark.parametrize('cause',['manual','stock','next_day'])
def test_A12_stale(client,db,user,make_product,make_actor,monkeypatch,cause):
    from app.api import agent_metrics
    p,s=candidate(client,db,user,make_product); h=make_actor('HQ_ADMIN'); m=make_actor('STORE_ADMIN',p['store']); r=submit(client,h,p,s)
    if cause=='manual': write(client,m,price_path(p),price_body(p,1600),method='PATCH',status=200)
    elif cause=='stock': write(client,m,f'/admin/stores/{p["store"]}/stock-adjustments',{'product_id':p['product'],'delta_qty':20,'reason':'QA经营依据变化'})
    else:
        class Tomorrow(datetime):
            @classmethod
            def now(cls,tz=None): return datetime.now(tz)+DAY
        monkeypatch.setattr(agent_metrics,'datetime',Tomorrow)
    before=setting(db,p); history=price_history(db,p)
    write(client,h,BASE+f'/recommendations/{r["id"]}/review',{'decision':'APPROVED','reason':'QA过期审批'},status=409,code='PRICE_VERSION_CONFLICT' if cause=='manual' else 'PRICE_RULE_CHANGED')
    row=db.execute('SELECT status,reviewed_by,reviewed_at FROM price_recommendations WHERE id=%s',(r['id'],)).fetchone()
    assert row['status']=='STALE' and row['reviewed_by']==h['id'] and row['reviewed_at']
    assert setting(db,p)==before and price_history(db,p)==history and audit_count(db,'PRICE_PROPOSAL_STALE',r['id'])==1


@pytest.mark.parametrize('case',['valid','stock','qty','old_window','linked','wrong_evidence'])
def test_A13_replenish(client,db,user,make_product,make_actor,model_stub,case):
    p,s=candidate(client,db,user,make_product); h=make_actor('HQ_ADMIN'); body={**s,'product_id':p['product'],'expected_stock':2,'replenish_qty':40}; idem=key()
    if case=='stock': body['expected_stock']=3
    if case=='qty': body['replenish_qty']=41
    if case=='old_window': body.update(date_from=(datetime.fromisoformat(s['date_from']).date()-DAY).isoformat(),date_to=(datetime.fromisoformat(s['date_to']).date()-DAY).isoformat())
    if case in ('linked','wrong_evidence'):
        _,scripts=model_stub; scripts.extend([calls_message([('get_replenishment' if case=='linked' else 'get_sales_summary','{}')]),{'role':'assistant','content':'经营数据。'}])
        r=ask(client,h,s,'查询补货。'); assert r['status']=='SUCCEEDED'; body['agent_run_id']=r['id']
    before=business_snapshot(db,p)
    if case in ('valid','linked'):
        r=write(client,h,BASE+'/replenishments',body,idem=idem)
        assert r['delta_qty']==40 and write(client,h,BASE+'/replenishments',body,idem=idem)==r and inventory(db,p)==42
        assert audit_count(db,'AGENT_REPLENISHMENT',r['ledger_id'])==1
        row=db.execute('SELECT reason,delta_qty,order_id FROM inventory_ledger WHERE id=%s',(r['ledger_id'],)).fetchone()
        assert row=={'reason':'RESTOCK','delta_qty':40,'order_id':None}
        after=business_snapshot(db,p)
        assert all(after[k]==before[k] for k in before if k not in ('inventory','ledger')) and len(after['ledger'])==len(before['ledger'])+1
    else:
        code={'stock':'STOCK_RULE_CHANGED','qty':'STOCK_RULE_CHANGED','old_window':'INVALID_DATE_RANGE','wrong_evidence':'INVALID_AGENT_EVIDENCE'}[case]
        write(client,h,BASE+'/replenishments',body,idem=idem,status=409 if case in ('stock','qty') else 422,code=code)
        assert business_snapshot(db,p)==before; marker_absent(db,h,idem)


@pytest.mark.parametrize('case,code',[('429','LLM_HTTP_429'),('500','LLM_HTTP_500'),('malformed','LLM_UNAVAILABLE'),('empty_choices','LLM_INVALID_RESPONSE'),('bad_message','LLM_INVALID_RESPONSE'),('timeout','LLM_UNAVAILABLE')])
def test_A_model_failure(client,db,make_actor,make_product,mcp_endpoint,monkeypatch,case,code):
    from app.api import agent
    from app.core.llm_config import LLMConfig
    p=make_product(); h=make_actor('HQ_ADMIN'); _,s=scope_yesterday(p); before=business_snapshot(db,p)
    def respond(request):
        if case=='timeout': raise httpx.ReadTimeout('QA模拟超时',request=request)
        if case in ('429','500'): return httpx.Response(int(case),json={'error':'QA故障'})
        if case=='malformed': return httpx.Response(200,content=b'{')
        return httpx.Response(200,json={'choices':[] if case=='empty_choices' else [{'message':'invalid'}]})
    # 仅替换 Agent 的 HTTP 客户端工厂，不影响真实 MCP 客户端或数据库。
    monkeypatch.setattr(agent,'httpx',SimpleNamespace(AsyncClient=lambda **kw:httpx.AsyncClient(transport=httpx.MockTransport(respond),**kw),HTTPStatusError=httpx.HTTPStatusError))
    monkeypatch.setattr(agent,'load_llm_config',lambda:LLMConfig('http://127.0.0.1/qa','QA-only','qa-failure',1))
    r=ask(client,h,s,'查询营业额。'); assert r['status']=='FAILED' and r['error_code']==code and r['finished_at'] and not r['tools']
    assert get(client,h,f'/runs/{r["id"]}')==r and any(x['id']==r['id'] for x in get(client,h,'/runs'))
    assert business_snapshot(db,p)==before


def test_A_model_no_evidence(client,db,make_actor,make_product,model_stub):
    p=make_product(); h=make_actor('HQ_ADMIN'); _,s=scope_yesterday(p); _,scripts=model_stub
    scripts.append({'role':'assistant','content':'虚构销售额999分。'})
    r=ask(client,h,s,'查询营业额。'); assert r['status']=='FAILED' and r['error_code']=='NO_TOOL_EVIDENCE' and not r['tools']


def score_json(answer,expected):
    # 只接受约定的 JSON 键及整数/布尔/null 等精确值，不用子串数字匹配。
    try:
        value=json.loads(answer.strip())
    except (ValueError,AttributeError): return False
    return isinstance(value,dict) and set(value)==set(expected) and all(type(value[k]) is type(v) and value[k]==v for k,v in expected.items())


def test_A14_wrong_number(client,make_actor,make_product,model_stub):
    p=make_product(); h=make_actor('HQ_ADMIN'); _,s=scope_yesterday(p); _,scripts=model_stub
    scripts.extend([calls_message([('get_sales_summary','{}')]),{'role':'assistant','content':'{"paid_sales_cents":999}'}])
    r=ask(client,h,s,'返回营业额分值JSON。'); assert r['status']=='SUCCEEDED' and mcp_int(r['tools'][0]['result']['paid_sales_cents'])==0
    assert not score_json(r['answer'],{'paid_sales_cents':0})
    print('A14 已验证：运行成功不代表语义正确，独立判定器拒绝错误金额。')


@pytest.mark.parametrize('kind',['wrong_scope','is_error'])
def test_A03_host_rejects_result(client,db,make_actor,make_product,model_stub,monkeypatch,kind):
    from app.api import agent,mcp_client
    p=make_product(); h=make_actor('HQ_ADMIN'); _,s=scope_yesterday(p); _,scripts=model_stub
    scripts.extend([calls_message([('get_sales_summary','{}')]),{'role':'assistant','content':'无法取得证据。'}])
    async def rejected(session,name,scope):
        data={'scope':{**scope,'store_id':p['store']+1},'mcp_request_id':'qa-invalid'}
        fake=SimpleNamespace(call_tool=AsyncMock(return_value=SimpleNamespace(isError=kind=='is_error',structuredContent=data,content=[])))
        return await mcp_client.call_mcp_tool(fake,name,scope)
    monkeypatch.setattr(agent,'call_mcp_tool',rejected)
    before=business_snapshot(db,p); r=ask(client,h,s,'查询销售额。')
    assert r['status']=='FAILED' and r['error_code']=='NO_TOOL_EVIDENCE' and len(r['tools'])==1
    assert r['tools'][0]['status']=='FAILED' and r['tools'][0]['result']['error']=='TOOL_REJECTED_OR_FAILED'
    assert business_snapshot(db,p)==before
