# RetailOps PostgreSQL 事务一致性与性能分析

> 第12.5阶段 · 数据库系统实践技术报告素材 · 2026年11月29日整理  
> 源码基准：`904b42aaefbf1b02a4b8a089bd0625022f7bf397`（GitHub main）  
> 验收证据：2026年11月27日第10阶段两轮正式业务接口验收；不是本阶段新跑的 Docker 性能测试。

## 摘要

RetailOps 采用 PostgreSQL 18 关系数据库，通过订单行锁、带库存下界的原子更新、优惠券及积分账户行锁、幂等唯一键与单事务提交，保证订单结算涉及的多表数据一致。第10阶段最终验收 C01—C05 全部通过：100个独立订单竞争1件库存时仅1笔支付成功，竞争50件库存时恰好50笔支付成功，两场景均无超卖；提交阶段故障能够完整回滚，支付与取消互斥，同键并发建单及支付未产生重复业务副作用。[E1–E2]

首次验收的主要性能瓶颈出现在 SQLAlchemy 连接池，而非库存算法。C02 首轮虽然数据库事实正确，但40个请求发生连接池超时。引入异步准入 `Semaphore(12)` 后，C02 系统异常率从40%降至0%，P50从31.232 s降至1.004 s，P95从31.550 s降至1.408 s（降幅95.54%）。该结论限于两轮同类型本机验收，不代表最终容器环境的最大吞吐能力。[E1–E3]

针对跨门店销售趋势查询，在独立验收库中增加部分覆盖索引后，两份 `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` 均显示 `Seq Scan → Sort → Aggregate`，执行成本和主要缓冲区指标不变，实际接口 P95 也没有一致改善。因此保留原索引设计，不将候选索引纳入正式迁移。[E2、E4–E5]

## 1. 证据来源与方法

### 1.1 运行环境

| 项目 | 首轮 | 修复后 |
|---|---|---|
| 验收库 | `retailops_accept_20261127_145937_c84a84` | `retailops_accept_20261127_162154_637017` |
| 操作系统 | Windows 11 | Windows 11 |
| CPU | 16逻辑处理器 | 16逻辑处理器 |
| Python | 3.13.6 | 3.13.6 |
| PostgreSQL | 18.7 | 18.7 |
| 隔离级别 | READ COMMITTED | READ COMMITTED |
| PostgreSQL max_connections | 100 | 100 |
| Uvicorn worker | 1 | 1 |
| C01/C02 提交并发数 | 100 | 100 |
| 应用连接池 | 5+10，等待上限30 s（日志确认） | 5+10，等待上限30 s |
| 异步数据库访问准入 | 无本次新增准入机制 | Semaphore(12) |
| 完整验收 | 未完成，止于C02 | 完成，C01—C05均通过 |

验收脚本 `[S1]` 在本机 PostgreSQL 创建独立数据库，执行正式 Alembic 迁移与初始化，启动实际 FastAPI `app.main:app`（默认8001端口，非日常业务8000端口）。100个独立消费者账户使用同一门店的同一商品（茉莉奶绿，1500分/件）建单，随后通过线程池及屏障同步发起支付请求。库存准备通过实际门店库存调整接口执行。独立账户避免所有成功订单额外串行于同一积分钱包；订单事先创建，支付竞争阶段不包含建单耗时。

脚本在请求结束后读取 PostgreSQL 实际订单、支付记录、库存流水、积分流水和优惠券核销记录，而非仅通过HTTP返回码判断事务正确性。第12.5阶段重新解析历史记录及日志、复算汇总、核对当前源码；未启动服务、未重新运行验收、未访问或修改本机数据库。

### 1.2 指标定义

- P50、P95：对对应 case 内**全部**HTTP请求耗时按升序排列，使用 nearest-rank（`ceil(n*p)`）取分位数，包含成功、409及500响应；计时从发起 HTTP 请求至读取响应结束，不等于数据库SQL耗时。10次采样的P95是该组最大值，不能视为稳定尾部估计。
- 系统异常率：传输失败（status=0）或HTTP状态码≥500的请求数/总请求数；`OUT_OF_STOCK`、`ORDER_STATE_CONFLICT`、`IDEMPOTENCY_CONFLICT`属于预期业务拒绝，不等于系统故障。C03的500为故意注入的提交异常，不能计作正常负载系统异常。
- 库存正确性：对给定测试订单，已支付笔数等于成功支付记录数，售出SKU数量与销售库存流水相符，最终库存=初始库存−实际成功消耗数量。每组案例前重新准备库存，不能把各组库存余额直接相加。
- `pg_stat_activity`：约0.1 s轮询，统计验收数据库连接（不含监控查询自身的PID）及其中 `state='active'` 的连接数；是离散采样峰值，不是连续高水位或 SQLAlchemy checkout 数量。

## 2. PostgreSQL 事务一致性设计

### 2.1 事务边界与状态机

