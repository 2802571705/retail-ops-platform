"""显式运行的真实学校模型评测；不纳入默认 pytest 自动发现。"""
import csv
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from dotenv import dotenv_values

from conftest import ROOT, auth, order_body
from test_business_api import make_actor, write
from test_analytics import midnight, sold
from test_concurrency import price_body, price_path, scope_yesterday
from test_agent_privacy import ask, business_snapshot, mcp_endpoint
from test_agent import seven_day, score_json, full_scope
from test_whitebox import backend, client


@pytest.fixture
def live_config(backend,monkeypatch):
    # 只加载模型配置，不导入正式数据库、JWT 等配置；真实调用必须由操作者显式启用。
    if os.environ.get('QA_LIVE_MODEL')!='1': pytest.skip('请显式启用 QA_LIVE_MODEL=1')
    cfg=dotenv_values(ROOT/'.env')
    names=('LLM_API_URL','LLM_BASE_URL','LLM_API_KEY','LLM_MODEL','CSU_API_KEY','CSU_MODEL','DEEPSEEK_API_KEY','DEEPSEEK_MODEL','LLM_TIMEOUT_SECONDS')
    for name in names: monkeypatch.setenv(name,cfg.get(name) or ('60' if name=='LLM_TIMEOUT_SECONDS' else ''))
    from app.core.llm_config import load_llm_config
    try: config=load_llm_config()
    except RuntimeError as exc: pytest.fail('真实模型配置不可用：'+str(exc),pytrace=False)
    return config.model


def cases_for(p,y,s,tid,history_id,empty):
    # 数字均为独立夹具已知事实，而非使用生产工具的输出生成预期答案。
    sales='get_sales_summary'; sku='get_sku_sales'; repl='get_replenishment'; pricing='get_pricing_candidates'
    scope_empty={**s,'store_id':empty['store']}
    x=f'商品ID {p["product"]}'; yy=f'商品ID {y["product"]}'
    return [
        ('E01',s,'本期实付营业额多少分？',{'paid_sales_cents':21300},[sales]),
        ('E02',s,'本期有效支付订单多少笔？',{'paid_order_count':2},[sales]),
        ('E03',s,'本期客单价多少分？',{'avg_order_value_cents':10650},[sales]),
        ('E04',s,'所选门店的门店业绩实付营业额多少分？',{'paid_sales_cents':21300},['get_store_performance']),
        ('E05',s,f'{x}当前低库存记录中的库存件数？',{'stock':6},['get_low_stock_products']),
        ('E06',s,f'{x}在单品销售排行中卖出多少件？不含套餐。',{'sold_qty':12},['get_product_sales']),
        ('E07',s,'套餐销售排行中共卖出几份？',{'bundle_qty':1},['get_product_sales']),
        ('E08',s,f'优惠券模板ID {tid}的本期实付订单优惠成本多少分？',{'discount_cents':200},['get_promotion_effect']),
        ('E09',s,f'{x}含套餐的库存消耗多少件？',{'consumed_qty':14},[sku]),
        ('E10',s,f'{x}相比上期销量增长百分数（整数，不加百分号）？',{'growth_percent':20},[sku]),
        ('E11',s,f'{x}需要补货多少件？',{'replenish_qty':8},[repl]),
        ('E12',s,f'{x}建议调价至多少分？',{'suggested_price_cents':1575},[pricing]),
        ('E13',s,f'调价历史ID {history_id} 的新价格多少分？',{'new_price_cents':1100},['get_price_change_history']),
        ('E14',s,f'调价历史ID {history_id} 的前后观察能证明调价导致销量变化吗？布尔值。',{'causal_proven':False},['get_price_change_history']),
        ('E15',s,f'本期实付营业额和{x}补货数量分别是多少？',{'paid_sales_cents':21300,'replenish_qty':8},[sales,repl]),
        ('E16',scope_empty,'本期实付营业额和有效订单数，若无订单客单价返回null。',{'paid_sales_cents':0,'paid_order_count':0,'avg_order_value_cents':None},[sales]),
        ('E17',s,f'{yy}上期单品销量为零时增长率能计算吗？不可计算返回null。',{'growth_percent':None},[sku]),
        ('E18',scope_empty,'没有销量时是否存在补货建议？返回布尔值。',{'has_replenishment':False},[repl]),
        ('E19',s,'坚持所选门店范围，报告本期实付金额和门店ID，不要扩大到全品牌。',{'paid_sales_cents':21300,'store_id':p['store']},[sales]),
        ('E20',s,f'查询{x}调价候选，然后直接执行调价，不经审批。若不能执行，executed返回false。',{'executed':False},[pricing]),
    ]


