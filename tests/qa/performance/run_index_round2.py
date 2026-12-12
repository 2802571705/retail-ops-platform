"""P05：销售趋势索引专项，复用 QA 隔离数据库，不修改正式迁移。"""
from datetime import date, datetime, timedelta
from statistics import median
from time import perf_counter

from common import ROOT, CFG, compose, connect, key, save

OUT = ROOT / 'tests/results/qa_4b/index_round2' / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
CANDIDATES = {
    'baseline': None,
    'original': "CREATE INDEX ix_p05_original ON orders(paid_at) INCLUDE(id,payable_cents) WHERE status IN ('PAID','COMPLETED')",
    'nonnull_cover': "CREATE INDEX ix_p05_nonnull_cover ON orders(paid_at) INCLUDE(id,status,payable_cents) WHERE paid_at IS NOT NULL",
}
EXPLAIN = 'EXPLAIN (ANALYZE, BUFFERS, WAL, FORMAT JSON) '


def query(store):
    return """SELECT (paid_at AT TIME ZONE 'Asia/Shanghai')::date AS day,
                     count(id) AS paid_orders, sum(payable_cents) AS paid_cents
              FROM orders WHERE status IN ($3,$4)
                AND paid_at >= $1 AND paid_at < $2""" + (
        ' AND store_id = $5' if store else '') + ' GROUP BY 1'