线上下单 `POST /orders` 与柜台下单 `POST /stores/{store_id}/counter-orders` 共用 `create_business_order()`，在权限检查、幂等声明、价格版本校验和优惠/积分计算后，创建订单、订单明细及商品消耗快照，并提交一次。建单不扣库存、不核销券、不扣积分；支付接口 `POST /orders/{order_id}/pay` 才执行资源变更。[S2]

订单允许的主要状态迁移如下：

```mermaid
stateDiagram-v2
    [*] --> PENDING_PAYMENT: 创建订单
    PENDING_PAYMENT --> PAID: 支付事务成功
    PENDING_PAYMENT --> CANCELLED: 取消事务成功
    PAID --> COMPLETED: 门店履约完成
```

取消只允许待支付订单，已支付或已完成订单不得再次支付或取消；同键合法重放只返回当前业务对象。履约 `complete_order()` 通过门店权限、订单行锁和幂等校验从 PAID 转为 COMPLETED，不再次扣减库存。[S2、S8]

下单时商品/套餐配置采用共享行锁读取，核验 `expected_price_version`，保存 `item_name_snapshot`、`unit_price_cents`、`price_version_snapshot` 和 `order_item_components.quantity`。单品也生成组成快照；套餐的实际SKU消耗量为套餐内每种商品的数量乘以购买套餐数量。支付依据快照金额和消耗明细，而非重新以当前售价结算；仍重新检查门店营业和商品上架状态、优惠券及积分有效性。这样既保护历史价格，又不将下单视为库存预留。

### 2.2 ACID 与数据约束

| 属性 | 实际实现 | 证据/边界 |
|---|---|---|
| 原子性 Atomicity | 库存余额、销售流水、优惠券核销、钱包余额、积分流水、支付记录、订单状态和支付幂等记录在同一 `Session` 中提交；异常 `rollback()` | C03提交故障完整快照相等 |
| 一致性 Consistency | PK/FK/UNIQUE/CHECK 配合应用状态机和对账；金额以整数分保存 | C01/C02/C05逐订单对账，100个积分账户余额与流水对账 |
| 隔离性 Isolation | READ COMMITTED + UPDATE行锁 + SELECT FOR UPDATE + 唯一索引冲突处理 | C01/C02/C04/C05；未验证所有可串行化异常 |
| 持久性 Durability | PostgreSQL已提交事务持久化机制；部署沿用数据卷 | C01—C05读取已提交事实；没有进行断电、WAL恢复或灾难恢复性能试验 |

关键DDL约束（迁移源码 `[S4]`，下列为摘录）：

```sql
-- 库存：同一门店商品一条余额，且库存非负
UNIQUE (store_id, product_id)
CHECK (available_qty >= 0)
-- 支付：一个订单最多存在一条支付记录，支付请求键唯一
UNIQUE (order_id)
UNIQUE (request_key)
-- 订单：金额平衡及积分抵扣等式
CHECK (gross_cents = coupon_discount_cents + points_discount_cents + payable_cents)
CHECK (points_discount_cents = points_used)
-- 积分流水：变动前后余额必须匹配
CHECK (balance_after = balance_before + delta_points)
-- 幂等：同操作者、业务作用域、请求键组合唯一
UNIQUE (actor_id, scope, request_key)
```

以上是不同数据表的约束摘录，并非可直接执行的DDL脚本。优惠券表还有 `redeemed_order_id UNIQUE` 及核销状态/时间的检查约束；库存及其流水使用门店商品复合外键。数据库约束是最后一道数据完整性保障，但不能替代订单跨表汇总、合法状态转换和业务权限校验。例如金额等式并不能单独保证支付金额等于订单应付金额；需应用在同一事务内创建正确支付记录。

### 2.3 READ COMMITTED 与显式行锁

实测环境为 READ COMMITTED。PostgreSQL通过MVCC提供语句级已提交快照；在该隔离级别，后续语句可能见到新的已提交版本，不能简单认为整个事务始终读取同一快照。[P1] RetailOps不把业务正确性寄托在普通SELECT的检查结果上，而使用明确的写入条件与行级锁。

| 并发资源 | 执行路径 | 控制方法 |
|---|---|---|
| 同一订单 | `lock_order()`（orders.py L301–306） | `SELECT ... FOR UPDATE`；支付/取消使用同一锁 |
| 同一库存SKU | `pay_order()`（L334–351） | 带库存下界的原子UPDATE；按商品ID排序执行 |
| 用户优惠券 | `coupon_discount(..., locked=True)`（L134–148、L353–360） | 锁定用户券、共享锁读取模板；再检查归属、状态、有效期、门槛、门店和折扣 |
| 积分钱包 | `pay_order()`（L361–380） | `SELECT ... FOR UPDATE`；核验余额、记账及更新余额 |
| 请求幂等 | `claim_key()`（L51–73） | 唯一约束+`INSERT ... ON CONFLICT DO NOTHING RETURNING` |

