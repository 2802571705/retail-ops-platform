"""QA.1A：真实 HTTP 接口与独立 PostgreSQL 测试数据夹具。"""
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
import pytest
from dotenv import dotenv_values
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = 'QaTestOnly_2026!'


def key():
    return uuid4().hex


def email():
    return f'qa-{key()}@retailops.com'


def expect(response, status, code=None):
    # 失败信息记录请求号和错误码，不输出密码或登录令牌。
    try:
        body = response.json()
    except ValueError:
        pytest.fail(f'HTTP {response.status_code}：响应不是 JSON')
    error = body.get('error') or {}
    assert response.status_code == status, (
        f'预期 {status}，实际 {response.status_code}，'
        f'错误码={error.get("code")}，请求号={body.get("request_id")}'
    )
    assert body['request_id'] == response.headers['X-Request-ID']
    if code:
        assert error['code'] == code
    if status < 400:
        assert body['error'] is None
    else:
        assert body['data'] is None
    return body['data']


def auth(token, idem=None):
    headers = {'Authorization': f'Bearer {token}'}
    if idem:
        headers['Idempotency-Key'] = idem
    return headers


@pytest.fixture(scope='session')
def client():
    # 固定测试端口，不读取日常业务 URL，也不使用系统代理。
    with httpx.Client(base_url='http://127.0.0.1:5174/api', timeout=30,
                      trust_env=False) as session:
        yield session


@pytest.fixture
def db():
    # 只读 QA 配置；连接和测试数据写入均限定为独立数据库。
    cfg = dotenv_values(ROOT / '.env.qa')
    if cfg.get('POSTGRES_DB') != 'retailops_qa' or cfg.get('POSTGRES_PORT') != '5434':
        pytest.fail('请按说明配置独立 .env.qa，数据库 retailops_qa，端口 5434')
    with psycopg.connect(host='127.0.0.1', port=5434, dbname='retailops_qa',
                         user=cfg['POSTGRES_USER'], password=cfg['POSTGRES_PASSWORD'],
                         autocommit=True, row_factory=dict_row) as conn:
        assert conn.execute('SELECT current_database() AS name').fetchone()['name'] == 'retailops_qa'
        yield conn


@pytest.fixture
def user(client, db):
    # 每个业务用例创建独立消费者，避免受前一个用例的积分和订单影响。
    address = email()
    data = expect(client.post('/auth/register', json={
        'email': address, 'password': PASSWORD, 'display_name': 'QA消费者'}), 201)
    assert db.execute('SELECT id FROM users WHERE email=%s', (address,)).fetchone()['id'] == data['id']
    session = expect(client.post('/auth/login', json={
        'email': address, 'password': PASSWORD}), 200)
    return {**data, 'token': session['access_token']}


@pytest.fixture
def make_product(db, client):
    def create(price=1500, stock=200):
        # 使用受控 SQL 夹具创建初始事实，不通过待验证的交易逻辑生成期望值。
        # 此处不是在测试门店管理 API，真实建单与支付仍走 HTTP。
        suffix = key()[:12]
        with db.transaction():
            store = db.execute("""INSERT INTO stores(name,city,address)
                VALUES(%s,'QA城市','QA地址') RETURNING id""", (f'QA门店-{suffix}',)).fetchone()['id']
            product = db.execute("""INSERT INTO products(sku,name,category)
                VALUES(%s,'QA商品','测试饮品') RETURNING id""", (f'QA-{suffix}',)).fetchone()['id']
            db.execute("""INSERT INTO store_products(store_id,product_id,price_cents,
                estimated_cost_cents,min_price_cents,max_price_cents)
                VALUES(%s,%s,%s,0,0,3000)""", (store, product, price))
            db.execute("INSERT INTO inventory(store_id,product_id,available_qty) VALUES(%s,%s,%s)",
                       (store, product, stock))
        catalog = expect(client.get(f'/stores/{store}/catalog'), 200)
        item = next(p for p in catalog if p['product_id'] == product)
        assert item['price_cents'] == price and item['available_qty'] == stock
        return {'store': store, 'product': product, 'price': price,
                'version': item['price_version'], 'stock': stock}
    return create


def order_body(product, quantity=1, coupon=None, points=0):
    return {'store_id': product['store'], 'items': [{
        'item_type': 'PRODUCT', 'product_id': product['product'], 'quantity': quantity,
        'expected_price_version': product['version']}],
        'user_coupon_id': coupon, 'points_used': points}


def inventory(db, product):
    return db.execute('SELECT available_qty FROM inventory WHERE store_id=%s AND product_id=%s',
                      (product['store'], product['product'])).fetchone()['available_qty']


def balance(db, uid):
    return db.execute('SELECT points_balance FROM member_accounts WHERE user_id=%s',
                      (uid,)).fetchone()['points_balance']


def count_orders(db, uid):
    return db.execute('SELECT count(*) AS n FROM orders WHERE user_id=%s', (uid,)).fetchone()['n']


def order_facts(db, oid):
    # 独立查询每张事实表，避免多表连接造成流水金额重复累计。
    order = db.execute('SELECT * FROM orders WHERE id=%s', (oid,)).fetchone()
    payments = db.execute('SELECT amount_cents,status FROM payments WHERE order_id=%s', (oid,)).fetchall()
    stocks = db.execute('SELECT product_id,delta_qty,reason FROM inventory_ledger WHERE order_id=%s', (oid,)).fetchall()
    points = db.execute('''SELECT delta_points,reason,balance_before,balance_after
                          FROM points_ledger WHERE order_id=%s ORDER BY id''', (oid,)).fetchall()
    return order, payments, stocks, points