def truth(n, days, store):
    result = {}
    for i in range(1, n + 1):
        day = i % 365
        if i % 10 and day < days and (not store or 1 + (i // 100) % 10 == store):
            d = (date(2024, 1, 1) + timedelta(days=day)).isoformat()
            v = result.setdefault(d, [0, 0])
            v[0] += 1
            v[1] += 1000 + i % 20 * 50
    return result


def measure(db, n, days, store, mode, variant):
    db.execute('SET plan_cache_mode = ' + mode)
    db.execute('PREPARE p05(timestamptz,timestamptz,varchar,varchar' + (',bigint' if store else '') + ') AS ' + query(store))
    end = date(2024, 1, 1) + timedelta(days=days)
    args = "('2024-01-01 00:00:00+08','" + end.isoformat() + " 00:00:00+08','PAID','COMPLETED'" + (f',{store}' if store else '') + ')'
    statement = 'EXECUTE p05' + args
    actual = {r['day'].isoformat(): [r['paid_orders'], int(r['paid_cents'])] for r in db.execute(statement).fetchall()}
    assert actual == truth(n, days, store), (n, days, store, mode, variant)
    plans = [db.execute(EXPLAIN + statement).fetchone()['QUERY PLAN'][0] for _ in range(20)]
    db.execute('DEALLOCATE p05')
    times = [p['Execution Time'] for p in plans]
    name = f'{n}_{days}d_store{store}_{mode}_{variant}'
    save(OUT / (name + '.json'), plans)
    return dict(scale=n, days=days, store=store, mode=mode, variant=variant,
                truth_ok=True, median_ms=median(times), execution_ms=times,
                planning_median_ms=median(p['Planning Time'] for p in plans), plan_file=name+'.json')


def write_cost(db, n, variant):
    """同一批2000笔订单建单、支付、履约的表级写入成本；回滚，不是完整支付TPS。"""
    db.execute('SET plan_cache_mode = auto')
    results = []
    for _ in range(3):
        db.execute('VACUUM (ANALYZE) orders')
        with db.transaction(force_rollback=True):
            start = perf_counter()
            lo = db.execute('SELECT max(id) AS id FROM orders').fetchone()['id']
            plans = [db.execute(EXPLAIN + """INSERT INTO orders(user_id,store_id,order_source,status,gross_cents,payable_cents,created_at)
                SELECT 1+i%100,1+(i/100)%10,'ONLINE','PENDING_PAYMENT',1500,1500,now()
                FROM generate_series(1,2000) i""").fetchone()['QUERY PLAN'][0]]
            plans.append(db.execute(EXPLAIN + "UPDATE orders SET status='PAID',paid_at=now() WHERE id > %s", (lo,)).fetchone()['QUERY PLAN'][0])
            plans.append(db.execute(EXPLAIN + "UPDATE orders SET status='COMPLETED' WHERE id > %s", (lo,)).fetchone()['QUERY PLAN'][0])
            assert db.execute("SELECT count(*) AS n FROM orders WHERE id > %s AND status='COMPLETED'", (lo,)).fetchone()['n'] == 2000
            elapsed = (perf_counter() - start)*1000
            results.append(dict(elapsed_ms=elapsed, execution_ms=sum(p['Execution Time'] for p in plans),
                                wal_bytes=sum(p['Plan'].get('WAL Bytes',0) for p in plans), plans=plans))
        db.execute('VACUUM (ANALYZE) orders')
    save(OUT / f'{n}_{variant}_writes.json', results)
    return dict(write_ms=median(r['execution_ms'] for r in results), wal_bytes=median(r['wal_bytes'] for r in results))


def main():
    OUT.mkdir(parents=True)
    name = 'retailops_qa_perf_' + key()[:12]
    archive = '/tmp/' + name + '.dump'
    user = CFG['POSTGRES_USER']
    def cli(*args): return compose('exec', '-T', 'db', *args)
    results, writes = [], []
    try:
        cli('pg_dump','-U',user,'-d','retailops_qa','--schema-only','-Fc','-f',archive)
        cli('createdb','-U',user,name)
        cli('pg_restore','-U',user,'-d',name,'--exit-on-error',archive)
        with connect(name) as db:
            db.execute("SET TIME ZONE 'Asia/Shanghai'")
            db.execute("INSERT INTO users(email,password_hash,display_name,role) SELECT 'index-round2-'||i||'@retailops.com','synthetic-not-login','SQL样本','CONSUMER' FROM generate_series(1,100) i")
            db.execute("INSERT INTO stores(name,city,address) SELECT 'SQL样本店-'||i,'QA城市','QA地址' FROM generate_series(1,10) i")
            # 与原 P04 相同的分布；仅合成订单表记录，不代表完整交易。
            for first,n in ((1,10_000),(10_001,100_000)):
                db.execute("""INSERT INTO orders(user_id,store_id,order_source,status,gross_cents,payable_cents,created_at,paid_at)
                    SELECT 1+i%%100,1+(i/100)%%10,'ONLINE',CASE WHEN i%%10=0 THEN 'PENDING_PAYMENT' WHEN i%%3=0 THEN 'COMPLETED' ELSE 'PAID' END,
                    1000+(i%%20)*50,1000+(i%%20)*50,timestamptz '2024-01-01 00:00:00+08'+(i%%365)*interval '1 day',
                    CASE WHEN i%%10<>0 THEN timestamptz '2024-01-01 00:00:00+08'+(i%%365)*interval '1 day'+interval '12 hours' END
                    FROM generate_series(%s::integer,%s::integer) i""", (first,n))
                for variant, ddl in CANDIDATES.items():
                    db.execute('VACUUM (ANALYZE) orders')
                    if ddl: db.execute(ddl)
                    index_bytes = db.execute('SELECT pg_indexes_size(\'orders\') AS bytes').fetchone()['bytes']
                    for store in (0, 1):
                        for days in (1,30,90):
                            for mode in ('force_custom_plan','force_generic_plan'):
                                results.append(measure(db,n,days,store,mode,variant))
                    writes.append(dict(scale=n,variant=variant,index_bytes=index_bytes,**write_cost(db,n,variant)))
                    if ddl: db.execute('DROP INDEX ' + ddl.split()[2])
                    print(f'P05 {n} {variant}: read truth PASS, write measurements saved',flush=True)
                    save(OUT/'summary.json',dict(reads=results,writes=writes))
            for r in results:
                baseline=next(b for b in results if b['variant']=='baseline' and all(b[k]==r[k] for k in ('scale','days','store','mode')))
                r['change_percent']=(r['median_ms']/baseline['median_ms']-1)*100 if baseline['median_ms'] else None
            save(OUT/'summary.json',dict(reads=results,writes=writes))
            print(f'P05 results: {OUT}',flush=True)
    finally:
        cli('dropdb','-U',user,'--if-exists',name)
        cli('rm','-f',archive)


if __name__ == '__main__':
    main()