按商品ID排序处理库存可降低多SKU事务逆序获取行锁的死锁风险，但不等于证明系统不存在死锁。无需把全部事务提升为 SERIALIZABLE；当前使用的局部互斥和原子谓词足以覆盖所验证的具体业务不变量。尚未验证所有跨模块锁顺序、同一账户多订单争用、不同套餐组合竞争等组合场景。[S2、P1–P2]

## 3. C01/C02：并发库存竞争与超卖分析

### 3.1 原子条件更新

支付代码对每个SKU执行以下等价SQL，并检查受影响行数（实际为SQLAlchemy `update(Inventory)`）：

```sql
UPDATE inventory
SET available_qty = available_qty - :qty,
    updated_at = now()
WHERE store_id = :store_id
  AND product_id = :product_id
  AND available_qty >= :qty;
```

```python
# 受影响行数不是1时拒绝本次支付，外层异常处理回滚整个事务
if result.rowcount != 1:
    fail("OUT_OF_STOCK", "库存不足", product_id=product_id)
```

以上Python摘录缩短了原始错误文案，逻辑未变。两个不同订单可以同时进入支付，但更新同一库存行时由 PostgreSQL 串行处理冲突写入。在 READ COMMITTED 下，等待前一更新提交的后续UPDATE会对新版本重新判断WHERE条件；若库存不足，更新影响0行，业务返回409并回滚。[S2、P1] 这避免了先SELECT剩余量、再按旧值直接覆盖库存的竞态。若一个订单涉及多个SKU且某一个扣减失败，之前的SKU扣减和流水也会被回滚。

初始库存为Q、每个订单消耗1件、无其他库存写入且有足够合格订单时，单笔成功提交使库存减少1，任何合法扣减都不能让库存小于0。因此成功笔数最多为Q；实测最终库存为0且订单及流水完全对应，说明两种竞争场景实际达到Q笔成功。

### 3.2 实测数据：优化前后均对账

| 轮次/场景 | 初始库存 | 支付请求 | HTTP 200 | 409库存不足 | HTTP 500 | PAID | PENDING | 剩余库存 | 超卖 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 首轮 C01 | 1 | 100 | 1 | 99 | 0 | 1 | 99 | 0 | 0 |
| 首轮 C02 | 50 | 100 | 50 | 10 | 40 | 50 | 50 | 0 | 0 |
| 修复后 C01 | 1 | 100 | 1 | 99 | 0 | 1 | 99 | 0 | 0 |
| 修复后 C02 | 50 | 100 | 50 | 50 | 0 | 50 | 50 | 0 | 0 |

![C02响应结果分布](figures/01_c02_outcomes.svg)

图1 C02请求响应分布。数据源：E1、E2；每轮100个请求，柱内为请求数。

| 场景（修复后） | 支付记录数 | 支付总额（分） | 销售库存流水数 | 库存变化 | 积分流水数 | 积分净增 | 对账异常订单 |
|---|---:|---:|---:|---:|---:|---:|---:|
| C01 | 1 | 1500 | 1 | −1 | 1 | 15 | 0 |
| C02 | 50 | 75000 | 50 | −50 | 50 | 750 | 0 |

首轮 C02 在HTTP响应计数断言处中止，未进入脚本后续对账断言；本阶段对 `summary.json` 中已经保存的100条订单事实逐条重新核验，50条PAID与50条PENDING全部符合支付、库存、积分、优惠券的预期关系，没有发现异常订单。故应表述为“首轮C02事务事实正确，但正式接口验收失败”，不能写成“首轮C02完全通过”。修复后 C01/C02 的成功、业务拒绝及数据库事实均通过脚本断言。[E1、E2、S1]

## 4. C03：事务提交异常与完整回滚

### 4.1 故障注入位置

测试脚本只在独立验收库临时建立 `AFTER INSERT ON payments DEFERRABLE INITIALLY DEFERRED` 的约束触发器，对指定订单在提交时抛出 `STAGE10_COMMIT_FAILURE`，而不是在扣减库存前人为返回错误。这使库存、优惠券、积分、支付记录和订单状态等已提交尝试覆盖到真正事务边界。失败请求返回500；`finally`删除触发器及函数，之后使用原幂等键重试。[S1 L221–251]

实际支付路径最后的事务控制位于 `orders.py` L382–389：

```python
# 订单、库存、券、积分、支付流水只在这里统一提交
order.status, order.paid_at = "PAID", paid_time
marker.resource_id, marker.status = order.id, "COMPLETED"
db.commit()
# 外层 except Exception 执行 db.rollback() 并重新抛出异常
```

### 4.2 数据库快照（E2）

