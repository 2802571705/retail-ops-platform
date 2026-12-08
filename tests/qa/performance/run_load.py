"""P01—P03：独立阶段混合负载、容器和数据库观测、逐订单事实对账。"""
import argparse
import csv
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from common import ROOT, URL, PASSWORD, command, compose, connect, key, save

HERE = Path(__file__).resolve().parent
OUT = ROOT / 'tests/results/qa_4b/load'
PRICE = 1500
STOCK = 10_000_000
STAGES = [('P01', 20, 600), ('P02_20', 20, 300), ('P02_50', 50, 300), ('P02_100', 100, 300), ('P03', 20, 3600)]


def response(r, status):
    r.raise_for_status()
    body = r.json()
    assert r.status_code == status and body['error'] is None and body['request_id'] == r.headers['X-Request-ID']
    return body['data']


def prepare(db, n):
    # 登录与数据构造不计入压测时间；账号为本次独立合成身份。
    tag = key()[:12]
    with httpx.Client(base_url=URL, timeout=30, trust_env=False) as client:
        address = f'perf-{tag}-0@retailops.com'
        user = response(client.post('/auth/register', json={'email': address, 'password': PASSWORD,
                        'display_name': 'QA性能消费者'}), 201)
        emails = [address]
        with db.transaction():
            for i in range(1, n + 1):
                addr = f'perf-{tag}-{i}@retailops.com'
                role = 'HQ_ADMIN' if i == n else 'CONSUMER'
                uid = db.execute("INSERT INTO users(email,password_hash,display_name,role) SELECT %s,password_hash,'QA性能身份',%s FROM users WHERE id=%s RETURNING id", (addr, role, user['id'])).fetchone()['id']
                if role == 'CONSUMER':
                    db.execute('INSERT INTO member_accounts(user_id) VALUES(%s)', (uid,))
                emails.append(addr)
        sessions = [response(client.post('/auth/login', json={'email': addr, 'password': PASSWORD}), 200) for addr in emails]
    return [{'id': s['user']['id'], 'token': s['access_token']} for s in sessions[:-1]], sessions[-1]['access_token']


def fixture(db):
    tag = key()[:12]
    with db.transaction():
        sid = db.execute("INSERT INTO stores(name,city,address) VALUES(%s,'QA城市','QA地址') RETURNING id", ('QA性能-'+tag,)).fetchone()['id']
        pid = db.execute("INSERT INTO products(sku,name,category) VALUES(%s,'QA性能商品','饮品') RETURNING id", ('PERF-'+tag,)).fetchone()['id']
        db.execute('INSERT INTO store_products(store_id,product_id,price_cents,estimated_cost_cents,min_price_cents,max_price_cents) VALUES(%s,%s,%s,0,0,3000)', (sid,pid,PRICE))
        db.execute('INSERT INTO inventory(store_id,product_id,available_qty) VALUES(%s,%s,%s)', (sid,pid,STOCK))
    return sid,pid


def wallets(db, accounts):
    return {r['user_id']: r['points_balance'] for r in db.execute('SELECT user_id,points_balance FROM member_accounts WHERE user_id=ANY(%s)', ([a['id'] for a in accounts],)).fetchall()}


