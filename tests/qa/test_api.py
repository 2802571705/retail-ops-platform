"""按专项方案 F01、F02、F03、F05、F12 实施业务 API 与数据库对账。"""
import pytest

from conftest import (PASSWORD, auth, balance, count_orders, email, expect,
                      inventory, key, order_body, order_facts)


def test_F01_register_duplicate(client, db):
    address = email()
    payload = {'email': address, 'password': PASSWORD, 'display_name': 'QA注册'}
    data = expect(client.post('/auth/register', json=payload), 201)
    assert data['role'] == 'CONSUMER' and 'password_hash' not in data
    expect(client.post('/auth/register', json=payload), 409)
    expect(client.post('/auth/register', json={**payload, 'email': address.upper()}), 409)
    rows = db.execute('''SELECT u.id,u.role,m.points_balance FROM users u
                         JOIN member_accounts m ON m.user_id=u.id WHERE lower(u.email)=%s''',
                      (address,)).fetchall()
    assert rows == [{'id': data['id'], 'role': 'CONSUMER', 'points_balance': 0}]
    assert db.execute('SELECT count(*) AS n FROM users WHERE lower(email)=%s',
                      (address,)).fetchone()['n'] == 1


@pytest.mark.parametrize('length,status', [(7,422),(8,201),(9,201),(127,201),(128,201),(129,422)])
def test_F02_password_boundary(client, db, length, status):
    address = email()
    expect(client.post('/auth/register', json={'email': address,
           'password': 'a'*length, 'display_name': 'QA边界'}), status,
           'INVALID_INPUT' if status == 422 else None)
    assert db.execute('SELECT count(*) AS n FROM users WHERE email=%s',
                      (address,)).fetchone()['n'] == int(status == 201)
    assert db.execute('''SELECT count(*) AS n FROM member_accounts m JOIN users u
                         ON u.id=m.user_id WHERE u.email=%s''', (address,)).fetchone()['n'] == int(status == 201)


@pytest.mark.parametrize('length,status', [(0,422),(1,201),(80,201),(81,422)])
def test_F02_name_boundary(client, db, length, status):
    address = email()
    expect(client.post('/auth/register', json={'email': address,
           'password': PASSWORD, 'display_name': '测'*length}), status,
           'INVALID_INPUT' if status == 422 else None)
    assert db.execute('SELECT count(*) AS n FROM users WHERE email=%s',
                      (address,)).fetchone()['n'] == int(status == 201)
    assert db.execute('''SELECT count(*) AS n FROM member_accounts m JOIN users u
                         ON u.id=m.user_id WHERE u.email=%s''', (address,)).fetchone()['n'] == int(status == 201)


def test_F03_login_and_disabled(client, db, user):
    session = expect(client.post('/auth/login', json={'email':user['email'], 'password':PASSWORD}), 200)
    assert session['user']['role'] == 'CONSUMER' and session['access_token']
    me = expect(client.get('/auth/me', headers=auth(session['access_token'])), 200)
    assert me['id'] == user['id'] and 'password_hash' not in me and 'password_hash' not in session['user']
    expect(client.post('/auth/login', json={'email':user['email'], 'password':'wrong-password'}), 401)
    # 仅在 QA 库制造停用账号前置条件。
    db.execute("UPDATE users SET status='DISABLED' WHERE id=%s", (user['id'],))
    expect(client.post('/auth/login', json={'email':user['email'], 'password':PASSWORD}), 401)
    expect(client.get('/auth/me', headers=auth(session['access_token'])), 401)


@pytest.mark.parametrize('quantity,status', [(0,422),(1,201),(2,201),(99,201),(100,201),(101,422)])
def test_F05_order_quantity_boundary(client, db, user, make_product, quantity, status):
    product = make_product()
    idem = key()
    data = expect(client.post('/orders', headers=auth(user['token'], idem),
                             json=order_body(product, quantity)), status,
                  'INVALID_INPUT' if status == 422 else None)
    assert inventory(db, product) == product['stock']
    assert balance(db, user['id']) == 0
    assert count_orders(db, user['id']) == int(status == 201)
    marker = db.execute('SELECT status FROM idempotency_requests WHERE actor_id=%s AND request_key=%s',
                        (user['id'], idem)).fetchall()
    assert marker == ([{'status':'COMPLETED'}] if status == 201 else [])
    if status == 201:
        order, payments, stocks, points = order_facts(db, data['id'])
        assert order['status'] == 'PENDING_PAYMENT'
        assert order['gross_cents'] == order['payable_cents'] == 1500*quantity
        assert not payments and not stocks and not points
        assert data['items'][0]['components'] == [{'product_id':product['product'], 'quantity':quantity}]