| 核对项 | 提交故障前 | 故障返回500后 | 删除故障并原键重试后 |
|---|---|---|---|
| 订单状态 | PENDING_PAYMENT | PENDING_PAYMENT | PAID |
| 库存余额 | 1 | 1 | 0 |
| 会员积分 | 15 | 15 | 28 |
| 优惠券 | AVAILABLE | AVAILABLE | REDEEMED |
| 实际支付记录 | 0 | 0 | 1 |
| 支付金额（分） | 0 | 0 | 1498 |
| 销售库存流水（条） | 0 | 0 | 1 |
| 库存净变化（件） | 0 | 0 | −1 |
| 积分流水（条） | 0 | 0 | 2 |
| 积分净变化 | 0 | 0 | +13 |
| 优惠券核销数 | 0 | 0 | 1 |
| 支付幂等记录 | 0 | 0 | 1（COMPLETED） |

应付金额=1500−1分优惠券−1积分（1分）=1498分；获得14积分（`1498 // 100`），抵扣1积分，净增13，余额15→28。原始 `before` 与 `after` 的全部字段（含余额、状态、时间戳、事实及幂等记录）复算完全相同。故障响应耗时203.349 ms，重试成功耗时48.327 ms；两组各1个请求，不应据此比较性能。

这说明失败的支付事务没有留下已提交的业务副作用，也没有留下占用原幂等键的未完成记录。它证明提交异常回滚与原键重试在本案例成立，但不是“所有500都一定回滚”的保证：若事务已经成功提交、后续响应序列化或网络传输失败，数据库仍可保留已提交结果，应通过原键恢复或查询订单状态；`read_order()`位于业务提交之后。PostgreSQL序列值也可能因回滚出现间隙，不属于本次业务记录一致性失败。

## 5. C04：支付与取消竞态

`pay_order()` 与 `cancel_order()` 均先调用 `lock_order()` 锁住同一订单，再检查幂等记录与订单状态。若支付先获得锁并成功提交，取消等待后将见到PAID，不能从PAID转为CANCELLED；若取消先完成，则支付见到CANCELLED而拒绝。取消不做逆向库存流水，因为建单没有预扣库存。[S2 L301–414]

| 实测指标 | 结果 |
|---|---:|
| 竞争请求 | 同一订单2个（支付/取消） |
| HTTP 200 | 1 |
| HTTP 409 ORDER_STATE_CONFLICT | 1 |
| 实际最终状态 | PAID |
| 初始→最终库存 | 1→0 |
| 成功支付记录 | 1 |
| 实付金额（分） | 1500 |
| 销售库存流水 | 1条，−1件 |
| 积分流水 | 1条，+15积分 |
| 整批耗时 | 0.042 s |

实际本轮由支付胜出，另一请求返回状态冲突；没有观测到取消胜出样本。取消先成功时不扣库存是源码可推导的另一条合法路径，不应写成两种胜负均已实测。单次竞态验证不能提供调度公平性或所有调度交错的统计结论。[E2]

## 6. C05：业务级幂等与重复请求

### 6.1 核心算法

`claim_key()` 对规范化 JSON（键排序、固定分隔符）计算SHA-256，使用 `(actor_id, scope, request_key)` 组合唯一约束登记请求，插入语义如下：[S2 L51–73、S4]

```sql
-- 等价伪SQL：与业务操作处于同一事务
INSERT INTO idempotency_requests
    (actor_id, scope, request_key, payload_hash, status)
VALUES (:actor_id, :scope, :key, :hash, 'IN_PROGRESS')
ON CONFLICT (actor_id, scope, request_key) DO NOTHING
RETURNING id;
```

插入成功的请求创建业务对象，随后写入`resource_id`、`COMPLETED`并提交；竞争请求在唯一索引冲突处理后读取已有记录，哈希不同返回 `IDEMPOTENCY_CONFLICT`，已完成且相同请求返回已有资源，未完成/无资源返回状态冲突。建单作用域区分 ONLINE/COUNTER，支付及取消作用域包含订单ID。支付本身先锁订单；不同幂等键也不能绕过状态校验。`payments.order_id UNIQUE` 与 `request_key UNIQUE` 为支付记录的额外数据库约束。幂等意味着重复请求不产生重复副作用，不保证每次返回逐字相同的响应快照。

### 6.2 实测结果（E2）

| 操作 | 请求数 | 返回结果 | 数据库事实 |
|---|---:|---|---|
| 同键、同请求体并发建单 | 10 | 10 × 201 | 同一订单ID |
| 同键、不同数量请求体 | 1 | 409 IDEMPOTENCY_CONFLICT | 不创建第二订单 |
| 同键并发支付 | 10 | 10 × 200 | 同一订单ID、1条支付流水 |
| 已支付订单改用新键 | 1 | 409 ORDER_STATE_CONFLICT | 不再次扣库 |

实际 C05 仅产生1条有效订单；最终状态PAID，支付总额1500分，库存1→0，销售流水−1，积分净增15。10次支付成功响应并不等于10笔实际支付；这正体现幂等的业务含义。建单10次P50/P95为86.478/92.382 ms，支付10次P50/P95为83.250/128.567 ms。两批并发总耗时之和0.230 s，不含异参和新键单独请求。

