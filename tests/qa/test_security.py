"""QA.2：合成身份、权限矩阵及敏感字段边界；仅访问独立 QA 环境。"""
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath
import subprocess

import jwt
import pytest
from dotenv import dotenv_values
from pwdlib import PasswordHash

from conftest import ROOT, PASSWORD, auth, balance, email, expect, inventory, key, order_body, order_facts
from test_business_api import (assert_unpaid, create_order, make_actor, marker_absent,
                               pay, read, write)
from test_concurrency import price_body, price_path, setting


def assert_no_credentials(response, *secrets):
    # 不在失败报告中回显令牌、密码或散列。
    text=response.text
    for secret in secrets:
        if secret and secret in text: pytest.fail('响应包含不应公开的合成凭证',pytrace=False)
    def visit(value):
        if isinstance(value,dict):
            for k,v in value.items():
                if k.lower() in {'password','password_hash','jwt_secret','api_key','access_token'}:
                    pytest.fail(f'受保护读取响应包含凭证字段 {k}',pytrace=False)
                visit(v)
        elif isinstance(value,list):
            for v in value: visit(v)
    visit(response.json())


@pytest.mark.parametrize('kind',['missing','expired','tampered','disabled','valid'])
def test_S01_jwt(client,db,user,kind):
    cfg=dotenv_values(ROOT/'.env.qa'); token=user['token']; headers={}
    if kind=='expired':
        token=jwt.encode({'sub':str(user['id']),'exp':datetime.now(timezone.utc)-timedelta(minutes=5)},cfg['JWT_SECRET'],algorithm='HS256')
    elif kind=='tampered':
        head,body,sig=token.split('.'); token=f'{head}.{body}.'+('A' if sig[0]!='A' else 'B')+sig[1:]
    elif kind=='disabled': db.execute("UPDATE users SET status='DISABLED' WHERE id=%s",(user['id'],))
    if kind!='missing': headers=auth(token)
    response=client.get('/auth/me',headers=headers); data=expect(response,200 if kind=='valid' else 401)
    if kind=='valid': assert data['id']==user['id'] and data['role']=='CONSUMER'
    assert_no_credentials(response,PASSWORD,user['token'],token,cfg['JWT_SECRET'])


def test_S02_order_object_access(client,db,user,make_actor,make_product):
    p=make_product(stock=3); other=make_actor()
    a=create_order(client,user,p)['id']; b=create_order(client,other,p)['id']
    assert read(client,user,f'/orders/{a}')['id']==a
    assert {r['id'] for r in read(client,user,'/orders')['items']}=={a}
    before=order_facts(db,b)
    read(client,user,f'/orders/{b}',403,'FORBIDDEN')
    for op in ('pay','cancel'):
        idem=key(); write(client,user,f'/orders/{b}/{op}',idem=idem,status=403,code='FORBIDDEN'); marker_absent(db,user,idem)
    assert order_facts(db,b)==before; assert_unpaid(db,b); assert inventory(db,p)==3
    assert balance(db,user['id'])==balance(db,other['id'])==0
    assert read(client,other,f'/orders/{b}')['id']==b


@pytest.fixture
def permission_facts(client,db,user,make_actor,make_product):
    a=make_product(stock=5); b=make_product(stock=5)
    m1=make_actor('STORE_ADMIN',a['store']); m2=make_actor('STORE_ADMIN',b['store']); h=make_actor('HQ_ADMIN')
    oa=create_order(client,user,a)['id']; ob=create_order(client,user,b)['id']; pay(client,user,ob)
    return a,b,m1,m2,h,oa,ob


@pytest.mark.parametrize('resource',['inventory','products','members','member_detail','coupon_templates','orders'])
def test_S03_cross_store_read(client,user,permission_facts,resource):
    a,b,m1,m2,h,oa,ob=permission_facts
    if resource=='orders': path=f'/orders/{ob}'
    elif resource=='member_detail': path=f'/admin/stores/{b["store"]}/members/{user["id"]}'
    elif resource=='coupon_templates': path=f'/admin/stores/{b["store"]}/coupon-templates'
    else: path=f'/admin/stores/{b["store"]}/{resource}'
    read(client,m1,path,403,'FORBIDDEN'); read(client,m2,path); read(client,h,path)
    if resource=='orders':
        assert {r['id'] for r in read(client,m1,'/orders')['items']}=={oa}
        assert {r['id'] for r in read(client,m2,'/orders')['items']}=={ob}


@pytest.mark.parametrize('resource',['stock','price','points','complete'])
def test_S03_cross_store_write(client,db,user,permission_facts,resource):
    a,b,m1,m2,h,oa,ob=permission_facts; store=b['store']
    if resource=='stock': method,path,body='POST',f'/admin/stores/{store}/stock-adjustments',{'product_id':b['product'],'delta_qty':1,'reason':'QA权限边界'}
    elif resource=='price': method,path,body='PATCH',price_path(b),price_body(b,1600)
    elif resource=='points': method,path,body='POST',f'/admin/stores/{store}/points-adjustments',{'user_id':user['id'],'delta_points':1,'reason':'QA权限边界'}
    else: method,path,body='POST',f'/orders/{ob}/complete',None
    before=(order_facts(db,ob),setting(db,b),inventory(db,b),balance(db,user['id']))
    idem=key(); write(client,m1,path,body,method=method,idem=idem,status=403,code='FORBIDDEN'); marker_absent(db,m1,idem)
    assert (order_facts(db,ob),setting(db,b),inventory(db,b),balance(db,user['id']))==before
    assert not db.execute('SELECT id FROM audit_logs WHERE actor_id=%s',(m1['id'],)).fetchall()


