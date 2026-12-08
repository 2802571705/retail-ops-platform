"""P04：复现真实销售趋势 SQL，独立数据库比较候选索引。"""
import statistics
import time
from datetime import date, timedelta

from common import ROOT, CFG, compose, connect, key, save

OUT = ROOT / 'tests/results/qa_4b/sql'
INDEX = 'ix_orders_paid_at_cover'
QUERY = """SELECT (paid_at AT TIME ZONE 'Asia/Shanghai')::date AS day,
                 count(id) AS paid_orders,sum(payable_cents) AS paid_cents
          FROM orders WHERE status IN ('PAID','COMPLETED')
            AND paid_at >= %s::timestamptz AND paid_at < %s::timestamptz
          GROUP BY 1"""


def nodes(plan):
    yield {k:plan[k] for k in ('Node Type','Index Name','Plan Rows','Actual Rows','Actual Loops',
                              'Shared Hit Blocks','Shared Read Blocks','Heap Fetches') if k in plan}
    for child in plan.get('Plans',[]):
        yield from nodes(child)


def truth(n, days):
    result={}
    for i in range(1,n+1):
        day=i%365
        if i%10 and day<days:
            k=(date(2024,1,1)+timedelta(days=day)).isoformat()
            v=result.setdefault(k,[0,0]); v[0]+=1; v[1]+=1000+(i%20)*50
    return result


def measure(db, n, days, phase):
    end=date(2024,1,1)+timedelta(days=days)
    params=('2024-01-01 00:00:00+08',f'{end.isoformat()} 00:00:00+08')
    # 先校验查询真值；随后记录相同窗口的5次暖缓存执行，不强制任何扫描方式。
    actual={r['day'].isoformat():[r['paid_orders'],int(r['paid_cents'])] for r in db.execute(QUERY,params).fetchall()}
    assert actual==truth(n,days), f'查询结果不一致：{n=} {days=} {phase=}'
    plans=[db.execute('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) '+QUERY,params).fetchone()['QUERY PLAN'][0] for _ in range(5)]
    save(OUT/f'{n}_{days}d_{phase}_plans.json',plans)
    return {'scale':n,'window_days':days,'phase':phase,'truth_ok':True,'paid_orders':sum(v[0] for v in actual.values()),
            'paid_cents':sum(v[1] for v in actual.values()),
            'execution_ms':[p['Execution Time'] for p in plans],
            'execution_median_ms':statistics.median(p['Execution Time'] for p in plans),
            'planning_ms':[p['Planning Time'] for p in plans],
            'plan_nodes':[list(nodes(p['Plan'])) for p in plans]}


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/'summary.json').unlink(missing_ok=True)
    for n in (10_000,100_000):
        for days in (1,30):
            for phase in ('before','after'):
                (OUT/f'{n}_{days}d_{phase}_plans.json').unlink(missing_ok=True)
    name='retailops_qa_perf_'+key()[:12]; archive='/tmp/'+name+'.dump'; user=CFG['POSTGRES_USER']
    def cli(*args): return compose('exec','-T','db',*args)
    results=[]
    try:
        # 仅复制当前 QA 库 Schema；不复制用户数据，不修改原 QA 库的索引。
        cli('pg_dump','-U',user,'-d','retailops_qa','--schema-only','-Fc','-f',archive)
        cli('createdb','-U',user,name)
        cli('pg_restore','-U',user,'-d',name,'--exit-on-error',archive)
        with connect(name) as db:
            db.execute("SET TIME ZONE 'Asia/Shanghai'")
            # 候选索引如果曾经存在，只在临时库中去掉以形成一致的基线。
            db.execute('DROP INDEX IF EXISTS public.'+INDEX)
            db.execute("INSERT INTO users(email,password_hash,display_name,role) SELECT 'sql-perf-'||i||'@retailops.com','synthetic-not-login','SQL样本','CONSUMER' FROM generate_series(1,100) i")
            db.execute("INSERT INTO stores(name,city,address) SELECT 'SQL样本店-'||i,'QA城市','QA地址' FROM generate_series(1,10) i")
            # 临时数据只用于 orders 单表销售趋势查询，不冒充完整交易、流水或支付记录。
            for first,n in ((1,10_000),(10_001,100_000)):
                db.execute("""INSERT INTO orders(user_id,store_id,order_source,status,gross_cents,payable_cents,created_at,paid_at)
                    SELECT 1+i%%100,1+(i/100)%%10,'ONLINE',CASE WHEN i%%10=0 THEN 'PENDING_PAYMENT' WHEN i%%3=0 THEN 'COMPLETED' ELSE 'PAID' END,
                        1000+(i%%20)*50,1000+(i%%20)*50,
                        timestamptz '2024-01-01 00:00:00+08'+(i%%365)*interval '1 day',
                        CASE WHEN i%%10<>0 THEN timestamptz '2024-01-01 00:00:00+08'+(i%%365)*interval '1 day'+interval '12 hours' END
                    FROM generate_series(%s::integer,%s::integer) i""",(first,n))
                db.execute('VACUUM (ANALYZE) orders')
                assert db.execute('SELECT count(*) AS n FROM orders').fetchone()['n']==n
                for days in (1,30): results.append(measure(db,n,days,'before'))
                started=time.monotonic()
                db.execute("CREATE INDEX "+INDEX+" ON orders(paid_at) INCLUDE(id,payable_cents) WHERE status IN ('PAID','COMPLETED')")
                build_s=time.monotonic()-started
                index_bytes=db.execute('SELECT pg_relation_size(%s::regclass) AS bytes',(INDEX,)).fetchone()['bytes']
                for days in (1,30):
                    result=measure(db,n,days,'after'); result.update(index_bytes=index_bytes,index_build_s=build_s); results.append(result)
                db.execute('DROP INDEX '+INDEX)
                save(OUT/'summary.json',{'database':name,'synthetic_orders_only':True,'runs':results})
                print(f'P04 {n} 行：1天和30天窗口真值一致，执行计划已保存',flush=True)
        comparisons=[]
        for n in (10_000,100_000):
            for days in (1,30):
                b,a=[r for r in results if r['scale']==n and r['window_days']==days]
                comparisons.append({'scale':n,'days':days,'before_median_ms':b['execution_median_ms'],'after_median_ms':a['execution_median_ms'],
                                    'candidate_used_runs':sum(any(node.get('Index Name')==INDEX for node in run) for run in a['plan_nodes']),
                                    'index_bytes':a['index_bytes'],'index_build_s':a['index_build_s']})
        save(OUT/'summary.json',{'database':name,'synthetic_orders_only':True,'runs':results,'comparisons':comparisons})
        print(f'P04 报告：{OUT/"summary.json"}',flush=True)
    finally:
        cli('dropdb','-U',user,'--if-exists',name); cli('rm','-f',archive)


if __name__=='__main__':
    main()