## 7. 连接池问题诊断与性能改善

### 7.1 证据链：不是库存不足导致500

首轮 C02 有40次HTTP500；原始 `uvicorn.log` 中精确匹配到40条SQLAlchemy QueuePool TimeoutError，以及40处 `security.py` L46 `current_user` 的异常栈帧。关键报错如下（摘录，不附日志路径及账号明细）：

```text
sqlalchemy.exc.TimeoutError: QueuePool limit of size 5 overflow 10 reached,
connection timed out, timeout 30.00
```

结合 `security.py` 的 `user = db.get(User, user_id)` 和 `get_db()` 的请求级Session设计，直接证据指向认证查询获取连接时超时；并非数据库 `max_connections=100` 已用尽，也不是 `OUT_OF_STOCK` 被错误翻译成500。初始QueuePool上限为5+10=15，首轮验收库采样峰值15；C02 P50约31.2 s，与30 s连接池等待上限量级相符。[E1、E3、S3]

可能的机制是：同步认证依赖从线程池执行数据库查询并使请求Session持有连接，在并发请求堆积时，其他工作线程阻塞于连接池，而已获取连接的请求还需要后续业务函数调度才能释放连接，放大等待。日志证明池耗尽及认证栈位置，但未记录AnyIO线程占用时间线、连接checkout/归还事件或数据库等待事件分类，故“线程池饥饿”应作为解释性推断，不作为已经精确测量的根因比例。

### 7.2 已落地优化：异步访问准入

当前 `backend/app/core/database.py`（S3）实际保留：

```python
engine = create_engine(
    url,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
    pool_timeout=30,
)
# 异步数据库访问准入控制
db_slots = Semaphore(12)

async def acquire_db_slot():
    async with db_slots:
        yield


def get_db(_slot: None = Depends(acquire_db_slot)):
    with Session(engine) as session:
        yield session
```

异步依赖在同步Session创建和认证查询之前申请槽位；等待槽位的协程不占用同步工作线程，使用完成后Session关闭，连接回池，异步上下文退出释放槽位。典型FastAPI请求中，认证与业务端点对 `get_db` 的默认依赖缓存共享同一Session；该改动限制的是依赖链准入，不是让100个客户端请求变成12个客户端，也不是将同步SQLAlchemy转换成异步数据库驱动。

选取12相较15保留3个理论容量余量，是工程初始值，并未做多个阈值寻优。扩大池上限也可能缓解资源不足，但会提高数据库连接数且不直接处理线程等待；保留数据库算法不变、在请求前限流更贴合本次故障位置。信号量仅在单进程内有效，独立Agent辅助Session、MCP进程、监控连接等并不都经过该依赖，因此不能宣称数据库连接全局永远不超过12。第11阶段Agent还增加独立全局咨询锁和MCP并发约束，但本报告的订单验收不是混合Agent工作负载试验。[S3、S9]

### 7.3 实测对比

| 指标 | C01首轮 | C01修复后 | C02首轮 | C02修复后 |
|---|---:|---:|---:|---:|
| P50（ms） | 863.703 | 802.685 | 31231.716 | 1003.765 |
| P95（ms） | 1349.434 | 1212.842 | 31549.658 | 1407.857 |
| 系统异常率 | 0% | 0% | 40% | 0% |
| HTTP非2xx比例 | 99% | 99% | 50% | 50% |
| 整批耗时（s） | 1.408 | 1.277 | 未保存 | 1.457 |

C02首轮在响应计数断言失败，`cases` 未保存整批耗时，因此不能从P95推算准确首轮吞吐量或整批加速倍数。HTTP非2xx比例在C02前后均50%，但构成由10个业务拒绝+40个系统异常变成50个业务拒绝；因此单看HTTP失败率会漏掉可靠性改善。

![C02端到端延迟比较](figures/02_c02_latency.svg)

图2 C02端到端延迟，含所有响应；数据源E1、E2。降幅按 `(优化前−优化后)/优化前×100%` 计算，P50下降96.79%，P95下降95.54%。

| 数据库连接采样（全轮监控窗口） | 首轮 | 修复后 |
|---|---:|---:|
| 采样点数量 | 397 | 123 |
| 连接数峰值 | 15 | 13 |
| active峰值 | 11 | 9 |

这两组峰值来自各轮监控窗口而非仅C02，同一时刻未必重合。首轮因30s超时等待及提前中止导致监控窗口与第二轮不同，不能对连接峰值做严格因果或利用率推断。结论是：在固定单worker、同类型100请求负载及本次两轮环境下，优化后没有观测到C01/C02系统异常，且C02尾延迟显著下降。仅一轮前后对照，无重复运行和随机化，不能将结果外推到任意负载或声明SLA。

## 8. 索引与查询执行计划

### 8.1 现有业务索引与匹配访问路径

