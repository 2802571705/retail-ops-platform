# 关系模式一览

源码基准：[迁移文件](https://github.com/2802571705/retail-ops-platform/blob/e2f12a520b7dbd55bd43de346f976fc3e913d317/backend/alembic/versions/20261115_0001_initial_schema.py)；commit `e2f12a520b7dbd55bd43de346f976fc3e913d317`，revision `20261115_0001`。本文件与 `DATA_DICTIONARY.md` 采用同一 DDL 提取结果。实际本机目录尚未读取；通过所附只读 SQL 核对。

PK 为主键，UK 为额外唯一约束，FK 为物理外键；详细列属性与约束见数据字典。

### users

`users(id, email, password_hash, display_name, role, status, created_at)`

PK: `(id)`。 UK: `(email)`。


### stores

`stores(id, name, city, address, status, created_at)`

PK: `(id)`。


### employees

`employees(id, store_id, user_id, name, status)`

PK: `(id)`。 UK: `(user_id)`。

- FK `(store_id) → stores(id)`
- FK `(user_id) → users(id)`

### products

`products(id, sku, name, category, unit, status)`

PK: `(id)`。 UK: `(sku)`。


### store_products

`store_products(id, store_id, product_id, price_cents, estimated_cost_cents, min_price_cents, max_price_cents, price_version, last_price_changed_at, is_active)`

PK: `(id)`。 UK: `(store_id, product_id)`。

- FK `(store_id) → stores(id)`
- FK `(product_id) → products(id)`

### bundles

`bundles(id, store_id, name, price_cents, price_version, is_active)`

PK: `(id)`。

- FK `(store_id) → stores(id)`

### bundle_items

`bundle_items(bundle_id, product_id, quantity)`

PK: `(bundle_id, product_id)`。

- FK `(bundle_id) → bundles(id)`
- FK `(product_id) → products(id)`

### inventory

`inventory(id, store_id, product_id, available_qty, updated_at)`

PK: `(id)`。 UK: `(store_id, product_id)`。

- FK `(store_id, product_id) → store_products(store_id, product_id)`

### coupon_templates

`coupon_templates(id, name, scope, store_id, min_spend_cents, discount_cents, starts_at, ends_at, active)`

PK: `(id)`。

- FK `(store_id) → stores(id)`

### member_accounts

`member_accounts(id, user_id, points_balance, updated_at)`

PK: `(id)`。 UK: `(user_id)`。

- FK `(user_id) → users(id)`

### orders

`orders(id, user_id, store_id, employee_id, order_source, status, gross_cents, coupon_discount_cents, points_used, points_discount_cents, payable_cents, user_coupon_id, created_at, paid_at)`

PK: `(id)`。

- FK `(user_id) → users(id)`
- FK `(store_id) → stores(id)`
- FK `(employee_id) → employees(id)`
- FK `(user_coupon_id) → user_coupons(id)`

### order_items

`order_items(id, order_id, item_type, product_id, bundle_id, item_name_snapshot, price_version_snapshot, quantity, unit_price_cents, line_total_cents)`

PK: `(id)`。

- FK `(order_id) → orders(id)`
- FK `(product_id) → products(id)`
- FK `(bundle_id) → bundles(id)`

### order_item_components

`order_item_components(id, order_item_id, product_id, quantity)`

PK: `(id)`。 UK: `(order_item_id, product_id)`。

- FK `(order_item_id) → order_items(id)`
- FK `(product_id) → products(id)`

### payments

`payments(id, order_id, amount_cents, status, request_key, paid_at)`

PK: `(id)`。 UK: `(order_id)`；`(request_key)`。

- FK `(order_id) → orders(id)`

### user_coupons

`user_coupons(id, user_id, template_id, status, redeemed_order_id, issued_at, redeemed_at)`

PK: `(id)`。 UK: `(redeemed_order_id)`。

- FK `(user_id) → users(id)`
- FK `(template_id) → coupon_templates(id)`
- FK `(redeemed_order_id) → orders(id)`

### inventory_ledger

`inventory_ledger(id, store_id, product_id, delta_qty, reason, order_id, operator_id, created_at)`

PK: `(id)`。

- FK `(order_id) → orders(id)`
- FK `(operator_id) → users(id)`
- FK `(store_id, product_id) → inventory(store_id, product_id)`

### points_ledger

`points_ledger(id, account_id, order_id, delta_points, reason, balance_before, balance_after, operator_id, created_at)`

PK: `(id)`。

- FK `(account_id) → member_accounts(id)`
- FK `(order_id) → orders(id)`
- FK `(operator_id) → users(id)`

### idempotency_requests

`idempotency_requests(id, actor_id, scope, request_key, payload_hash, resource_id, status, created_at)`

PK: `(id)`。 UK: `(actor_id, scope, request_key)`。

- FK `(actor_id) → users(id)`

### audit_logs

`audit_logs(id, actor_id, action, target_type, target_id, detail, created_at)`

PK: `(id)`。

- FK `(actor_id) → users(id)`

### agent_runs

`agent_runs(id, operator_id, question, status, answer, error_code, created_at, finished_at)`

PK: `(id)`。

- FK `(operator_id) → users(id)`

### agent_tool_calls

`agent_tool_calls(id, run_id, tool_name, args, result, duration_ms, status, created_at)`

PK: `(id)`。

- FK `(run_id) → agent_runs(id)`

### price_recommendations

`price_recommendations(id, store_id, product_id, agent_run_id, direction, baseline_price_cents, baseline_price_version, suggested_price_cents, metrics_snapshot, reason, status, created_at, reviewed_by, reviewed_at)`

PK: `(id)`。

- FK `(agent_run_id) → agent_runs(id)`
- FK `(reviewed_by) → users(id)`
- FK `(store_id, product_id) → store_products(store_id, product_id)`

### store_price_changes

`store_price_changes(id, store_id, product_id, source, recommendation_id, old_price_cents, new_price_cents, old_version, new_version, operator_id, reason, changed_at)`

PK: `(id)`。 UK: `(recommendation_id)`。

- FK `(recommendation_id) → price_recommendations(id)`
- FK `(operator_id) → users(id)`
- FK `(store_id, product_id) → store_products(store_id, product_id)`