def reconcile(db, sid, pid, accounts, initial, evidence):
    # 单表独立聚合，避免多个一对多连接产生重复金额。
    orders = db.execute('''WITH target AS MATERIALIZED (SELECT * FROM orders WHERE store_id=%s),
        items AS (SELECT i.order_id,count(*) AS n,count(*) FILTER (WHERE i.product_id=%s AND i.item_type='PRODUCT' AND i.quantity=1 AND i.unit_price_cents=1500 AND i.line_total_cents=1500 AND i.price_version_snapshot=1) AS valid FROM order_items i JOIN target o ON o.id=i.order_id GROUP BY i.order_id),
        payments AS (SELECT p.order_id,count(*) AS n,count(*) FILTER (WHERE p.amount_cents=1500 AND p.status='SUCCEEDED') AS valid FROM payments p JOIN target o ON o.id=p.order_id GROUP BY p.order_id),
        stocks AS (SELECT l.order_id,count(*) AS n,count(*) FILTER (WHERE l.store_id=o.store_id AND l.product_id=%s AND l.delta_qty=-1 AND l.reason='SALE') AS valid FROM inventory_ledger l JOIN target o ON o.id=l.order_id GROUP BY l.order_id),
        points AS (SELECT l.order_id,count(*) AS n,count(*) FILTER (WHERE a.user_id=o.user_id AND l.delta_points=15 AND l.reason='EARN' AND l.balance_after=l.balance_before+15) AS valid FROM points_ledger l JOIN target o ON o.id=l.order_id JOIN member_accounts a ON a.id=l.account_id GROUP BY l.order_id)
        SELECT o.id,o.user_id,o.status,o.gross_cents,o.payable_cents,o.points_used,o.coupon_discount_cents,o.paid_at,
        coalesce(i.n,0) AS items,coalesce(i.valid,0) AS valid_items,coalesce(p.n,0) AS payments,coalesce(p.valid,0) AS valid_payments,
        coalesce(s.n,0) AS stocks,coalesce(s.valid,0) AS valid_stocks,coalesce(t.n,0) AS points,coalesce(t.valid,0) AS valid_points
        FROM target o LEFT JOIN items i ON i.order_id=o.id LEFT JOIN payments p ON p.order_id=o.id LEFT JOIN stocks s ON s.order_id=o.id LEFT JOIN points t ON t.order_id=o.id ORDER BY o.id''',(sid,pid,pid)).fetchall()
    bad=[]; paid=set(); all_ids=set(); expected=initial.copy()
    for o in orders:
        oid=o['id']; all_ids.add(oid)
        valid = o['items']==o['valid_items']==1 and o['gross_cents']==o['payable_cents']==PRICE and o['points_used']==o['coupon_discount_cents']==0 and o['user_id'] in expected
        if o['status']=='PAID':
            paid.add(oid)
            valid = valid and o['paid_at'] is not None and all(o[k]==1 for k in ('payments','valid_payments','stocks','valid_stocks','points','valid_points'))
            if o['user_id'] in expected: expected[o['user_id']]+=15
        else:
            valid = valid and o['status']=='PENDING_PAYMENT' and o['paid_at'] is None and all(o[k]==0 for k in ('payments','stocks','points'))
        if not valid: bad.append(oid)
    stock=db.execute('SELECT available_qty FROM inventory WHERE store_id=%s AND product_id=%s',(sid,pid)).fetchone()['available_qty']
    ledger=db.execute('SELECT count(*) AS n,coalesce(sum(delta_qty),0) AS delta FROM inventory_ledger WHERE store_id=%s AND product_id=%s',(sid,pid)).fetchone()
    created_ack=set(evidence.get('created_ids',[])); paid_ack=set(evidence.get('paid_ids',[]))
    # 响应未知但实际提交的订单单独统计；绝不视为已收到成功响应。
    checks={'order_facts': not bad, 'stock': stock==STOCK-len(paid) and ledger['n']==len(paid) and ledger['delta']==-len(paid),
            'wallets': wallets(db,accounts)==expected, 'acknowledged_created': created_ack<=all_ids,
            'acknowledged_paid': paid_ack<=paid, 'evidence_present': bool(evidence)}
    return {'checks':checks,'consistent':all(checks.values()),'invalid_order_ids':bad,'orders':len(orders),'paid':len(paid),
            'pending':len(orders)-len(paid),'paid_cents':len(paid)*PRICE,'stock':stock,
            'created_without_ack':len(all_ids-created_ack),'paid_without_ack':len(paid-paid_ack)}


def sample(db, ids, phase, start):
    pg=db.execute("""SELECT count(*) AS connections,count(*) FILTER (WHERE state='active') AS active,
         count(*) FILTER (WHERE state='idle in transaction') AS idle_in_transaction,
         count(*) FILTER (WHERE wait_event_type='Lock') AS lock_waits
         FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid() AND backend_type='client backend'""").fetchone()
    stats=command(['docker','stats','--no-stream','--format','{{json .}}',*ids])
    rss=compose('exec','-T','backend','cat','/proc/1/status')
    rss_kib=int(next(line for line in rss.splitlines() if line.startswith('VmRSS:')).split()[1])
    return {'phase':phase,'elapsed_s':round(time.monotonic()-start,3),'pg':pg,'backend_pid1_rss_kib':rss_kib,'containers':[json.loads(x) for x in stats.splitlines() if x.strip()]}


