# RetailOps · 数据库关系模型与完整性分析

源码基准：[迁移文件](https://github.com/2802571705/retail-ops-platform/blob/e2f12a520b7dbd55bd43de346f976fc3e913d317/backend/alembic/versions/20261115_0001_initial_schema.py)；commit `e2f12a520b7dbd55bd43de346f976fc3e913d317`，revision `20261115_0001`。本文件与 `DATA_DICTIONARY.md` 采用同一 DDL 提取结果。实际本机目录尚未读取；通过所附只读 SQL 核对。

## 1. 设计范围和图例

数据库采用 PostgreSQL 18，默认 public。23 张业务表均由同一个初始迁移定义；Alembic 的版本管理表不属于业务实体。MCP、LangGraph 是应用组件，不另造数据库实体。

| 模块 | 本模块业务表 | 主要数据职责 |
|---|---|---|
| 组织与账号 | users、stores、employees（3） | 身份、门店、员工及登录绑定 |
| 商品、套餐与库存 | products、store_products、bundles、bundle_items、inventory、inventory_ledger（6） | 品牌 SKU、门店价、套餐组成、余额及出入库 |
| 订单、支付与幂等 | orders、order_items、order_item_components、payments、idempotency_requests（5） | 交易主从、历史快照、成功支付及请求去重 |
| 会员积分与优惠券 | member_accounts、points_ledger、coupon_templates、user_coupons（4） | 品牌级积分、优惠券发放和核销 |
| Agent、调价与审计 | agent_runs、agent_tool_calls、price_recommendations、store_price_changes、audit_logs（5） | 执行证据、人工审批、价格历史和审计 |

全局图显示全部23个实体和39条物理外键（包含4组复合外键）；模块图以彩色完整实体表示本模块表、灰色实体表示被引用的其他模块表，每张模块图显示本模块子表的全部外键。SVG 是矢量文件，DOT 与 Mermaid 是可编辑源文件。图中 PK 为主键，FK 为外键参与字段，UK 为参与 UNIQUE（复合键不能拆成各字段独立唯一）。问号表示可空。箭头由子表指向被引用父表，数字依次为子端、父端基数；例如 `0..N : 1` 表示每个父行可关联零或多条子记录，而每个子行恰关联一条父记录。Mermaid 用乌鸦脚，实线标识外键参与子表主键（例如 bundle_items），虚线为非标识关系。

图只显示真实外键，不绘制假想的 `audit_logs.target_id` 或 `idempotency_requests.resource_id` 外键。完整的字段、类型、默认值、可空性、主外键与约束见数据字典。

## 2. 物理关系及基数（39 组外键）

以下子端表示一个父行可以有几个子行；父端表示一个子行可以引用几个父行。可空性和 UNIQUE 决定物理基数，并非应用一定允许所有可行组合。

| 子表 | 外键列 | 父表 / 引用列 | 子端 | 父端 |
|---|---|---|---|---|
| `employees` | `store_id` | `stores(id)` | 0..N | 1 |
| `employees` | `user_id` | `users(id)` | 0..1 | 0..1 |
| `store_products` | `store_id` | `stores(id)` | 0..N | 1 |
| `store_products` | `product_id` | `products(id)` | 0..N | 1 |
| `bundles` | `store_id` | `stores(id)` | 0..N | 1 |
| `bundle_items` | `bundle_id` | `bundles(id)` | 0..N | 1 |
| `bundle_items` | `product_id` | `products(id)` | 0..N | 1 |
| `inventory` | `store_id, product_id` | `store_products(store_id, product_id)` | 0..1 | 1 |
| `coupon_templates` | `store_id` | `stores(id)` | 0..N | 0..1 |
| `member_accounts` | `user_id` | `users(id)` | 0..1 | 1 |
| `orders` | `user_id` | `users(id)` | 0..N | 1 |
| `orders` | `store_id` | `stores(id)` | 0..N | 1 |
| `orders` | `employee_id` | `employees(id)` | 0..N | 0..1 |
| `orders` | `user_coupon_id` | `user_coupons(id)` | 0..N | 0..1 |
| `order_items` | `order_id` | `orders(id)` | 0..N | 1 |
| `order_items` | `product_id` | `products(id)` | 0..N | 0..1 |
| `order_items` | `bundle_id` | `bundles(id)` | 0..N | 0..1 |
| `order_item_components` | `order_item_id` | `order_items(id)` | 0..N | 1 |
| `order_item_components` | `product_id` | `products(id)` | 0..N | 1 |
| `payments` | `order_id` | `orders(id)` | 0..1 | 1 |
| `user_coupons` | `user_id` | `users(id)` | 0..N | 1 |
| `user_coupons` | `template_id` | `coupon_templates(id)` | 0..N | 1 |
| `user_coupons` | `redeemed_order_id` | `orders(id)` | 0..1 | 0..1 |
| `inventory_ledger` | `order_id` | `orders(id)` | 0..N | 0..1 |
| `inventory_ledger` | `operator_id` | `users(id)` | 0..N | 0..1 |
| `inventory_ledger` | `store_id, product_id` | `inventory(store_id, product_id)` | 0..N | 1 |
| `points_ledger` | `account_id` | `member_accounts(id)` | 0..N | 1 |
| `points_ledger` | `order_id` | `orders(id)` | 0..N | 0..1 |
| `points_ledger` | `operator_id` | `users(id)` | 0..N | 0..1 |
| `idempotency_requests` | `actor_id` | `users(id)` | 0..N | 1 |
| `audit_logs` | `actor_id` | `users(id)` | 0..N | 0..1 |
| `agent_runs` | `operator_id` | `users(id)` | 0..N | 1 |
| `agent_tool_calls` | `run_id` | `agent_runs(id)` | 0..N | 1 |
| `price_recommendations` | `agent_run_id` | `agent_runs(id)` | 0..N | 0..1 |
| `price_recommendations` | `reviewed_by` | `users(id)` | 0..N | 0..1 |
| `price_recommendations` | `store_id, product_id` | `store_products(store_id, product_id)` | 0..N | 1 |
| `store_price_changes` | `recommendation_id` | `price_recommendations(id)` | 0..1 | 0..1 |
| `store_price_changes` | `operator_id` | `users(id)` | 0..N | 1 |
| `store_price_changes` | `store_id, product_id` | `store_products(store_id, product_id)` | 0..N | 1 |

### 2.1 关键建模决策

- **门店与商品是多对多**：store_products 以 `(store_id, product_id)` 唯一约束解开 M:N；各门店独立售价、估算成本、价格区间和版本。inventory 引用这组复合候选键，物理关系是门店商品 1 对 0..1 库存，不是 `inventory.store_id` 与 `product_id` 分别连接两个父表。库存流水再引用库存的同一复合键。调价建议、价格历史同样引用门店商品复合键。
- **套餐与商品是多对多**：bundle_items 以 `(bundle_id, product_id)` 为复合主键，quantity 属于该组合。订单明细中 PRODUCT 与 BUNDLE 二选一，CHECK 强制其中一个引用为空；订单商品消耗快照包括单品和套餐展开后的实际消耗，不能用当前套餐组成回算历史库存。
- **订单及支付**：一条支付记录仅属于一个订单，`payments.order_id` 非空且唯一，使每订单最多一条成功支付记录；不能据此推断每个订单必有支付（待支付和取消订单没有支付）。订单与订单明细的非空 FK 只约束子记录存在对应父记录，至少一条明细由应用创建过程保证。
- **优惠券双向引用**：`orders.user_coupon_id` 是选券引用、可空且不唯一；同一券在支付前可能被多个待支付订单选择。`user_coupons.redeemed_order_id` 可空且唯一，是实际核销关系，物理上每个订单最多被一张券核销。两条 FK 不是相同关系，DDL 不自动保证双向一致；支付事务必须校验券状态和归属，并在同一事务完成核销。
- **账号关联**：employees.user_id 可空且唯一（员工可没有登录账号；一个非空账号最多绑定一名员工）；member_accounts.user_id 非空且唯一（用户至多一个品牌级积分账户）。DB 不强制用户角色与员工/会员关系匹配。
- **调价建议与历史**：一条建议可源于一个 Agent run，也可直接来自规则（agent_run_id 可空）；批准后 recommendation_id 非空且唯一使一条建议最多对应一条价格变更。手工调价不关联建议。不能把推荐候选视为已经生效价格。

## 3. 完整性约束：数据库与应用分工

实体完整性由 23 个 PK 保证；参照完整性由 39 个 FK 保证；域完整性由字段类型、NOT NULL、DEFAULT 和 68 条 CHECK 保证。12 个额外 UNIQUE 对业务键去重；不存在显式 ON DELETE CASCADE，默认 NO ACTION。NOT NULL 是独立非空约束，PG18 可在 pg_constraint 中以 n 类型表示，不混入 CHECK 数量。

| 业务不变量 | 迁移层实际保证 | 仍依赖应用/事务的部分 |
|---|---|---|
| 不超卖 | inventory.available_qty >= 0；库存复合键唯一 | 支付以库存足量为 WHERE 条件原子 UPDATE；并发扣减、流水同事务提交 |
| 订单金额 | gross = coupon_discount + points_discount + payable；points_discount = points_used；金额非负 | 订单总额等于订单行金额之和、折扣与券模板一致、支付金额等于应付金额 |
| 订单状态 | 状态枚举；PAID/COMPLETED 必有 paid_at；渠道与 employee_id 空值匹配 | 状态迁移顺序、员工与门店一致；支付与取消通过锁同一订单行互斥 |
| 历史订单快照 | order_items 单价、版本、行金额、类型约束；组件组合唯一 | 下单时读取对应门店版本并复制名称、单价、组成，支付按快照扣减 |
| 支付去重 | payments.order_id 唯一；request_key 唯一 | 订单锁、幂等请求 payload_hash 核对、支付结果重放 |
| 会员积分 | 账户余额非负、流水前后余额非负、balance_after = balance_before + delta | 积分赚取与抵扣、流水链连续、账户余额与全部流水一致 |
| 优惠券 | 模板范围/时间检查；核销状态与 redeemed_order_id、redeemed_at 空值一致；核销订单唯一 | 归属、时间、适用门店、满减门槛、双向关联一致性、并发核销 |
| 套餐组成 | bundle_items PK 及 quantity > 0 | 套餐非空、组件须在该门店有效上架；订单门店与套餐一致 |
| 价格 | 上下限、非负、版本正值；价格历史 old != new、new_version = old_version + 1 | 审批时锁定 SKU、校验版本及重新计算经营规则；审批成功与售价/历史同事务更新 |
| Agent 审计 | run_id FK，状态枚举，JSONB 数据类型 | 白名单、总部权限、只读事务、调用结果、人工确认入库、审核权限 |
| 幂等与审计目标 | actor/scope/request_key 唯一；actor FK | resource_id 与 target_id 多态逻辑引用，DB 不约束其具体业务目标表 |

源码证据（同一提交）：
- [orders.py](https://github.com/2802571705/retail-ops-platform/blob/e2f12a520b7dbd55bd43de346f976fc3e913d317/backend/app/api/orders.py)：建单快照、订单行锁、原子扣减、支付提交与回滚（约 163–231、302–411 行）。
- [admin_catalog.py](https://github.com/2802571705/retail-ops-platform/blob/e2f12a520b7dbd55bd43de346f976fc3e913d317/backend/app/api/admin_catalog.py)：门店商品价格版本检查及库存变更（约 133–157、271 行起）。
- [agent.py](https://github.com/2802571705/retail-ops-platform/blob/e2f12a520b7dbd55bd43de346f976fc3e913d317/backend/app/api/agent.py)：调价建议、锁定及审核冲突 STALE、确认补货（约 329–402、504–515 行）。
- [mcp_server.py](https://github.com/2802571705/retail-ops-platform/blob/e2f12a520b7dbd55bd43de346f976fc3e913d317/backend/app/api/mcp_server.py)：只读事务、总部权限检查和 MCP_TOOL_READ 审计（约 44–53 行）。

## 4. 索引设计与查询路径

### 4.1 显式索引（迁移中实际定义）

以下为索引定义及设计用途；索引可用性与是否被规划器选择取决于数据规模、选择性、谓词与排序，不能把设计用途当作实测提速结论。未指定 USING 时 PostgreSQL 默认 B-tree。

| 索引 | 表 | 键顺序 / 过滤谓词 | 查询用途 |
|---|---|---|---|
| `ix_orders_user_created` | `orders` | `user_id, created_at DESC` | 按用户查历史订单并按时间倒序 |
| `ix_orders_store_status_paid` | `orders` | `store_id, status, paid_at DESC` | 门店、订单状态及支付时间过滤/经营分析 |
| `ix_orders_employee_paid` | `orders` | `employee_id, paid_at DESC`；WHERE `employee_id IS NOT NULL` | 柜台员工支付时间统计；排除空员工 |
| `ix_order_items_order` | `order_items` | `order_id` | 按订单查询订单行 |
| `ix_user_coupons_user_status` | `user_coupons` | `user_id, status` | 按用户和券状态筛选 |
| `ix_inventory_ledger_store_time` | `inventory_ledger` | `store_id, created_at DESC` | 门店库存流水按时间查询 |
| `ix_points_ledger_account_time` | `points_ledger` | `account_id, created_at DESC` | 积分账户流水按时间查询 |
| `ix_agent_tool_calls_run_time` | `agent_tool_calls` | `run_id, created_at DESC` | 运行下工具调用按时间查询 |
| `ix_price_rec_sku_status_time` | `price_recommendations` | `store_id, product_id, status, created_at DESC` | 门店 SKU、建议状态及生成时间过滤 |
| `ix_price_changes_sku_time` | `store_price_changes` | `store_id, product_id, changed_at DESC` | 门店 SKU 调价历史及冷却期检查 |

### 4.2 约束索引

PostgreSQL 为每个 PRIMARY KEY 和 UNIQUE 自动建立唯一索引。迁移定义有 23 个主键索引、12 个额外 UNIQUE 索引，加上 10 个显式业务索引，**按迁移推导共 45 个业务索引**（不计 alembic_version、TOAST 或本机手工增加的索引）。外键不会自动创建子表索引；复合外键的父表已有相应候选键索引。

| 数据表 | 主键索引键 | 额外 UNIQUE 索引键 |
|---|---|---|
| `users` | `id` | `email` |
| `stores` | `id` | — |
| `employees` | `id` | `user_id` |
| `products` | `id` | `sku` |
| `store_products` | `id` | `store_id, product_id` |
| `bundles` | `id` | — |
| `bundle_items` | `bundle_id, product_id` | — |
| `inventory` | `id` | `store_id, product_id` |
| `coupon_templates` | `id` | — |
| `member_accounts` | `id` | `user_id` |
| `orders` | `id` | — |
| `order_items` | `id` | — |
| `order_item_components` | `id` | `order_item_id, product_id` |
| `payments` | `id` | `order_id`；`request_key` |
| `user_coupons` | `id` | `redeemed_order_id` |
| `inventory_ledger` | `id` | — |
| `points_ledger` | `id` | — |
| `idempotency_requests` | `id` | `actor_id, scope, request_key` |
| `audit_logs` | `id` | — |
| `agent_runs` | `id` | — |
| `agent_tool_calls` | `id` | — |
| `price_recommendations` | `id` | — |
| `store_price_changes` | `id` | `recommendation_id` |

### 4.3 已验证的索引优化边界

第10阶段实测候选覆盖索引只在独立验收库建立；在203行订单的小样本上，索引建立前后执行计划仍为 Seq Scan，趋势接口 P95 从25.631 ms变为31.716 ms，因此无充分证据认定索引提速。本次不将该索引写进正式迁移。上述10个显式索引来自仓库实际迁移，不把候选索引计入。数据变大后是否需要新增索引，以真实查询、EXPLAIN (ANALYZE, BUFFERS)、更新开销和业务访问模式判断。

## 5. 第三范式与有意冗余

### 5.1 判定原则

1NF 要求关系属性在选定数据模型中取单值，不以重复列或未拆分的订单行表示多值关系。2NF 要求非主属性完全依赖每一个候选键，不仅依赖复合键的一部分。3NF 要求对每个非平凡函数依赖 X→A，X 是超键或 A 是主属性。候选键必须能唯一且非空地标识行；nullable UNIQUE 不直接作为关系理论的候选键。代理主键 id 并不能自动证明 3NF，必须结合业务函数依赖分析。

本分析以已知业务语义与迁移中可推导的函数依赖为依据，不能仅靠 DDL 证明所有潜在业务依赖。JSONB 是 PostgreSQL 的单值结构化类型，用于证据/审计快照，未将关系核心键藏入 JSON；若按纯关系模型要求 JSON 内部每个属性也原子化，需再考虑其内部规范化，本文不宣称这些 JSON 内部结构满足 3NF。

### 5.2 逐表分析（23 张）

| 表 | 候选键（DDL 可确认） | 主要依赖/范式判断 |
|---|---|---|
| `users` | `(id)`；`(email)` | id、email 分别决定账号属性；角色是单值枚举，未发现非键传递依赖。 |
| `stores` | `(id)` | id 决定门店名称、城市、地址、状态；不假设名称或城市唯一。 |
| `employees` | `(id)` | id 决定归属及员工属性；user_id 为可空唯一绑定，不是严格候选键；未复制门店地址。 |
| `products` | `(id)`；`(sku)` | id、sku 决定商品主数据；未假设类别决定商品其他属性。 |
| `store_products` | `(id)`；`(store_id, product_id)` | id 或 (store_id, product_id) 决定门店特定售价/成本/区间/版本；价格不是由 product_id 单独决定；无已知复合键部分依赖。 |
| `bundles` | `(id)` | id 决定门店套餐及其售价版本；组成独立存放。 |
| `bundle_items` | `(bundle_id, product_id)` | (bundle_id, product_id)→quantity；数量属于组合关系，无部分依赖。 |
| `inventory` | `(id)`；`(store_id, product_id)` | id 或 (store_id, product_id) 决定库存余额、更新时间；余额为跨表可核对的物化状态，不单凭此认定表内违反3NF。 |
| `coupon_templates` | `(id)` | id 决定模板范围、门店、门槛、折扣及时间；不复制门店属性。 |
| `member_accounts` | `(id)`；`(user_id)` | id 或 user_id 决定余额、更新时间；余额是跨流水物化状态，非独立的表内非键依赖。 |
| `orders` | `(id)` | id 决定订单事实；points_used→points_discount_cents，且折扣与应付满足金额恒等式，存在非键函数依赖，严格3NF不成立；有意保留结算快照。 |
| `order_items` | `(id)` | id 决定订单行事实；(quantity, unit_price_cents)→line_total_cents，严格3NF不成立；名称及售价为下单时快照，不由当前商品ID决定。 |
| `order_item_components` | `(id)`；`(order_item_id, product_id)` | id 或 (order_item_id, product_id) 决定该行该SKU消耗量；不依赖当前套餐配方。 |
| `payments` | `(id)`；`(order_id)`；`(request_key)` | id、order_id、request_key 均可唯一定位支付；除成功状态常量外未见额外非键依赖；严格形式下固定 SUCCEEDED 可视为 ∅→status，保留状态用于语义表达。 |
| `user_coupons` | `(id)` | id 决定持券归属、模板、核销状态及时间；redeemed_order_id 为可空唯一，非严格候选键。 |
| `inventory_ledger` | `(id)` | id 决定每次库存事件；库存复合键引用外部余额而不复制商品属性。 |
| `points_ledger` | `(id)` | id 决定积分事件；(balance_before, delta_points)→balance_after，严格3NF不成立；保留前后余额审计证据。 |
| `idempotency_requests` | `(id)`；`(actor_id, scope, request_key)` | id 或 (actor_id, scope, request_key) 决定请求摘要、结果及状态；不假定单独 request_key 全局唯一。 |
| `audit_logs` | `(id)` | id 决定审计事件；多态目标及 detail JSONB 是历史上下文，JSON 内部不作严格3NF断言。 |
| `agent_runs` | `(id)` | id 决定问题、状态及回答；执行状态约束与函数依赖应区分。 |
| `agent_tool_calls` | `(id)` | id 决定一次工具调用；run_id 非唯一，args/result JSONB 为输入输出快照。 |
| `price_recommendations` | `(id)` | id 决定建议、基线版本、证据和审核状态；历史基线不由当前门店 SKU 单独决定；JSONB 内部不作严格3NF断言。 |
| `store_price_changes` | `(id)` | id 决定价格事件；old_version→new_version（固定 +1）为非键依赖，且来源条件决定建议引用是否为空；严格3NF不成立，保留完整版本审计。recommendation_id 可空唯一。 |

### 5.3 设计取舍与异常控制

核心主数据、关联表、流水和审计事件拆分避免常见的插入、删除、更新异常：修改品牌商品名称无需同步所有门店；新增门店商品不影响品牌定义；一个套餐修改不会覆盖历史订单组成。仅凭当前商品或套餐标识不能决定历史名称和价格，因此订单快照是不同时间语义的事实，而不是简单复制当前主数据。

订单应付、行金额、积分前后余额和版本前后值存在明确的冗余。理论上可去掉可导出列（例如以视图计算 line_total_cents），但现有系统需要稳定的历史结算、审计和读取效率，故保留这些列，并用 CHECK 或事务约束冗余一致性。库存余额与积分余额属于跨关系物化状态，依赖事务维护及流水对账；这与关系内部函数依赖是不同问题。若未来优化，应先保留全部业务语义与实测验收，再考虑变更，本阶段不改 DDL。

**课程报告可采用的结论：** 本系统的核心主数据及关联关系按第三范式组织，在已知业务依赖下避免大部分重复存储；对交易金额、积分余额快照和变价版本等审计事实实施受控反规范化。不能声称所有23张物理表严格满足第三范式；具体例外及其一致性机制如上。

## 6. 本机数据库只读核对与证据边界

从仓库读取迁移代码与连接你本机数据库是两件事。本次实际读取了 GitHub 的迁移及核心业务源码，但没有访问 Windows 上运行的 PostgreSQL。迁移源码基准已经确定；若曾用 DBeaver 手工执行 DDL、创建额外索引或修改约束，本机可能出现结构漂移。

在 DBeaver 的 `retailops` 数据库中打开 `schema_catalog_readonly.sql`（连接宿主机 127.0.0.1:5433，使用已有凭据），执行整份脚本，查看迁移版本、表对照、字段、约束及索引。另执行 `schema_columns_compare.sql`，列出字段名称、类型、可空性、identity 与迁移基准差异，正常应返回空结果。字段默认值、CHECK 表达式、FK、索引的精确目录定义由第一份 SQL 输出，PostgreSQL 自动规范化表达式文本时应按语义核对。无需重跑 Alembic、seed、容器重建或修改数据库。

源码预期：23表、176字段、23 PK、12 UNIQUE、39 FK、68 CHECK、10显式索引、45业务索引（不计系统对象）。所有目录查询只读取 PostgreSQL 系统目录和 Alembic 版本，不读取用户邮箱、交易记录、密钥等业务数据。若需最终数据库实物证据，将目录结果导出即可。