以Alembic迁移 `[S4]` 为准，23张业务表的主键及12个额外唯一约束形成35个自动索引，另有10个显式业务索引（不计管理表及本机自行建立的对象）。常用访问路径如下：

| 现有显式索引 | 索引列/谓词 | 设计目的（不是本轮实测全部使用） |
|---|---|---|
| ix_orders_user_created | user_id, created_at DESC | 用户订单历史 |
| ix_orders_store_status_paid | store_id, status, paid_at DESC | 指定门店有效支付订单区间 |
| ix_orders_employee_paid | employee_id, paid_at DESC；employee_id IS NOT NULL | 员工业绩及柜台单 |
| ix_order_items_order | order_id | 订单明细关联 |
| ix_user_coupons_user_status | user_id, status | 用户权益查询 |
| ix_inventory_ledger_store_time | store_id, created_at DESC | 库存流水追溯 |
| ix_points_ledger_account_time | account_id, created_at DESC | 积分账户流水 |
| ix_agent_tool_calls_run_time | run_id, created_at DESC | Agent工具轨迹 |
| ix_price_rec_sku_status_time | store_id, product_id, status, created_at DESC | 调价候选与审核状态 |
| ix_price_changes_sku_time | store_id, product_id, changed_at DESC | 门店SKU价格历史及效果 |

库存 `(store_id,product_id)` 唯一索引用于精确定位SKU行；订单主键定位订单锁；幂等组合唯一索引同时用于冲突判断。索引的意义来自查询条件、关联键及排序需求，是否被规划器选择仍应看实际执行计划。

### 8.2 销售趋势查询与候选索引

实际接口 `/hq/analytics/sales-trend` 通过 `Order.status IN ('PAID','COMPLETED')` 及 `paid_at` 半开区间过滤，按 `Asia/Shanghai` 本地日期聚合，Python补齐无订单日期。验收脚本使用与该聚合口径等价的SQL（额外显式按日期排序），并同时测量真实趋势、销售明细HTTP接口。[S1、S5、S6]

本轮期间为2026-10-29至2026-11-27（北京时间，含首尾），对应UTC时间半开区间 `[2026-10-28 16:00:00+00, 2026-11-27 16:00:00+00)`。查询在`paid_at`字段上直接过滤，而在投影/分组时才转换时区，有利于使用时间范围索引；全门店查询没有固定 `store_id`，因此以 `store_id` 为前导列的已有复合索引未必是最合适访问路径。

历史验收使用的等价SQL（只读SELECT的执行计划；本阶段未执行）：

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
SELECT (paid_at AT TIME ZONE 'Asia/Shanghai')::date AS business_date,
       count(id) AS paid_order_count,
       sum(payable_cents) AS paid_sales_cents
FROM orders
WHERE status IN ('PAID','COMPLETED')
  AND paid_at >= TIMESTAMPTZ '2026-10-28 16:00:00+00'
  AND paid_at <  TIMESTAMPTZ '2026-11-27 16:00:00+00'
