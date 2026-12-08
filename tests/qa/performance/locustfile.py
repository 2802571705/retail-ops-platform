"""真实 HTTP 混合负载；每个虚拟用户独享消费者账号。"""
import json
import os
from collections import Counter, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from locust import HttpUser, between, events, task

DATA = json.loads(os.environ['QA_PERF_DATA'])
ACCOUNTS = deque(DATA['accounts'])
COUNTS = Counter()
CREATED = set()
PAID = set()


@events.test_stop.add_listener
def record(environment, **kwargs):
    Path(DATA['evidence']).write_text(json.dumps({'outcomes': dict(COUNTS), 'created_ids': sorted(CREATED),
                                                 'paid_ids': sorted(PAID)}, ensure_ascii=False), encoding='utf-8')


class RetailUser(HttpUser):
    host = 'http://127.0.0.1:5174'
    wait_time = between(0.2, 0.8)

    def on_start(self):
        self.account = ACCOUNTS.popleft()
        self.client.trust_env = False
        self.headers = {'Authorization': 'Bearer ' + self.account['token']}

    def on_stop(self):
        ACCOUNTS.append(self.account)

    def call(self, method, path, name, status, headers=None, **kwargs):
        with self.client.request(method, '/api' + path, name=name, headers=headers, timeout=30,
                                 catch_response=True, **kwargs) as r:
            try:
                body = r.json()
                if not isinstance(body, dict):
                    raise ValueError('非对象响应')
            except (ValueError, TypeError):
                body = {}
            error = body.get('error') or {}
            code = error.get('code', 'UNKNOWN') if isinstance(error, dict) else 'UNKNOWN'
            if r.status_code == status and body.get('error') is None and body.get('data') is not None and body.get('request_id') and body['request_id'] == r.headers.get('X-Request-ID'):
                COUNTS[f'{name}|success'] += 1
                r.success()
                return body['data']
            # 业务拒绝和系统/协议错误分别记录，均不冒充成功请求。
            kind = 'business_reject' if r.status_code in (400, 401, 403, 404, 409, 422, 429) and code != 'UNKNOWN' else 'system_error'
            COUNTS[f'{name}|{kind}'] += 1
            r.failure(f'{kind}: HTTP {r.status_code} {code}')
            return None

    @task(5)
    def catalog(self):
        self.call('GET', f'/stores/{DATA["store"]}/catalog', '目录', 200)

    @task(2)
    def purchase(self):
        headers = {**self.headers, 'Idempotency-Key': uuid4().hex}
        body = {'store_id': DATA['store'], 'items': [{'item_type': 'PRODUCT', 'product_id': DATA['product'],
                'quantity': 1, 'expected_price_version': 1}], 'user_coupon_id': None, 'points_used': 0}
        order = self.call('POST', '/orders', '建单', 201, headers=headers, json=body)
        if order is None:
            return
        oid = order['id']
        CREATED.add(oid)
        result = self.call('POST', f'/orders/{oid}/pay', '支付', 200,
                           headers={**self.headers, 'Idempotency-Key': uuid4().hex})
        if result is not None:
            PAID.add(oid)

    @task(1)
    def analytics(self):
        today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
        self.call('GET', '/hq/analytics/sales', '总部销售查询', 200,
                  headers={'Authorization': 'Bearer ' + DATA['hq_token']},
                  params={'store_id': DATA['store'], 'date_from': DATA['date_from'], 'date_to': today})