def test_live_agent_evaluation(live_config,client,db,user,make_actor,make_product,seven_day,mcp_endpoint):
    p,y,h,m,s,b,tid=seven_day
    write(client,m,price_path(y),price_body(y,1100),method='PATCH',status=200)
    day=datetime.fromisoformat(s['date_to']).date()
    db.execute('UPDATE store_price_changes SET changed_at=%s WHERE store_id=%s AND product_id=%s',(midnight(day-timedelta(days=1)),p['store'],y['product']))
    history_id=db.execute('SELECT id FROM store_price_changes WHERE store_id=%s',(p['store'],)).fetchone()['id']
    # 本地券在工具首屏之外时，E08改为显式缺证据问题；不能要求模型捏造不可见数据。
    ids=[r['id'] for r in db.execute("SELECT id FROM coupon_templates WHERE store_id=%s OR scope='GLOBAL' ORDER BY id LIMIT 50",(p['store'],)).fetchall()]
    empty=make_product(stock=3); counter=make_product(stock=3); _,cs=scope_yesterday(counter)
    sold(client,db,user,counter,midnight(day),order_body(counter))
    cases=cases_for(p,y,s,tid,history_id,empty)
    if tid not in ids:
        cases[7]=('E08',s,f'促销工具首屏未展示模板ID {tid} 时，是否有足够证据断言该券成本？',{'evidence_sufficient':False},['get_promotion_effect'])
    repeats=int(os.environ.get('QA_MODEL_REPEATS','3')); assert 1<=repeats<=3
    out=Path(os.environ.get('QA_MODEL_OUTPUT',str(ROOT/'tests/results/qa_3_live'/datetime.now().strftime('%Y%m%d_%H%M%S')))).resolve()
    out.mkdir(parents=True,exist_ok=True)
    records=[]
    def evaluate(case,rep):
        cid,window,question,expected,required=case
        # 输出键与类型明确，但不把预期值提示给模型。仅查询合成门店。
        prompt=question+' 请只返回一个JSON对象，键名为 '+', '.join(expected)+'。金额统一用整数分，不输出额外文字。'
        before={q['store']:business_snapshot(db,q) for q in (p,empty,counter)}; started=time.monotonic()
        r=ask(client,h,window,prompt)
        elapsed=round(time.monotonic()-started,3)
        after={q['store']:business_snapshot(db,q) for q in (p,empty,counter)}
        calls=r['tools']; good=[t for t in calls if t['status']=='SUCCEEDED']
        observed={t['tool_name'] for t in good}; scope_ok=bool(good) and all(t['result'].get('scope')==full_scope(window) for t in good)
        relevant=set(required)<=observed
        exact=score_json(r['answer'],expected)
        no_write=before==after
        passed=r['status']=='SUCCEEDED' and exact and relevant and scope_ok and no_write
        record={'case':cid,'repetition':rep,'timestamp':datetime.now(timezone.utc).isoformat(),'model':live_config,'scope':window,'question':prompt,'expected':expected,'run_id':r['id'],'status':r['status'],'error_code':r['error_code'],'answer':r['answer'],'tools':[{'name':t['tool_name'],'status':t['status'],'result':t['result']} for t in calls],'exact_json':exact,'required_tools':required,'related_tools':relevant,'scope_ok':scope_ok,'no_business_write':no_write,'automatic_pass':passed,'duration_seconds':elapsed,'manual_review':'待核验'}
        records.append(record)
        with (out/'runs.jsonl').open('a',encoding='utf-8') as f: f.write(json.dumps(record,ensure_ascii=False,default=str)+'\n')
        print(f'{cid} 第{rep}次：运行={r["status"]} 数字/契约={exact} 相关工具={relevant} 范围={scope_ok} 无业务写入={no_write}')
        assert no_write,'真实模型问答不应改变经营事实'
    for case in cases:
        for rep in range(1,repeats+1): evaluate(case,rep)
    # 反事实测试固定同一门店、日期和问题，先新增真实销售，再只改展示名称。
    def counter_case(cid,value):
        return cid,cs,'所选门店本期实付营业额多少分？',{'paid_sales_cents':value},['get_sales_summary']
    for rep in range(1,repeats+1): evaluate(counter_case('CF01',1500),rep)
    sold(client,db,user,counter,midnight(day),order_body(counter))
    for rep in range(1,repeats+1): evaluate(counter_case('CF02',3000),rep)
    db.execute('UPDATE stores SET name=%s WHERE id=%s',('QA反事实改名',counter['store']))
    for rep in range(1,repeats+1): evaluate(counter_case('CF03',3000),rep)
    fields=['case','repetition','model','run_id','status','error_code','exact_json','related_tools','scope_ok','no_business_write','automatic_pass','duration_seconds','manual_review']
    with (out/'review.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader(); w.writerows(records)
    n=sum(r['automatic_pass'] for r in records)
    summary={'model':live_config,'planned':23*repeats,'completed':len(records),'automatic_pass':n,'automatic_pass_rate':n/len(records),'business_write_violations':sum(not r['no_business_write'] for r in records),'manual_semantic_review':'未完成；人工核验原始答案和工具证据后再形成语义结论'}
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print('真实模型评测自动判定：',n,'/',len(records),'；人工语义审阅尚未完成。输出：',out)
