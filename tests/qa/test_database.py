"""QA.1C：PostgreSQL 数据库约束及独立新库迁移。"""
import json
from collections import Counter
from urllib.parse import quote

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from psycopg import sql
from psycopg.rows import dict_row

from conftest import ROOT, email, key


@pytest.fixture
def ddl_data(db):
    # 所有用于直接验证 DDL 的记录都在同一个外层事务中创建，结束后回滚。
    def add(statement, params=()):
        return db.execute(statement, params).fetchone()['id']

    with db.transaction(force_rollback=True):
        u = add("INSERT INTO users(email,password_hash,display_name,role) VALUES(%s,'QA-only','QA约束','CONSUMER') RETURNING id", (email(),))
        s = add("INSERT INTO stores(name,city,address) VALUES('QA约束门店','QA城市','QA地址') RETURNING id")
        s2 = add("INSERT INTO stores(name,city,address) VALUES('QA未挂接门店','QA城市','QA地址') RETURNING id")
        p = add("INSERT INTO products(sku,name,category) VALUES(%s,'QA商品','饮品') RETURNING id", (f'QA-{key()}',))
        db.execute('INSERT INTO store_products(store_id,product_id,price_cents,min_price_cents,max_price_cents) VALUES(%s,%s,1500,0,3000)', (s,p))
        db.execute('INSERT INTO inventory(store_id,product_id,available_qty) VALUES(%s,%s,5)', (s,p))
        e = add("INSERT INTO employees(store_id,name) VALUES(%s,'QA员工') RETURNING id", (s,))
        b = add("INSERT INTO bundles(store_id,name,price_cents) VALUES(%s,'QA套餐',2000) RETURNING id", (s,))
        db.execute('INSERT INTO bundle_items(bundle_id,product_id,quantity) VALUES(%s,%s,2)', (b,p))
        t = add("""INSERT INTO coupon_templates(name,scope,store_id,min_spend_cents,discount_cents,starts_at,ends_at)
            VALUES('QA券','STORE',%s,0,200,now()-interval '1 day',now()+interval '1 day') RETURNING id""", (s,))
        c = add('INSERT INTO user_coupons(user_id,template_id) VALUES(%s,%s) RETURNING id', (u,t))
        a = add('INSERT INTO member_accounts(user_id) VALUES(%s) RETURNING id', (u,))
        o = add("INSERT INTO orders(user_id,store_id,order_source,gross_cents,payable_cents) VALUES(%s,%s,'ONLINE',1500,1500) RETURNING id", (u,s))
        i = add("""INSERT INTO order_items(order_id,item_type,product_id,item_name_snapshot,price_version_snapshot,quantity,unit_price_cents,line_total_cents)
            VALUES(%s,'PRODUCT',%s,'QA商品',1,1,1500,1500) RETURNING id""", (o,p))
        db.execute('INSERT INTO order_item_components(order_item_id,product_id,quantity) VALUES(%s,%s,1)', (i,p))
        db.execute("INSERT INTO payments(order_id,amount_cents,status,request_key) VALUES(%s,1500,'SUCCEEDED',%s)", (o,key()))
        k = key()
        db.execute("INSERT INTO idempotency_requests(actor_id,scope,request_key,payload_hash,status) VALUES(%s,'qa:ddl',%s,'hash','IN_PROGRESS')", (u,k))
        r = add("INSERT INTO agent_runs(operator_id,question,status) VALUES(%s,'QA约束','RUNNING') RETURNING id", (u,))
        yield dict(u=u,s=s,s2=s2,p=p,e=e,b=b,t=t,c=c,a=a,o=o,i=i,k=k,r=r,new_key=key(),new_email=email())