def test_F12_pay_coupon_and_points(client, db, user, make_product):
    product = make_product(stock=3)
    uid = user['id']
    # 构造 15 积分及对应流水、有效 200 分门店券。所有初始数据只写入 QA 库。
    with db.transaction():
        account = db.execute('''UPDATE member_accounts SET points_balance=15
             WHERE user_id=%s RETURNING id''', (uid,)).fetchone()['id']
        db.execute("""INSERT INTO points_ledger(account_id,delta_points,reason,balance_before,balance_after)
                   VALUES(%s,15,'ADJUST',0,15)""", (account,))
        template = db.execute("""INSERT INTO coupon_templates(name,scope,store_id,min_spend_cents,
            discount_cents,starts_at,ends_at) VALUES('QA有效券','STORE',%s,1000,200,
            now()-interval '1 day',now()+interval '1 day') RETURNING id""", (product['store'],)).fetchone()['id']
        coupon = db.execute('INSERT INTO user_coupons(user_id,template_id) VALUES(%s,%s) RETURNING id',
                            (uid,template)).fetchone()['id']
    order = expect(client.post('/orders', headers=auth(user['token'], key()),
                               json=order_body(product, coupon=coupon, points=15)), 201)
    oid = order['id']
    before, p, s, pt = order_facts(db, oid)
    assert before['status'] == 'PENDING_PAYMENT' and not p and not s and not pt
    assert inventory(db, product) == 3 and balance(db, uid) == 15
    assert db.execute('SELECT status FROM user_coupons WHERE id=%s',(coupon,)).fetchone()['status'] == 'AVAILABLE'
    assert (order['gross_cents'],order['coupon_discount_cents'],order['points_discount_cents'],order['payable_cents']) == (1500,200,15,1285)
    paid = expect(client.post(f'/orders/{oid}/pay', headers=auth(user['token'], key())), 200)
    assert paid['status'] == 'PAID'
    fact, payments, stocks, points = order_facts(db, oid)
    assert fact['status'] == 'PAID' and fact['paid_at'] is not None
    assert fact['payable_cents'] == 1285 and fact['points_used'] == 15
    assert payments == [{'amount_cents':1285,'status':'SUCCEEDED'}]
    assert stocks == [{'product_id':product['product'],'delta_qty':-1,'reason':'SALE'}]
    assert points == [dict(delta_points=-15,reason='REDEEM',balance_before=15,balance_after=0),
                      dict(delta_points=12,reason='EARN',balance_before=0,balance_after=12)]
    assert inventory(db, product) == 2 and balance(db, uid) == 12
    c = db.execute('SELECT status,redeemed_order_id,redeemed_at FROM user_coupons WHERE id=%s',(coupon,)).fetchone()
    assert c['status'] == 'REDEEMED' and c['redeemed_order_id'] == oid and c['redeemed_at'] is not None


@pytest.mark.parametrize('price,earned', [(0,0),(99,0),(100,1),(101,1)])
def test_F12_reward_boundary(client, db, user, make_product, price, earned):
    product = make_product(price=price, stock=2)
    order = expect(client.post('/orders',headers=auth(user['token'],key()),json=order_body(product)),201)
    expect(client.post(f'/orders/{order["id"]}/pay',headers=auth(user['token'],key())),200)
    fact, payments, stocks, points = order_facts(db,order['id'])
    assert fact['status'] == 'PAID' and fact['payable_cents'] == price
    assert payments == [{'amount_cents':price,'status':'SUCCEEDED'}]
    assert stocks == [{'product_id':product['product'],'delta_qty':-1,'reason':'SALE'}]
    assert inventory(db,product) == 1 and balance(db,user['id']) == earned
    assert points == ([dict(delta_points=earned,reason='EARN',balance_before=0,balance_after=earned)] if earned else [])
