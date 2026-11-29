-- 第12.3阶段：在 DBeaver 中连接 retailops，执行以下只读目录查询。
-- 无 INSERT / UPDATE / DELETE / DDL；不读取业务行。public 为项目默认 schema。
-- 1. 迁移版本（预期 20261115_0001）。
SELECT version_num FROM public.alembic_version;

-- 2. 业务表对照：missing / unexpected 应为空；alembic_version 不计入业务表。
WITH expected(name) AS (VALUES
    ('users'),
    ('stores'),
    ('employees'),
    ('products'),
    ('store_products'),
    ('bundles'),
    ('bundle_items'),
    ('inventory'),
    ('coupon_templates'),
    ('member_accounts'),
    ('orders'),
    ('order_items'),
    ('order_item_components'),
    ('payments'),
    ('user_coupons'),
    ('inventory_ledger'),
    ('points_ledger'),
    ('idempotency_requests'),
    ('audit_logs'),
    ('agent_runs'),
    ('agent_tool_calls'),
    ('price_recommendations'),
    ('store_price_changes')
), actual AS (
    SELECT c.relname::text AS name FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relkind IN ('r','p') AND c.relname <> 'alembic_version'
)
SELECT 'missing' AS difference, name FROM (SELECT name FROM expected EXCEPT SELECT name FROM actual) d
UNION ALL
SELECT 'unexpected', name FROM (SELECT name FROM actual EXCEPT SELECT name FROM expected) d;

-- 3. 字段结构（类型、长度、空值、默认值及 identity）。
SELECT c.relname AS table_name,a.attnum AS ordinal,a.attname AS column_name,
       format_type(a.atttypid,a.atttypmod) AS data_type, NOT a.attnotnull AS nullable,
       pg_get_expr(d.adbin,d.adrelid) AS column_default,
       CASE a.attidentity WHEN 'd' THEN 'BY DEFAULT' WHEN 'a' THEN 'ALWAYS' ELSE NULL END AS identity_mode
FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
WHERE n.nspname='public' AND c.relkind IN ('r','p') AND c.relname<>'alembic_version'
  AND a.attnum>0 AND NOT a.attisdropped
ORDER BY c.relname,a.attnum;

-- 4. 完整物理约束；CHECK 文本可能被 PostgreSQL 自动规范化。
SELECT c.relname AS table_name,k.conname AS constraint_name,k.contype,
       pg_get_constraintdef(k.oid,true) AS definition,k.convalidated,k.condeferrable,k.condeferred
FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relname<>'alembic_version' AND k.contype IN ('p','u','f','c','n')
ORDER BY c.relname,k.contype,k.conname;

-- 5. 实际索引（含主键/唯一约束自动创建的索引及显式索引）。
SELECT t.relname AS table_name,i.relname AS index_name,x.indisprimary,x.indisunique,x.indisvalid,
       pg_get_indexdef(i.oid) AS definition
FROM pg_index x JOIN pg_class t ON t.oid=x.indrelid JOIN pg_class i ON i.oid=x.indexrelid
JOIN pg_namespace n ON n.oid=t.relnamespace
WHERE n.nspname='public' AND t.relname<>'alembic_version'
ORDER BY t.relname,i.relname;

-- 6. 数量汇总：PG18 的 NOT NULL 可单独列入 pg_constraint，故单独按类型计数。
SELECT k.contype,count(*) FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relname<>'alembic_version' AND k.contype IN ('p','u','f','c','n')
GROUP BY k.contype ORDER BY k.contype;