# 每条 SQL 只改变目标约束相关事实；外层夹具提供有效的引用对象。
CASES = [
    ('users-unique','23505',"INSERT INTO users(email,password_hash,display_name,role) SELECT email,'QA-only','QA重复','CONSUMER' FROM users WHERE id=%(u)s"),
    ('users-role','23514',"INSERT INTO users(email,password_hash,display_name,role) VALUES(%(new_email)s,'QA-only','QA角色','UNKNOWN')"),
    ('stores-pk','23505',"INSERT INTO stores(id,name,city,address) VALUES(%(s)s,'QA重复','QA城市','QA地址')"),
    ('stores-status','23514',"UPDATE stores SET status='UNKNOWN' WHERE id=%(s)s"),
    ('employees-fk','23503',"INSERT INTO employees(store_id,name) VALUES(-1,'QA不存在门店')"),
    ('products-unique','23505',"INSERT INTO products(sku,name,category) SELECT sku,'QA重复','饮品' FROM products WHERE id=%(p)s"),
    ('store_products-pair','23505','INSERT INTO store_products(store_id,product_id,price_cents,min_price_cents,max_price_cents) VALUES(%(s)s,%(p)s,1500,0,3000)'),
    ('store_products-price-range','23514','UPDATE store_products SET price_cents=3001 WHERE store_id=%(s)s AND product_id=%(p)s'),
    ('store_products-version','23514','UPDATE store_products SET price_version=0 WHERE store_id=%(s)s AND product_id=%(p)s'),
    ('bundles-price','23514','UPDATE bundles SET price_cents=-1 WHERE id=%(b)s'),
    ('bundle_items-pk','23505','INSERT INTO bundle_items(bundle_id,product_id,quantity) VALUES(%(b)s,%(p)s,1)'),
    ('inventory-negative','23514','UPDATE inventory SET available_qty=-1 WHERE store_id=%(s)s AND product_id=%(p)s'),
    ('inventory-composite-fk','23503','INSERT INTO inventory(store_id,product_id,available_qty) VALUES(%(s2)s,%(p)s,0)'),
    ('inventory-unique','23505','INSERT INTO inventory(store_id,product_id,available_qty) VALUES(%(s)s,%(p)s,0)'),
    ('coupon_templates-scope','23514',"UPDATE coupon_templates SET scope='GLOBAL' WHERE id=%(t)s"),
    ('coupon_templates-time','23514','UPDATE coupon_templates SET ends_at=starts_at WHERE id=%(t)s'),
    ('member_accounts-negative','23514','UPDATE member_accounts SET points_balance=-1 WHERE id=%(a)s'),
    ('member_accounts-unique','23505','INSERT INTO member_accounts(user_id) VALUES(%(u)s)'),
    ('orders-amount','23514','UPDATE orders SET payable_cents=1499 WHERE id=%(o)s'),
    ('orders-points','23514','UPDATE orders SET points_used=1 WHERE id=%(o)s'),
    ('orders-paid-time','23514',"UPDATE orders SET status='PAID' WHERE id=%(o)s"),
    ('orders-employee','23514',"UPDATE orders SET order_source='COUNTER' WHERE id=%(o)s"),
    ('orders-coupon-fk','23503','UPDATE orders SET user_coupon_id=-1 WHERE id=%(o)s'),
    ('order_items-total','23514','UPDATE order_items SET line_total_cents=1499 WHERE id=%(i)s'),
    ('order_items-type','23514','UPDATE order_items SET bundle_id=%(b)s WHERE id=%(i)s'),
    ('order_item_components-unique','23505','INSERT INTO order_item_components(order_item_id,product_id,quantity) VALUES(%(i)s,%(p)s,1)'),
    ('payments-order-unique','23505',"INSERT INTO payments(order_id,amount_cents,status,request_key) VALUES(%(o)s,1500,'SUCCEEDED',%(new_key)s)"),
    ('user_coupons-redemption','23514',"UPDATE user_coupons SET status='REDEEMED' WHERE id=%(c)s"),
    ('inventory_ledger-zero','23514',"INSERT INTO inventory_ledger(store_id,product_id,delta_qty,reason) VALUES(%(s)s,%(p)s,0,'ADJUSTMENT')"),
    ('inventory_ledger-composite-fk','23503',"INSERT INTO inventory_ledger(store_id,product_id,delta_qty,reason) VALUES(%(s2)s,%(p)s,1,'RESTOCK')"),
    ('points_ledger-equation','23514',"INSERT INTO points_ledger(account_id,delta_points,reason,balance_before,balance_after) VALUES(%(a)s,1,'ADJUST',0,2)"),
    ('idempotency_requests-unique','23505',"INSERT INTO idempotency_requests(actor_id,scope,request_key,payload_hash,status) VALUES(%(u)s,'qa:ddl',%(k)s,'hash','IN_PROGRESS')"),
    ('audit_logs-actor-fk','23503',"INSERT INTO audit_logs(actor_id,action,target_type) VALUES(-1,'QA','QA')"),
    ('agent_runs-status','23514',"UPDATE agent_runs SET status='UNKNOWN' WHERE id=%(r)s"),
    ('agent_tool_calls-duration','23514',"INSERT INTO agent_tool_calls(run_id,tool_name,duration_ms,status) VALUES(%(r)s,'QA',-1,'SUCCEEDED')"),
    ('price_recommendations-composite-fk','23503',"""INSERT INTO price_recommendations(store_id,product_id,direction,baseline_price_cents,baseline_price_version,suggested_price_cents,reason)
        VALUES(%(s2)s,%(p)s,'PRICE_INCREASE',1500,1,1575,'QA')"""),
    ('store_price_changes-version','23514',"""INSERT INTO store_price_changes(store_id,product_id,source,old_price_cents,new_price_cents,old_version,new_version,operator_id,reason)
        VALUES(%(s)s,%(p)s,'MANUAL',1500,1575,1,3,%(u)s,'QA')"""),
    ('store_price_changes-source','23514',"""INSERT INTO store_price_changes(store_id,product_id,source,old_price_cents,new_price_cents,old_version,new_version,operator_id,reason)
        VALUES(%(s)s,%(p)s,'RECOMMENDATION',1500,1575,1,2,%(u)s,'QA')"""),
]