@pytest.mark.parametrize('role',['consumer','manager','hq'])
def test_S03_role_boundaries(client,db,user,permission_facts,role):
    a,b,m1,m2,h,oa,ob=permission_facts
    actor={'consumer':user,'manager':m1,'hq':h}[role]
    if role=='consumer':
        read(client,actor,'/hq/stores',403,'FORBIDDEN')
        read(client,actor,f'/admin/stores/{a["store"]}/products',403,'FORBIDDEN')
        write(client,actor,'/hq/stores',{'name':'QA越权门店','city':'QA','address':'QA'},status=403,code='FORBIDDEN')
        write(client,actor,f'/orders/{ob}/complete',status=403,code='FORBIDDEN')
    elif role=='manager':
        read(client,actor,'/hq/stores',403,'FORBIDDEN')
        assert read(client,actor,f'/orders/{oa}')['id']==oa
        for op in ('pay','cancel'): write(client,actor,f'/orders/{oa}/{op}',status=403,code='FORBIDDEN')
        # 员工解绑/停用不等同于用户停用，验证实际门店资源授权。
        db.execute("UPDATE employees SET status='INACTIVE' WHERE id=%s",(m1['employee'],))
        read(client,actor,f'/admin/stores/{a["store"]}/inventory',403,'FORBIDDEN')
    else:
        assert read(client,actor,f'/orders/{oa}')['id']==oa
        assert read(client,actor,f'/orders/{ob}')['id']==ob
        for op in ('pay','cancel'): write(client,actor,f'/orders/{oa}/{op}',status=403,code='FORBIDDEN')
    assert_unpaid(db,oa); assert inventory(db,a)==5 and inventory(db,b)==4


def test_S08_literal_filter_and_input(client,db,make_actor,make_product):
    h=make_actor('HQ_ADMIN'); p=make_product(); city="QA' OR '1'='1 --"+key()[:8]
    db.execute('UPDATE stores SET city=%s WHERE id=%s',(city,p['store']))
    rows=expect(client.get('/hq/stores',params={'city':city},headers=auth(h['token'])),200)
    assert rows['total']==1 and rows['items'][0]['id']==p['store'] and rows['items'][0]['city']==city
    rows=expect(client.get('/hq/stores',params={'city':city+'x'},headers=auth(h['token'])),200)
    assert rows['total']==0 and rows['items']==[]
    address=email(); payload={'email':address,'password':PASSWORD,'display_name':'<b>QA文本</b>'}
    data=expect(client.post('/auth/register',json=payload),201)
    assert data['display_name']==payload['display_name']
    assert db.execute('SELECT display_name FROM users WHERE id=%s',(data['id'],)).fetchone()['display_name']==payload['display_name']
    bad=client.post('/auth/register',json={**payload,'email':email(),'display_name':'长'*81})
    expect(bad,422); assert_no_credentials(bad,PASSWORD,h['token'])


def test_S08_repository_config():
    # 只检查已跟踪路径，不读取或打印真实 .env 内容；历史证据另作人工审阅。
    result=subprocess.run(['git','ls-files','-z'],cwd=ROOT,check=True,capture_output=True)
    paths=[p for p in result.stdout.decode('utf-8').split('\0') if p]
    templates={'.env.example','.env.deploy.example','.env.stage11.example'}
    forbidden=[p for p in paths if (PurePosixPath(p).name=='.env' or PurePosixPath(p).name.startswith('.env.')) and PurePosixPath(p).name not in templates]
    assert not forbidden, 'Git 跟踪了非模板环境文件：'+', '.join(forbidden)
    evidence=[p for p in paths if p.startswith('tests/results/') or p.endswith(('.log','.dump','.backup')) or PurePosixPath(p).name in {'summary.json','summary(1).json','requests.csv'}]
    print('需人工脱敏审阅的已跟踪历史证据路径：',evidence)
    # 被跟踪并不等于内容已泄密；未自动判断历史证据中的真实密钥。


def test_S09_registration_and_cost(client,db,make_product,make_actor):
    address=email(); payload={'email':address,'password':PASSWORD,'display_name':'QA权限属性','role':'HQ_ADMIN','status':'DISABLED'}
    result=client.post('/auth/register',json=payload); data=expect(result,201)
    row=db.execute('SELECT * FROM users WHERE id=%s',(data['id'],)).fetchone()
    assert data['role']==row['role']=='CONSUMER' and row['status']=='ACTIVE'
    if row['password_hash']==PASSWORD or not PasswordHash.recommended().verify(PASSWORD,row['password_hash']):
        pytest.fail('密码未按预期使用可验证散列保存',pytrace=False)
    assert_no_credentials(result,PASSWORD,row['password_hash'])
    session=expect(client.post('/auth/login',json={'email':address,'password':PASSWORD}),200)
    buyer={**session['user'],'token':session['access_token']}
    p=make_product(); m=make_actor('STORE_ADMIN',p['store']); h=make_actor('HQ_ADMIN')
    db.execute('UPDATE store_products SET estimated_cost_cents=137 WHERE store_id=%s AND product_id=%s',(p['store'],p['product']))
    path=f'/admin/stores/{p["store"]}/products'
    read(client,buyer,path,403,'FORBIDDEN')
    for actor,allowed in [(m,False),(h,True)]:
        response=client.get(path,headers=auth(actor['token'])); rows=expect(response,200)
        item=next(r for r in rows if r['product_id']==p['product'])
        assert ('estimated_cost_cents' in item)==allowed
        if allowed: assert item['estimated_cost_cents']==137
        assert_no_credentials(response,PASSWORD,row['password_hash'],actor['token'])
    public=expect(client.get(f'/stores/{p["store"]}/catalog'),200)
    assert all('estimated_cost_cents' not in r for r in public)