GROUP BY business_date
ORDER BY business_date;
```

候选索引的历史实验DDL（仅作说明，不执行于经营库）：

```sql
CREATE INDEX ix_orders_paid_at_cover
ON orders (paid_at) INCLUDE (id, payable_cents)
WHERE status IN ('PAID','COMPLETED');
```

部分索引仅收录有效支付状态记录；`paid_at` 为时间范围键，`id` 和 `payable_cents` 为覆盖列。理论上，如果查询谓词可被规划器证明满足部分索引条件、所需列被覆盖且可见性映射满足要求，可能减少堆表访问或采用Index Only Scan；并非建立后就必然使用。[P3–P4] 本次在独立验收库先 `ANALYZE orders`，保存前计划及10次接口结果，再建立候选索引并重新ANALYZE，保存后计划及10次接口结果。未将该索引加入正式Alembic迁移。

### 8.3 EXPLAIN ANALYZE 实测

| 计划/指标 | 索引前 | 索引后 |
|---|---:|---:|
| 根节点 | Aggregate (Sorted) | Aggregate (Sorted) |
| 子节点 | Sort | Sort |
| 叶节点 | Seq Scan | Seq Scan |
| 全表订单数 | 203 | 203 |
| 实际满足条件行数 | 54 | 54 |
| Rows Removed by Filter | 149 | 149 |
| Seq Scan估计行数 | 14 | 14 |
| Seq Scan估计总成本 | 10.62 | 10.62 |
| 根节点估计总成本 | 11.26 | 11.26 |
| Sort实际内存（kB） | 27 | 27 |
| 根节点Shared Hit Blocks | 10 | 10 |
| 根节点Shared Read Blocks | 0 | 0 |
| Seq Scan Shared Hit Blocks | 7 | 7 |
| 计划时间（ms） | 0.280 | 0.693 |
| 执行时间（ms） | 3.454 | 0.276 |

原始JSON（E4、E5）保存在 `evidence/plan_before.json`、`evidence/plan_after.json`。执行节点从下向上读取：扫描203行并过滤149行，将54行按照北京时间日期排序，再聚合成1个业务日。估计行数14与实际54相差约3.86倍；不是优化器一定错误的证明，说明小样本统计/条件相关性存在估计偏差。实际命中比例54/203≈26.60%；表仅203行且扫描节点7个共享缓冲区命中块，直接顺序扫描开销很小，规划器未选候选索引是合理现象。

`cost` 是规划器成本单位，不是毫秒；`Actual Total Time` 的单位为毫秒，父节点耗时和缓冲区计数包含子节点，不能逐层相加。[P3] 根节点缓存命中10块，不能把子节点7块再加到10块。查询执行时间表面下降92.01%，但访问路径、估计成本、处理行数、排序内存和主要缓冲区指标均未变化；缓存状态未控制且仅各一份计划，不能把这一差值归因于索引。计划时间反而变长，也不宜将这一单次结果归因于额外索引成本。

### 8.4 实际API响应时间与一致性

每接口索引前后各10次顺序调用，均为HTTP200。[E2]

| 接口 | 前P50（ms） | 后P50（ms） | 前P95（ms） | 后P95（ms） |
|---|---:|---:|---:|---:|
| 总部销售趋势 `/hq/analytics/sales-trend` | 9.896 | 13.817 | 25.631 | 31.716 |
| 销售明细 `/analytics/sales-detail` | 11.929 | 12.811 | 34.511 | 33.767 |

趋势和明细接口是不同SQL，不应使用趋势查询的执行计划来证明明细查询采用何种访问方式。上述端到端耗时包括认证、连接池、查询、Python处理及HTTP传输，也不能与单次SQL执行时间直接相减推断某项开销。小样本下接口延迟变化方向不一致；因此没有证据证明新增索引提高了实际报表性能。保留现有正式索引，候选索引只作为探索记录，不在经营库建立。

### 8.5 现有报表查询的一致性设计

`sales_detail.py::report_sql()` 使用 `WITH paid AS MATERIALIZED` 定义已支付订单集合，后续 `totals`、`detail_rows`、`page_rows` 共用该集合；同一条SQL中计算实付总额、订单数量、商品/套餐销量和分页结果，减少多语句独立统计期间的数据快照漂移。[S7]

订单级实付营收取 `payable_cents`；商品或套餐明细金额取 `line_total_cents`（优惠前金额），不能将订单级优惠重复摊给每一行，也不能把套餐组成重复计入销售额。库存补货统计则应从消耗快照计算实际SKU消耗。脚本在20组前后报表查询配对中断言趋势总实付金额、订单数量等于销售明细总计，最终 `completed=true` 说明全部断言通过。原始summary没有记录每个HTTP响应体，故无法从该文件逐次恢复金额；依据54笔成功订单事实可复算总支付80998分（809.98元），与计划过滤出的54行数量相符，但这不是另存的API返回值。

## 9. 最终验收汇总与局限

| 用例 | 验收目标 | 最终实测结论 |
|---|---|---|
| C01 | 100订单争抢1件库存 | 1×200、99×409库存不足，库存0，0超卖 |
| C02 | 100订单争抢50件库存 | 50×200、50×409库存不足，库存0，0系统异常 |
| C03 | 提交阶段故障完整回滚 | 故障前后快照相同；原键重试后完整支付 |
| C04 | 支付与取消同单竞争 | 1×200、1×409状态冲突，实际PAID |
| C05 | 同键重试、同键异参及新键重复支付 | 10次建单返回同一ID；10次支付仅1条支付流水；异参/新键均拒绝 |

100个独立注册消费者的积分余额与积分流水求和对账返回0条差异（脚本在零初始余额的独立测试账户中执行）。不能将这项零初始余额对账公式不加修改地用于存在期初余额或历史迁移数据的任意数据库。实际分析本阶段保存的 `order_reconciliation.csv` 中 C01/C02/C04/C05 的全部可用订单事实核验均无异常；C03另通过完整快照核验。[E1、E2]

本项目的技术价值在于通过数据库完整性约束与应用事务协调来保证正确性，再针对可观测异常调整资源调度。第10阶段的实测结果支持保留条件库存扣减、订单锁、幂等机制、单事务提交及异步准入控制，暂不采用未证实有益的候选索引。

本次对照仅覆盖本机单worker和固定数据量，两轮采用不同独立数据库，不是多轮随机/控制缓存的基准实验；没有测量生产负载、最大吞吐、长期运行、不同SKU的组合竞争、Agent混合负载及崩溃恢复。最新GitHub提交是分析的源码基准，不是2026-11-27验收时的精确Git提交标识，历史记录没有保存当时源码哈希；当前代码保留对应事务及连接池配置，但未重新测量。没有本地数据库实时访问权限，不声明当前容器的实测性能与历史验收完全相同。以上限制不改变已保存C01—C05的实际结果。

## 10. 可直接纳入课程设计报告的结论

在订单交易模块中，系统采用PostgreSQL READ COMMITTED隔离级别，结合订单级悲观行锁、库存原子条件更新、权益账户行锁与幂等唯一约束，完成订单、支付、库存、优惠券及积分等业务数据的原子提交。100个并发订单分别竞争1件和50件库存的正式接口验收中，实际成功支付数量与可用库存数量相等，库存未出现负值或超卖，未支付订单没有残留扣库、支付和积分副作用。提交阶段异常注入验证了事务回滚的完整性；支付取消竞态以及同键并发重试验证了状态互斥与业务幂等性。

针对首次验收中出现的连接池超时，系统在FastAPI数据库依赖链之前引入异步信号量，在保持原有连接池配置和事务算法的前提下限制同时进入数据库访问路径的请求数。优化后，100个订单竞争50件库存时系统异常率由40%降至0%，P95响应时间由31.550 s降至1.408 s，下降95.54%。对销售趋势查询的部分覆盖索引进行执行计划比较后发现，在203条订单记录的验收数据上，索引建立前后均为顺序扫描，未证明其对实际接口性能存在稳定收益，故未将候选索引写入正式迁移。实验说明，数据库系统优化不仅包括索引设计，还需要统筹事务正确性、应用调度、连接池和实际负载，依据真实测量结果决策。

## 附录A. 证据索引

原始证据为用户提供的第10阶段记录；公开项目文档仅附汇总及执行计划，不包含原始请求键、用户订单明细或完整异常日志。证据文件的SHA-256及可复核汇总见 `evidence/evidence_summary.json`。

| 标记 | 原始文件 | 证据内容 |
|---|---|---|
| E1 | `summary.json` | 首轮验收，C01通过、C02失败的HTTP汇总、订单事实与连接采样 |
| E2 | `summary(1).json` | 修复后完整验收、C01—C05、提交异常快照、性能摘要及对账 |
| E3 | `uvicorn.log` | 首轮40条QueuePool异常和认证栈帧 |
| E4 | `plan_before.json` | 候选索引创建前计划（原始JSON随附） |
| E5 | `plan_after.json` | 候选索引创建后计划（原始JSON随附） |

`evidence/http_metrics.csv` 为全部历史case的汇总，`evidence/order_reconciliation.csv` 为逐单复核后的按case聚合结果；没有提供原始`requests.csv`，因此未重新从单请求时间计算分位数，也未伪造响应体或更细粒度时间序列。所有分位数取自历史summary，计算降幅时才进行算术处理。

## 附录B. GitHub源码定位（固定提交）

- S1：[tests/stage10_acceptance.py L61–325](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/tests/stage10_acceptance.py#L61-L325)：真实接口验收、对账、异常注入、EXPLAIN、统计方法。
- S2：[backend/app/api/orders.py L51–73](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/backend/app/api/orders.py#L51-L73)、[L134–266](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/backend/app/api/orders.py#L134-L266)、[L301–414](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/backend/app/api/orders.py#L301-L414)：幂等、建单、支付取消锁及原子扣减。
- S3：[database.py](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/backend/app/core/database.py) 与 [security.py L34–49](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/backend/app/core/security.py#L34-L49)：连接池、异步准入、认证取连接。
- S4：[Alembic初始迁移](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/backend/alembic/versions/20261115_0001_initial_schema.py)：约束及正式索引。
- S5：[hq_trend.py](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/backend/app/api/hq_trend.py)：业务日聚合。
- S6：[hq_common.py](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/backend/app/api/hq_common.py)：时间范围、有效订单过滤。
- S7：[sales_detail.py](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/backend/app/api/sales_detail.py)：同一SQL快照、分页及权限。
- S8：[admin_membership.py L243–266](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/backend/app/api/admin_membership.py#L243-L266)：订单履约。
- S9：[agent.py](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/backend/app/api/agent.py)、[mcp_server.py](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/backend/app/api/mcp_server.py)：Agent全局锁与MCP独立查询并发边界。
- [候选索引SQL](https://github.com/2802571705/retail-ops-platform/blob/904b42aaefbf1b02a4b8a089bd0625022f7bf397/docs/stage10_index_candidate.sql)：候选仅供证据支持后的评估。

PostgreSQL官方参考资料：

- P1：[PostgreSQL 18 — Transaction Isolation](https://www.postgresql.org/docs/18/transaction-iso.html)
- P2：[PostgreSQL 18 — Explicit Locking](https://www.postgresql.org/docs/18/explicit-locking.html)
- P3：[PostgreSQL 18 — Using EXPLAIN](https://www.postgresql.org/docs/18/using-explain.html)
- P4：[PostgreSQL 18 — Index-Only Scans and Covering Indexes](https://www.postgresql.org/docs/18/indexes-index-only-scans.html)