def load_stats(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    total=next(r for r in rows if r['Name']=='Aggregated')
    return {k:total.get(k) for k in ('Request Count','Failure Count','Requests/s','50%','95%','99%','Average Response Time')}


def run_stage(db, accounts, hq, ids, name, n, duration):
    out=OUT/name; out.mkdir(parents=True,exist_ok=True)
    # 固定路径重复运行覆盖该阶段旧报告，先移除旧证据避免误读。
    for filename in ('outcomes.json','locust_stats.csv','locust_stats_history.csv','locust_failures.csv','locust_exceptions.csv','locust.txt','report.html','resources.jsonl','summary.json'):
        (out/filename).unlink(missing_ok=True)
    sid,pid=fixture(db); initial=wallets(db,accounts[:n]); start=time.monotonic()
    payload={'accounts':accounts[:n],'hq_token':hq,'store':sid,'product':pid,'evidence':str(out/'outcomes.json'),
             'date_from':datetime.now(timezone(timedelta(hours=8))).date().isoformat()}
    cmd=[sys.executable,'-m','locust','-f',str(HERE/'locustfile.py'),'--headless','--host','http://127.0.0.1:5174','-u',str(n),'-r','10',
         '-t',f'{duration}s','--stop-timeout','35','--csv',str(out/'locust'),'--csv-full-history','--html',str(out/'report.html')]
    observations=[]
    with (out/'resources.jsonl').open('w',encoding='utf-8') as resources, (out/'locust.txt').open('w',encoding='utf-8') as log:
        def observe(phase):
            row=sample(db,ids,phase,start); observations.append(row)
            resources.write(json.dumps(row,ensure_ascii=False,default=str)+'\n'); resources.flush()
        observe('before')
        proc=subprocess.Popen(cmd,cwd=ROOT,env={**os.environ,'QA_PERF_DATA':json.dumps(payload,ensure_ascii=False),'PYTHONUTF8':'1'},stdout=log,stderr=subprocess.STDOUT)
        try:
            while proc.poll() is None:
                observe('load')
                try: proc.wait(timeout=10)
                except subprocess.TimeoutExpired: pass
        finally:
            if proc.poll() is None:
                proc.terminate(); proc.wait(timeout=40)
        observe('after'); time.sleep(20); observe('cooldown_20s')
    evidence=json.loads((out/'outcomes.json').read_text(encoding='utf-8')) if (out/'outcomes.json').exists() else {}
    result=reconcile(db,sid,pid,accounts[:n],initial,evidence)
    counts=evidence.get('outcomes',{}); total=sum(counts.values()); system=sum(v for k,v in counts.items() if k.endswith('|system_error')); rejected=sum(v for k,v in counts.items() if k.endswith('|business_reject'))
    stats=load_stats(out/'locust_stats.csv') if (out/'locust_stats.csv').exists() else {}
    result['resource_summary']={'before':observations[0],'after':observations[-2],'cooldown':observations[-1],
        'peak_pg_connections':max(x['pg']['connections'] for x in observations),
        'peak_pg_active':max(x['pg']['active'] for x in observations),
        'peak_pg_lock_waits':max(x['pg']['lock_waits'] for x in observations),
        'peak_backend_pid1_rss_kib':max(x['backend_pid1_rss_kib'] for x in observations)}
    result['request_count_matches']=bool(stats) and int(stats['Request Count'])==total
    result.update({'stage':name,'users':n,'duration_target_s':duration,'store_id':sid,'product_id':pid,'locust_exit_code':proc.returncode,
                   'stats':stats,'recorded_requests':total,'system_errors':system,'business_rejections':rejected,
                   'system_error_rate':system/total if total else None,'all_failure_rate':(system+rejected)/total if total else None,
                   'target_p95_ms':2000,'target_system_error_rate':0.01,'outcomes':counts})
    save(out/'summary.json',result); print(json.dumps(result,ensure_ascii=False,default=str),flush=True)
    return result


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--stage',choices=['all','P01','P02','P03'],default='all'); args=parser.parse_args()
    stages=[s for s in STAGES if args.stage=='all' or s[0].startswith(args.stage)]
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/f'summary_{args.stage}.json').unlink(missing_ok=True)
    ids=compose('ps','-q','backend','db','frontend').split(); assert len(ids)==3
    results=[]
    with connect() as db:
        accounts,hq=prepare(db,max(s[1] for s in stages))
        for name,n,duration in stages:
            print(f'{name}: {n} 用户，{duration} 秒，报告 {OUT/name}',flush=True)
            results.append(run_stage(db,accounts,hq,ids,name,n,duration))
            save(OUT/f'summary_{args.stage}.json',results)
    # 业务一致性失败必须保留失败结果；负载错误率及延迟供分析，不作机械门禁。
    return int(any(not r['consistent'] or not r['recorded_requests'] or not r['request_count_matches'] for r in results))


if __name__=='__main__':
    sys.exit(main())