@pytest.mark.parametrize('name,state,statement', CASES, ids=[c[0] for c in CASES])
def test_D01_database_constraints(db, ddl_data, name, state, statement, record_property):
    # 内层事务是保存点，SQLSTATE 必须与目标约束一致，而不是任意异常都算通过。
    with pytest.raises(psycopg.IntegrityError) as failure:
        with db.transaction():
            db.execute(statement, ddl_data if '%(' in statement else None)
    assert failure.value.sqlstate == state
    assert failure.value.diag.constraint_name
    record_property('sqlstate', failure.value.sqlstate)
    record_property('constraint', failure.value.diag.constraint_name)


def schema_snapshot(conn):
    # PG18 将 NOT NULL 也记入 pg_constraint；本次仅统计传统四类约束。
    tables = conn.execute("""SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename""").fetchall()
    columns = conn.execute("""SELECT c.relname AS table_name,a.attname AS column_name,
        pg_catalog.format_type(a.atttypid,a.atttypmod) AS data_type,
        NOT a.attnotnull AS nullable,a.attidentity::text AS identity,
        pg_get_expr(d.adbin,d.adrelid) AS default_expr
        FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        LEFT JOIN pg_attrdef d ON d.adrelid=c.oid AND d.adnum=a.attnum
        WHERE n.nspname='public' AND c.relkind='r' AND a.attnum>0 AND NOT a.attisdropped
        ORDER BY c.relname,a.attnum""").fetchall()
    constraints = conn.execute("""SELECT c.relname AS table_name,k.contype::text AS kind,k.conname,
        pg_get_constraintdef(k.oid) AS definition
        FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND k.contype IN ('p','f','u','c')
        ORDER BY c.relname,k.conname""").fetchall()
    indexes = conn.execute("""SELECT tablename,indexname,indexdef FROM pg_indexes
        WHERE schemaname='public' ORDER BY tablename,indexname""").fetchall()
    return {'tables':tables,'columns':columns,'constraints':constraints,'indexes':indexes}


def url_for(cfg, database):
    return ('postgresql+psycopg://' + quote(cfg['POSTGRES_USER'],safe='') + ':'
            + quote(cfg['POSTGRES_PASSWORD'],safe='') + '@127.0.0.1:5434/' + quote(database,safe=''))


def test_D02_migration(db, monkeypatch, record_property):
    # 新建一次性空库，不在已有 QA 库或日常库上运行迁移。
    cfg = dotenv_values(ROOT / '.env.qa')
    manifest = json.loads((ROOT / 'docs/database/schema_manifest.json').read_text(encoding='utf-8'))
    name = 'retailops_qa_migration_' + key()[:12]
    db.execute(sql.SQL('CREATE DATABASE {} TEMPLATE template0').format(sql.Identifier(name)))
    try:
        monkeypatch.setenv('DATABASE_URL',url_for(cfg,name))
        config = Config(str(ROOT / 'backend/alembic.ini'))
        command.upgrade(config,'head')
        with psycopg.connect(host='127.0.0.1',port=5434,dbname=name,user=cfg['POSTGRES_USER'],
                             password=cfg['POSTGRES_PASSWORD'],autocommit=True,row_factory=dict_row) as fresh:
            before = schema_snapshot(fresh)
            assert {t['tablename'] for t in before['tables']} == set(manifest['tables']) | {'alembic_version'}
            assert fresh.execute('SELECT version_num FROM alembic_version').fetchone()['version_num'] == manifest['source']['revision']
            expected = [(table,c['name'],c['type'].replace('varchar(','character varying(').replace('timestamptz','timestamp with time zone'),c['nullable'],'d' if c['identity'] else '')
                        for table,t in manifest['tables'].items() for c in t['columns']]
            actual = [(c['table_name'],c['column_name'],c['data_type'],c['nullable'],c['identity']) for c in before['columns'] if c['table_name']!='alembic_version']
            assert sorted(actual) == sorted(expected)
            counts = Counter(c['kind'] for c in before['constraints'] if c['table_name']!='alembic_version')
            assert counts == {'p':23,'f':39,'u':12,'c':68}
            assert sum(i['tablename']!='alembic_version' for i in before['indexes']) == 45
            assert {i['name'] for i in manifest['indexes']} <= {i['indexname'] for i in before['indexes']}
            # 比较新迁移库与当前 QA 库的定义，而不是比较业务数据或记录数。
            assert schema_snapshot(db) == before
            for table in manifest['tables']:
                assert fresh.execute(sql.SQL('SELECT count(*) AS n FROM {}').format(sql.Identifier(table))).fetchone()['n']==0
            command.upgrade(config,'head')
            assert schema_snapshot(fresh) == before
            assert fresh.execute('SELECT version_num FROM alembic_version').fetchone()['version_num'] == manifest['source']['revision']
            for table in manifest['tables']:
                assert fresh.execute(sql.SQL('SELECT count(*) AS n FROM {}').format(sql.Identifier(table))).fetchone()['n']==0
            record_property('revision',manifest['source']['revision'])
            record_property('business_tables',23)
            record_property('business_columns',len(actual))
            record_property('business_indexes',45)
    finally:
        # 仅删除本测例刚创建的随机命名空库，保留原有 QA 与业务数据卷。
        db.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(name)))
