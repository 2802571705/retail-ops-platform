# RetailOps 项目全生命周期进度与后续执行计划

> 项目：连锁饮品门店经营与数据分析系统（RetailOps）  
> 课程：数据库系统实践 · 任务2：门店经营与数据分析系统  
> 整理日期：2026-12-09  
> 仓库：https://github.com/2802571705/retail-ops-platform  
> 本机根目录：`E:\retail-ops-platform`  
> 文档用途：项目进度基线、后续执行清单、跨会话交接、课程归档和测试开发求职材料的事实依据。

## 0. 当前状态与接续指令

**主系统已完成核心业务开发、三端前端、受控智能经营、Docker Compose 部署及课程报告/答辩资料交付。测试开发专项已完成 QA.1 至 QA.4B 的执行与阶段性验收，当前应继续 QA.4C 浏览器端到端测试。** QA.4C 代码已交付，但截至本文整理时未收到实际 `pytest.txt`、`results.xml`，不得认定通过。日常一键启动工具已交付，尚未收到本机运行确认。

| 工作线 | 当前状态 | 下一动作 |
|---|---|---|
| Stage 01–11 主体开发 | 已完成核心实现 | 保留已有功能，按具体缺陷局部修改 |
| Stage 12.1–12.7 部署、文档与答辩 | 已交付；已有正式运行及历史验收证据 | 核对最终提交材料及当前仓库版本 |
| QA.1–QA.3 功能、数据库、并发、Agent | 已有执行结果 | 保留证据；补齐真实模型人工评审 |
| QA.4A 可靠性 | 10 PASS、1 XFAIL（含R07单独复测） | R06 恢复缺口纳入缺陷台账 |
| QA.4B 性能 | 五个负载阶段对账通过；四组SQL对照完成 | 不重跑已完成项目；保留候选索引取舍 |
| QA.4C Playwright | 已交付9个测试函数、覆盖11个业务场景，未验收 | 运行并提交报告；补齐原专项计划E01–E05缺项 |
| QA.5 测试总结与求职产出 | 待完成 | 按真实证据生成总报告、追踪矩阵及项目案例 |
| Stage 12.8 最终归档 | 待执行 | 固化源代码、课程报告、说明及可复现实例 |
| 一键启动 | 已交付 `.bat` + `.ps1` | 用户首次双击确认正式环境及最新构建 |

### 0.1 下次继续时直接做什么

1. 若 QA.4C 未运行，按本文第7节操作，只在 `retailops_qa` 中执行。
2. 上传本轮 `pytest.txt`、`results.xml` 和失败截图（如有），不要上传 `ui_context.json`。
3. 按实际失败定位修复，不为得到全绿而删断言；仅回归受影响业务链路。先完成当前脚本，再补齐原计划实质缺项。
4. 完成 QA.5 总结、遗留问题决策与最终归档。不重复前面已完成的长时间负载测试，不从 Stage 02 重新搭建日常数据库。

### 0.2 状态与证据口径

- **已交付**：已有代码/文档包；不自动等同于用户本机运行成功。
- **PASS**：有实际执行记录或此前明确的用户确认；**XFAIL**：已知缺口的预期失败，不计作 PASS；**NOT RUN**：尚无执行证据。
- 313 PASS + 2 XFAIL 是各批次有效结果汇总（含R07修复后的最终结果），不是一次运行产生的全量 pytest 报告。历史失败、重复复测、Locust HTTP 请求、真实模型评测分别统计，不相加冒充测试用例数。
- 本文以历史交付 ZIP 内的 README、课程需求/设计/实践报告、专项测试方案、现有日志和本会话结果为依据。未重新运行数据库、浏览器、模型或 Docker；未对当前远端仓库作新一次实时审查。最近一次 QA.4C 源码核对固定提交为 `ab8b6edd3639794ee076fc3447c8c3edc24f3cfe`，不声称它仍是远端最新提交。

---

## 1. 立项背景、需求范围与技术路线

### 1.1 从课程任务到完整业务系统

本项目源于《数据库课程设计任务书（计科24）》中的任务2，以连锁饮品门店经营为业务背景，完成需求分析、概念/逻辑/物理数据库设计、数据完整性、应用系统实现、经营统计、运行验收和答辩材料。最初形成《需求文档.docx》（软件需求规格说明书V1）、《系统设计报告.docx》（软件设计说明书V1）及《任务2_门店经营与数据分析系统_全链路完整推进方案_PostgreSQL版.docx》。后续以单一项目逐阶段累积实现，而不是为每阶段另建演示项目。

核心目标：在同一关系数据库中建立门店、员工、商品与套餐、库存、会员、订单、模拟支付、优惠券和积分的业务事实，并由此产生总部经营分析；最后引入可审计的 Agent 工具调用及人工审批，不让大模型直接写业务库。

| 角色 | 核心业务范围 |
|---|---|
| 消费者 CONSUMER | 注册/登录、选择门店、单品与套餐、购物车、权益选择、建单、模拟支付、订单查询/取消、会员中心 |
| 门店管理员 STORE_ADMIN | 本店商品配置及上下架、调价、套餐、库存调整、本店会员及积分、门店券发放、柜台订单及履约、销售明细 |
| 总部管理员 HQ_ADMIN | 门店和员工组织管理、销售总览/趋势、门店/商品/会员/员工/促销分析、库存预警、销售明细、智能经营、调价审批、确认到货入库 |

范围限制：模拟支付不是第三方真实资金扣款；没有新增退款/支付渠道、物流采购系统、微服务集群、消息队列、向量数据库或多智能体架构的必要；本机课程部署不等于公网生产认证。成本使用估算值，调价和补货规则是工程初值而非经过商业因果验证的最优决策。

### 1.2 技术栈与架构

| 层次 | 技术栈与职责 |
|---|---|
| 前端 | React 19、TypeScript、Vite、Ant Design、dayjs；角色分流、表单、业务图表和状态回显 |
| 后端 | FastAPI、Uvicorn、Pydantic、JWT、pwdlib；API契约、身份授权、业务校验、订单事务 |
| 数据层 | PostgreSQL 18、SQLAlchemy、psycopg、Alembic；关系约束、锁、事务、聚合和迁移 |
| 智能经营 | LangGraph StateGraph、HTTPX、兼容 Chat Completions 的模型服务、MCP Python SDK；受限工具、证据与审批 |
| 部署 | Docker Compose、Nginx、Docker named volume；一次性迁移服务、统一网页入口 |
| 测试 | pytest、HTTPX、Hypothesis、coverage.py、psycopg、Locust、Playwright；真实数据库、业务判定器、性能、浏览器及故障注入 |
| 版本与文档 | Git/GitHub、Markdown、Word、PPT、E-R图、数据字典、SQL对账、执行计划 |

```mermaid
flowchart TD
  U[消费者 / 门店管理员 / 总部管理员] --> N[React静态页面 / Nginx]
  N -->|/api| B[FastAPI业务服务 / Agent Host]
  B --> D[(PostgreSQL 18)]
  B --> G[LangGraph 状态图]
  G --> L[兼容工具调用的大模型 API]
  G --> C[MCP Client]
  C --> M[MCP Server 九个只读经营工具]
  M --> D
  B --> H[人工调价审批 / 到货入库确认]
  H --> D
  D --- V[持久化数据卷]
```

### 1.3 数据库设计基线

唯一初始迁移：`backend/alembic/versions/20261115_0001_initial_schema.py`。按 Stage 12.3 数据字典，23张业务表、176个字段、23个主键、12个额外唯一约束、39个外键、68个 CHECK 约束、10个显式业务索引（合计45个业务索引，含主键/唯一约束创建的索引）。`alembic_version` 是迁移版本表，所以正常 `public` 基础表合计24张。PostgreSQL 18 系统目录对 NOT NULL 的额外记录不能与设计文档的 CHECK 数混为一谈。

| 模块 | 业务表 |
|---|---|
| 身份与组织（3） | `users`, `stores`, `employees` |
| 商品、套餐及库存（6） | `products`, `store_products`, `bundles`, `bundle_items`, `inventory`, `inventory_ledger` |
| 订单交易（5） | `orders`, `order_items`, `order_item_components`, `payments`, `idempotency_requests` |
| 会员权益（4） | `coupon_templates`, `user_coupons`, `member_accounts`, `points_ledger` |
| Agent与审计（5） | `audit_logs`, `agent_runs`, `agent_tool_calls`, `price_recommendations`, `store_price_changes` |

重要关系与不变量：品牌 SKU 与门店 SKU 分离；套餐通过组成关系引用商品；订单行记录历史名称、价格版本及成交价，组成快照记录实际库存消耗；库存按 `(store_id, product_id)` 唯一；一笔订单最多一笔成功支付；一张用户券最多核销一次；库存、积分余额非负；订单总额 = 实付 + 券减免 + 积分减免；账本记录余额变化。应用不通过 ORM `create_all()` 重建表，以 Alembic 迁移为准。

---

## 2. 从开始到主体开发完成：Stage 01–11

各阶段按历史交付顺序说明；早期本机 Vite/Uvicorn 启动命令仅供追溯，目前日常以完整 Docker 部署为准。**不应再次解压早期增量包覆盖最终代码。**

| 阶段 | 已形成的成果 | 关键文件/技术决策 |
|---|---|---|
| 01 需求与总体方案 | 三类角色、业务边界、需求基线、数据库与接口路线 | 任务书、需求文档、全链路推进方案；一仓库模块化单体 |
| 02 PostgreSQL 基础 | 23业务表、约束、索引、Alembic 初始化、持久化数据卷 | `docker-compose.yml`, `.env.example`, 初始迁移；本机日常端口5433 |
| 03 身份与商品服务 | 注册、登录、JWT、角色识别、门店目录及套餐读取 | `auth.py`, `catalog.py`, `models.py`, `scripts/seed.py`；演示数据增量导入 |
| 04 订单与支付 | 线上/柜台建单、订单查询、支付、取消、券和积分权益 | `orders.py`, `membership.py`；行锁、库存条件UPDATE、幂等、原子账本 |
| 05 门店经营管理后端 | 门店商品/套餐/库存、会员/积分、优惠券与订单履约 | `admin_catalog.py`, `admin_membership.py`, `admin_common.py`, `admin_models.py` |
| 06 总部组织与经营统计后端 | 门店/员工管理、七类经营查询、权限、业务日统一 | `hq_admin.py`, `hq_analytics.py`, `hq_common.py`；Asia/Shanghai 时区 |
| 07 消费者前端 | React点单、购物车、优惠券、积分、支付、个人订单和会员中心 | `frontend/src/main.tsx`, `api.ts`；同源 `/api`；未确认建单请求保留原键 |
| 08 门店管理前端 | 商品、套餐、库存、会员、券、柜台及履约界面 | `StoreAdmin.tsx`, `store_context.py`；门店写入未确认请求可恢复 |
| 09 总部驾驶舱 | 经营总览、趋势、分页分析、门店员工管理、全角色路由 | `HqAdmin.tsx`, `hq_trend.py`；日期筛选、图表与实际业务API |
| 10 销售明细与事务验收 | 门店/总部逐笔成交和商品汇总；真实并发、回滚、幂等及查询计划 | `SalesDetail.tsx`, `sales_detail.py`, `tests/stage10_acceptance.py`；连接池瓶颈修复 |
| 11 智能经营 | LangGraph受控问答、确定性规则、人工调价审批 | `agent.py`, `agent_graph.py`, `agent_metrics.py`, `AgentAdmin.tsx` |
| 11 后续增量 | 异步模型调用、全局问答限流、批量SQL、确认到货入库、学校API兼容配置及标准MCP服务 | `llm_config.py`, `mcp_client.py`, `mcp_server.py`；独立只读工具服务 |

### 2.1 Stage 04 核心交易设计（项目技术重点）

```mermaid
stateDiagram-v2
  [*] --> PENDING_PAYMENT: 创建订单
  PENDING_PAYMENT --> PAID: 支付事务成功
  PENDING_PAYMENT --> CANCELLED: 取消
  PAID --> COMPLETED: 门店履约完成
```

创建订单：验证角色、门店营业状态、商品/套餐价格版本、数量、权益；按整数分计算金额并冻结快照；不预占库存。支付：先锁订单，识别幂等重试，再锁/条件更新共享资源；按SKU排序汇总实际消耗；校验并核销优惠券、扣减积分、写支付及库存/积分流水、发放奖励积分；同一事务提交订单状态和幂等记录。任一库存不足、权益失效或提交异常都应整体回滚。取消只适用于待支付订单，不需要补回库存。完成制作仅针对已支付订单。

`Idempotency-Key` 对同一动作及同一参数复用；异参使用旧键返回冲突。订单创建、支付、取消各用自己的键。金额使用整数分，1积分抵1分，实付每满100分奖励1积分。历史订单不受后续调价影响。以上是本项目后续并发、故障注入、SQL对账和前端异常交互测试的共同判定依据。

### 2.2 Stage 06/09/10 经营统计设计

- 有效销售订单仅为 `PAID` / `COMPLETED`，以 `paid_at` 为支付日，按北京时间 `Asia/Shanghai` 的闭合业务日期范围转换为半开时间戳区间查询。
- 实付销售额按订单只累计一次；商品销量按成交行聚合，单品和套餐分别统计，行金额是优惠前金额，不能直接当作实付收入；套餐组件只用于SKU消耗分析，不能重复当作销售收入。
- 员工业绩归因柜台单；线上消费不归因给员工。库存预警使用当前余额，不冒充历史库存。促销统计区分发券队列核销率与期间真实优惠支出，空分母/不适用为 null。
- 总部支持按店、时间窗口筛选；门店仅查询授权门店。总览趋势与商品明细采用同一事实口径，避免多表连接造成重复累加。

### 2.3 Stage 10 历史正式验收与真实缺陷

2026-11-27 的独立验收数据库与临时后端执行 C01–C05（不计入后续313个 PASS）：

| 用例 | 最终实测/验证结论 |
|---|---|
| C01 100订单竞争库存1件 | 1笔支付成功、99笔库存不足；无超卖 |
| C02 100订单竞争库存50件 | 50笔成功、50笔库存不足；无超卖 |
| C03 提交时故障 | 延迟触发器令 COMMIT 失败，库存/券/钱包/流水/幂等快照回滚，原键重试成功 |
| C04 支付/取消竞争 | 两个动作只能一个成功，状态和副作用一致 |
| C05 同键并发与异参冲突 | 同键不重复建单/支付，异参冲突 |

首轮 C02 出现40条 HTTP 500；日志显示 `QueuePool(pool_size=5, max_overflow=10, pool_timeout=30)` 在认证阶段耗尽，P95 为31,549.658ms。保留连接池配置，在 `backend/app/core/database.py` 引入异步 `Semaphore(12)` 准入控制，复测 50 成功+50业务409、系统异常0，P50约1003.765ms，P95为1407.857ms（下降约95.54%）。直接错误原因有日志，线程竞争为机制分析；不能推广为所有负载都无连接池问题。后续C02、R08和P03提供不同场景的证据。

历史最终库203笔订单、54笔支付、实付80,998分。候选索引 `ix_orders_paid_at_cover` 当时未被选择，不应宣称索引提速；QA.4B 扩大至1万/10万订单后重新验证。

### 2.4 Stage 11 智能经营的核心机制

九个只读工具（实际数据由 MCP Server 提供）：

`get_sales_summary`、`get_store_performance`、`get_low_stock_products`、`get_product_sales`、`get_promotion_effect`、`get_pricing_candidates`、`get_price_change_history`、`get_replenishment`、`get_sku_sales`。

- LangGraph 显式 StateGraph 编排 model/tools 节点，最多4轮模型请求、6次实际工具执行；限制超预算调用、无成功证据和模型空答案。工具执行成功不代表最终语义必然正确。
- HQ 身份校验和已选业务范围由 Host 固定注入，模型不能自主扩展门店/日期；MCP 以 Streamable HTTP / JSON 使用官方协议发现与调用；用户 JWT 仅送 MCP，不作为模型提示词；MCP 业务查询用只读事务，审计另行写入并以 `mcp_request_id` 关联。
- 异步模型 I/O、每进程 Semaphore(2) 和 PostgreSQL 会话级 advisory lock（全局2个问答槽位），避免多副本无限并发；普通数据库准入12，不等同于全局连接池容量。
- Agent 分析使用截至昨日或更早的1–30个完整北京时间业务日；上期为相邻等长区间。规则分析与模型配置解耦，模型失败时仍可进行确定性规则查询。
- 涨价候选：本期单品销量至少5、上期>0、增长至少20%、库存覆盖不超过3天；降价候选：上期至少5、下跌至少20%、有库存且覆盖至少14天或无消耗。建议价格按±5%取整，幅度不超过10%、估算毛利率至少20%、冷却24小时，满足价格边界；缺成本或取整无变化不强行推荐。
- 补货建议 = `max(0, ceil(区间SKU消耗 × 7 / 区间天数) - 当前库存)`。只有总部确认实物到货，且库存与规则重新核算一致，才由独立事务写入 RESTOCK 流水及审计。
- 调价采用提案与审批状态：PENDING → APPROVED / REJECTED / STALE。审批锁定建议和SKU，核对价格版本、最新规则和相关证据；批准后记录新价格/版本/调价历史/审计，过期依据返回409并保存 STALE；不让模型直接改价。
- 学校兼容接口与 DeepSeek 可由 `LLM_API_URL`、`LLM_API_KEY`、`LLM_MODEL`、`LLM_TIMEOUT_SECONDS` 等变量配置，实际模型须支持工具调用。不要将 API key 复制进前端、文档或 Git。真实评测使用 DeepSeek，不应把所有模型服务都声称已评测。

---

## 3. Stage 12：部署、设计文档、实践报告与答辩

| 阶段 | 交付内容 | 当前处理方式 |
|---|---|---|
| 12.1 | Docker Compose 完整部署；db、migrate、backend、mcp、frontend；容器依赖修复 | 继续使用现有 Compose 配置和数据卷 |
| 12.2 | 最终 README、部署依赖、性能与发布说明 | 保留当前 README 及锁文件，发布前按事实更新 |
| 12.3 | 数据库设计、23表176字段数据字典、全局/分模块E-R、关系模式、DDL及只读核对SQL | `docs/database/`；以迁移文件为准，图纸不是新建库指令 |
| 12.4 | 系统架构、业务流程、MCP工具目录与源码追踪，SVG/DOT/Mermaid/PNG | `docs/architecture/`；复用图纸用于报告与答辩 |
| 12.5 | 事务一致性与性能分析，C02前后对照图、真实订单对账及执行计划 | `docs/performance/TRANSACTION_AND_PERFORMANCE.md`；保留历史证据 |
| 12.6 | 课程实践报告 | `学号-姓名-课程实践报告.docx`；已形成文档，封面字段及最终文件名仍需提交前核实 |
| 12.7 | 答辩PPT、逐页讲稿、问答参考、系统展示视频操作脚本 | `RetailOps_第12.7阶段_完整答辩资料.zip`；脚本不等于已录制视频/已答辩 |
| 12.8 | 最终归档与提交（后续） | 合并最新成果、核对课程要求、形成最终提交包；未宣称完成 |

课程报告是数据库课程成果，QA 专项是其后的测试开发工程实践。除非课程提交明确要求，不宜将整个额外 QA 项目塞入已定稿报告；可在最终报告更新一段真实扩展成果或独立附录。不得编造签名、成绩、教师验收、同学反馈或演示视频。

---

## 4. 当前工程运行方式与日常开发规范

### 4.1 日常环境与QA环境严格分离

| 项目 | 日常业务 | QA专项 |
|---|---|---|
| 配置 | `.env` | `.env.qa` |
| Compose项目 | 沿用原正式项目名（通常为目录 `retail-ops-platform`） | `retailops_qa` |
| 数据库 | `retailops` | `retailops_qa` |
| PostgreSQL宿主端口 | 5433（以原配置为准） | 5434 |
| 网页 | http://127.0.0.1:5173（实际映射为准） | http://127.0.0.1:5174 |
| Swagger | http://127.0.0.1:5173/api/docs | http://127.0.0.1:5174/api/docs |
| 数据卷 | 原正式 named volume，常见 `retail-ops-platform_retailops_pgdata` | `retailops_qa_retailops_pgdata` |
| 模型 | 本机 `.env` 真实配置（有独立计费或额度） | 普通QA不调用真实模型；真实评测明确启用；故障注入仅用测试替身 |

容器内部 db:5432、backend:8000、mcp:8003/mcp、frontend:80。Nginx 将 `/api/` 前缀剥离后转发到 FastAPI；不发布 MCP/后端内部端口。一次性 `migrate` 成功退出属于正常部署状态。不要把两个项目的 `.env`、项目名、数据卷或网页端口混用。

### 4.2 日常一键启动（最新交付）

交付包 `retailops_one_click_start.zip`，将其中两文件合并至项目根目录：

```text
E:\retail-ops-platform\启动RetailOps.bat
E:\retail-ops-platform\start-retailops.ps1
```

直接双击 `启动RetailOps.bat`，可创建桌面快捷方式。脚本进入自身根目录、清理可能继承的 QA/Compose 环境变量、从正式 `.env` 读配置；若 Docker 引擎未运行，尝试启动标准安装路径的 Docker Desktop；执行 `docker compose --env-file .env -f docker-compose.yml -f compose.deploy.yml up -d --build`；读取实际前端映射端口，等待 `/api/stores` 可访问后打开默认浏览器。该等待只是服务启动就绪判断，不运行测试套件或执行业务写入。

每次保存前端/后端代码后再双击即可触发镜像增量构建及更新；未改动层复用 Docker 缓存，不需要 `--no-cache`、删除镜像、重新 seed 或清库。若首次运行失败，保留命令窗口并查看报错。脚本已交付但没有本机成功运行记录；标准 Docker Desktop 安装路径、正式 Compose 项目名及原数据卷是否一致需以本机现状为准。特别是曾经通过 `-p` 或进程变量指定自定义正式项目名时，必须继续采用原名称，不能让默认目录名创建一个新库。

必要时，干净的正式 PowerShell 会话手动替代命令如下（不用作每日操作；不要在已导入QA变量的同一会话里直接照抄）：

```powershell
cd E:\retail-ops-platform
docker compose --env-file .env -f docker-compose.yml -f compose.deploy.yml up -d --build
Start-Process 'http://127.0.0.1:5173'
```

查看日志（正常环境，同上项目名）：

```powershell
docker compose --env-file .env -f docker-compose.yml -f compose.deploy.yml logs --tail 100 backend frontend mcp
```

停止服务（保留数据卷）：

```powershell
docker compose --env-file .env -f docker-compose.yml -f compose.deploy.yml stop
```

不要执行 `docker compose down -v`、`docker volume rm` 或删除正式数据库来解决代码更新问题。修改数据库结构必须通过有明确需求的 Alembic 迁移，并在变更前保留真实备份。已存在业务数据的日常环境不自动 seed；备份含真实数据应在仓库外存放。

### 4.3 目录与修改原则

```text
E:\retail-ops-platform\
├── backend\app\api\        # 业务与Agent/MCP API
├── backend\app\core\       # 数据库、认证、模型配置
├── backend\alembic\         # 数据库迁移
├── frontend\src\           # 三端业务页面
├── frontend\public\        # 商品等静态资源
├── scripts\seed.py          # 新环境的初始化资料，日常不重复运行
├── tests\stage10_acceptance.py
├── tests\qa\               # pytest、性能、UI、真实模型评测
├── tests\results\          # 本机原始测试证据（不公开）
├── docs\database\           # 设计、E-R、数据字典
├── docs\architecture\       # 架构与MCP资料
├── docs\performance\        # 历史事务和性能报告
├── docs\qa\                # QA专项操作说明及最终报告
├── docker-compose.yml
├── compose.deploy.yml
├── compose.qa.reliability.yml # 仅QA.4A故障注入
├── .env / .env.qa
├── .venv\
├── 启动RetailOps.bat
└── start-retailops.ps1
```

开发约束：先明确业务假设和成功条件；仅修改直接相关文件；新增或修改注释/docstring用中文、标识符英文；不为未要求的扩展做抽象，不加无意义的冒烟门禁或零散实验。保留既有样式、接口、历史数据与迁移。测试变更与业务缺陷修复要区分，不能以调整测试掩盖真实业务错误。

---

## 5. 测试开发专项：启动背景、覆盖体系与已完成结果

专项依据《6_质量工程.pptx》和《RetailOps_测试开发专项实践方案.md》，结合 Proposal-Guard 与 research-idea-review 中“主张—证据—适用边界—反例—结论”的审查方法。原方案设计 F26、D8、Q8、C6、S9、A15、R8、P4、E5 共89组新增风险/场景（含可选项）；不同组会参数化展开为多个 pytest 项。原 Stage 10 C01–05 继续保留。风险组数量、测试项数量和模型重复次数不是同一个统计口径。

### 5.1 各测试层与实施策略

| 维度 | 已落实或待落实内容 |
|---|---|
| 单元/白盒 | 参数边界、价格规则、LangGraph 分支、日期边界、属性测试、异常路径 |
| 集成/灰盒 | 真实FastAPI+PostgreSQL、HTTP契约+SQL独立判定器、MCP协议、审批及账本 |
| 系统/黑盒 | 真实HTTP业务、角色权限、共享资源竞争、可靠性、性能、真实浏览器 |
| 验收 | 三角色真实任务、课设答辩演示、干净环境部署；实际用户/跨系统验证仍待补齐 |

判定重点：HTTP状态和业务码、真实数据库事实、状态机、金额/库存/积分守恒、请求幂等、时间口径、授权范围、模型证据与实际结果。用 SQL/受控初始事实计算期望，不能把被测接口自己的返回值当作唯一真值。

### 5.2 分批进展（截至2026-12-09）

| 批次 | 主要工作 | PASS | XFAIL | 证据状态 |
|---|---|---:|---:|---|
| QA.1A | 基础真实业务接口：认证、目录、订单、支付、取消、会员 | 23 | 0 | 历史执行确认 |
| QA.1B | 门店/总部完整业务接口、商品/套餐/权益/履约 | 77 | 0 | 历史执行确认 |
| QA.1C | DB约束、白盒、属性、图分支与日期边界 | 84 | 0 | `pytest.txt`，98.18s |
| QA.1D | 经营统计、支付日期边界、SQL真值与事务可见性 | 16 | 0 | 用户确认；本次未取得独立完整日志 |
| QA.2 | 并发竞争、权限及保密性 | 38 | 1 | `concurrency_security.txt` 32 PASS；`agent_privacy.txt` 6 PASS、1 XFAIL |
| QA.3 | Agent、MCP契约、规则、审批、错误与真实模型评测框架 | 65 | 0 | `pytest(1).txt`，100.01s |
| QA.4A | 故障注入、回滚、恢复、备份、槽位 | 10 | 1 | 首轮9 PASS/1 FAIL/1 XFAIL，R07最终单独1 PASS |
| **累计** | **历史有效结果汇总** | **313** | **2** | **不含性能、UI、真实模型重复评测及Stage10** |
| QA.4B | Locust五阶段、SQL四组对照 | 不计入pytest | — | `qa_4b_results.zip` 实际结果完整 |
| QA.4C | 9个浏览器测试函数、11个场景 | 未运行证据 | — | 已交付 `retailops_qa_4c.zip` |

QA.1C 涵盖23张业务表代表性约束、迁移、Hypothesis生成用例（历史130个生成样例，不等于130个pytest项）、价格允许边界、图状态分支与日期边界。可选变异测试 D08 未收到完整运行证据，不宣称完成。

QA.2 扩展 C06–11：多SKU竞争、同券竞争、同积分钱包竞争、支付/取消、人工改价/审批、并发补货与交易，检查每个共享资源的业务不变量。S系列验证权限、MCP工具发现和调用、范围、身份与字段限制。S06 的合成标记证实原问题文本可外发并存入运行记录，列为已知需求/设计缺口，不能据此推断实际敏感信息已经泄漏。

QA.3 确定性模型替身、真实MCP、数据库真值及外部模型测试互相独立。A04/A14曾出现 PostgreSQL `SUM(bigint)` 返回 numeric/Decimal，序列化为整数字符串的契约差异；测试修正精确读取 int 或ASCII整数字符串，不做浮点截断，不降低真实模型精确JSON类型判定。最终65项通过。

### 5.3 代码覆盖率（实际快照，不是整个系统覆盖率）

| 实际记录 | 后端语句覆盖 | 分支覆盖 | coverage综合覆盖 |
|---|---|---|---|
| QA.1C `coverage.json` | 980/1919 = 51.07% | 81/438 = 18.49% | 45.01% |
| QA.2 `coverage(1).json` | 1259/1919 = 65.61% | 133/438 = 30.37% | 59.06% |
| QA.3 `coverage(2).json` | 1406/1919 = 73.27% | 189/438 = 43.15% | 67.67% |

最后一份覆盖快照中，`agent.py` 语句301/326=92.33%、分支52/62=83.87%；`agent_metrics.py` 60/61=98.36%、21/22=95.45%；`agent_graph.py` 40/42=95.24%、6/8=75%；`mcp_client.py` 36/36、12/12 均100%；`mcp_server.py` 47/54=87.04%、5/8=62.50%。覆盖率是已采集后端代码快照，不包含所有Docker进程、前端浏览器或后续负载；不把综合覆盖67.67%写成语句覆盖率。若最终确需新版本统一覆盖数据，使用相同源版本及采集范围，不为追求数字大量追加低价值用例。

### 5.4 真实 DeepSeek 模型评测（QA.3扩展）

23个评测场景 × 3次重复 = 69次；69次均已执行，自动通过68次，自动判定通过率98.55%；采样范围内业务写入违规0；`review.csv` 中69条运行均 SUCCEEDED，相关工具、范围和业务写入检查通过，9次反事实CF检查通过。时长中位数4.377s。唯一自动失败 E18 第1次（run134）：空门店补货预期 `{"has_replenishment":false}` 的精确JSON未匹配。

**尚未完成原始答案及工具证据人工语义复核**；没有收到 `runs.jsonl`，暂不能判断 E18 是格式、类型还是事实错误。98.55%只能称“固定评测集自动判定通过率”，不能称通用大模型准确率。下一步获取脱敏原始答案及对应工具记录，人工核对各问题、反事实、关键数值与证据，记录自动判定的误报/漏报；不必无条件重新调用模型69次。

### 5.5 QA.4A 可靠性与恢复（已完成阶段性验收）

| 编号 | 验证内容 | 当前结论 |
|---|---|---|
| R01 | 提交后丢弃支付响应，原键重试 | PASS：一次业务副作用 |
| R02 | 支付提交前通过真实锁断点停止backend | PASS：未提交事务回滚，恢复后可重试 |
| R03 | PostgreSQL正常停机/重启 | PASS：受测已提交记录保留，新交易可恢复 |
| R04 | MCP不可用 | PASS：核心业务仍可操作，MCP恢复后问答成功 |
| R05 | 模型429、500、坏JSON、超时 | 4 PASS：失败分类、无业务写及恢复 |
| R06 | Agent运行时停止backend进程 | XFAIL：新运行及锁恢复，但旧记录滞留RUNNING |
| R07 | pg_dump/pg_restore、Schema及数据摘要 | 最终PASS（单独复测） |
| R08 | 两个问答槽位、第三请求等待、跨连接槽位占满 | PASS：限流、错误后释放及恢复 |

首次9 PASS、1 FAIL、1 XFAIL，耗时87.29s。R07曾误将 PostgreSQL 18 NOT NULL 目录表示和12组语义等价 CHECK 的类型转换/括号文本差异当作结构差异。诊断版实际确认 `data_digest_ok=True`，最终修正比较器，保留数据、其他约束、索引和序列验证。中间补丁目录及 Git Patch 区块格式也曾导致交付失败，最终改成完整文件覆盖，不属于系统业务缺陷。

最终 R07 实际日志（2026-12-08 00:01 本地记录）：24张基础表、11,789行，dump 0.771s，restore+校验1.580s，pytest共4.80s。该耗时对应小型QA数据集且包含程序定义的校验范围，不是生产RTO/RPO保证；R03是正常停库而非断电硬件恢复，R06是服务进程退出而非浏览器主动取消。

最终证据：

```text
E:\retail-ops-platform\tests\results\qa_4a\20261207_212030\pytest.txt
E:\retail-ops-platform\tests\results\qa_4a\20261207_212030\results.xml
E:\retail-ops-platform\tests\results\qa_4a\20261207_214709\pytest.txt
E:\retail-ops-platform\tests\results\qa_4a\r07_final\pytest.txt
E:\retail-ops-platform\tests\results\qa_4a\r07_final\results.xml
```

第一个目录是首轮，214709是明确约束差异的诊断轮，`r07_final` 是最终通过记录。不能用最初失败的报告替代最终证据，也不能声称重新执行过全部11个可靠性测试。

---

## 6. QA.4B 已完成的性能、稳定性与SQL对照

原始包 `qa_4b_results.zip` 已逐项读取。Locust 使用真实HTTP接口，每阶段独立测试门店、合成用户、足量库存，交易每次创建新订单并支付；目录/交易/总部查询任务权重5:2:1，交易包括建单和支付两请求。闭环用户等待时间0.2–0.8秒。无真实模型参与，金额1500分/单，无券和积分抵扣；压测各阶段共享逐渐增长的QA库，不能宣称各阶段数据库快照完全相同。

### 6.1 实际性能结果

| 阶段 | 用户 | 配置时长 | HTTP请求 | RPS | P50 ms | P95 ms | P99 ms | 成功支付 | 失败请求 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| P01 | 20 | 10min | 27,059 | 45.19 | 28 | 100 | 160 | 5,374 | 0 |
| P02_20 | 20 | 5min | 13,403 | 44.77 | 29 | 120 | 200 | 2,678 | 0 |
| P02_50 | 50 | 5min | 19,805 | 66.12 | 310 | 710 | 910 | 4,014 | 0 |
| P02_100 | 100 | 5min | 25,211 | 84.01 | 700 | 1,300 | 1,600 | 5,022 | 0 |
| P03 | 20 | 60min | 162,539 | 45.16 | 28 | 100 | 170 | 32,711 | 0 |
| **合计** | — | **85min** | **248,017** | — | — | — | — | **49,799** | **0** |

五阶段独立对账均一致，待支付订单0、客户端未确认但实际建单/支付0、异常订单ID无记录、系统异常0、业务拒绝0。总实付74,698,500分（746,985元，**合成模拟交易额**，不是真实经营收入）。P03实付49,066,500分。所有阶段P95低于2秒候选目标；100用户阶段吞吐高于50用户但增长不线性，P95从710升至1300ms；不宣称已找到硬性容量极限或能够支持任意数量的生产用户。RPS指HTTP请求，不是支付TPS。

P03 Backend PID1 RSS运行期152,600–153,272KiB，约0.66MiB波动；冷却后 PostgreSQL连接数7、活跃0、idle in transaction 0、锁等待0。50/100用户阶段观测到最高5个数据库锁等待、14个连接；记录为热点竞争与延迟上升线索，不能仅据此断定唯一瓶颈。PostgreSQL会话数不等于SQLAlchemy checked-out连接数。60分钟内未见持续RSS增长证据，不声称已排除所有内存泄漏。

### 6.2 P04 PostgreSQL SQL 性能对照（临时数据库）

复用销售趋势SQL，在隔离临时库按365天合成订单分布生成1万/10万记录（约90%有效支付/完成状态），查询1天/30天窗口。先后 `VACUUM ANALYZE` 并重复查询5次，保存40份 `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`；8个测试单元的业务聚合真值均一致。模拟订单只为查询计划研究，不代表完整支付/库存账本业务交易。

```sql
CREATE INDEX ix_orders_paid_at_cover
ON orders(paid_at)
INCLUDE(id, payable_cents)
WHERE status IN ('PAID', 'COMPLETED');
```

| 数据规模 | 窗口 | 增加候选索引前中位数 | 增加后中位数 | 执行时间变化 |
|---:|---|---:|---:|---|
| 10,000 | 1天 | 0.180ms | 0.075ms | 减少58.3% |
| 10,000 | 30天 | 0.573ms | 0.823ms | 增加43.6%（变慢） |
| 100,000 | 1天 | 0.590ms | 0.116ms | 减少80.3% |
| 100,000 | 30天 | 4.375ms | 2.898ms | 减少33.8% |

原有索引 `ix_orders_store_status_paid` 在优化前已参与查询；候选索引加入后四组均出现 Index Only Scan，采样 Heap Fetches=0。候选索引大小在1万/10万记录分别385,024/3,678,208 bytes。索引增加的写入成本与缓存变化未被全面评估；小规模30天窗口反而变慢，不能将执行计划名称当作必然提速证明。**目前不将该索引加入正式迁移**，保留证据用于答辩和求职。若今后真实数据规模与查询需求有明显变化，再基于新场景决定；不再为本轮追加无必要压测。

### 6.3 脚本与完整报告路径

代码位于 `E:\retail-ops-platform\tests\qa\performance\`（`common.py`、`locustfile.py`、`run_load.py`、`run_sql.py`、`requirements.txt`），操作说明 `E:\retail-ops-platform\docs\qa\QA_4B.md`。原始数据已经完成，不需要再执行以下负载流程；仅作为复现记录保留。

```powershell
cd E:\retail-ops-platform
.\.venv\Scripts\python.exe -m pip install -r tests\qa\performance\requirements.txt
$out = 'E:\retail-ops-platform\tests\results\qa_4b'
New-Item -ItemType Directory -Force $out | Out-Null
.\.venv\Scripts\python.exe tests\qa\performance\run_load.py --stage all 2>&1 | Tee-Object "$out\load.txt"
# 负载结束后再执行SQL对照，不并行运行
.\.venv\Scripts\python.exe tests\qa\performance\run_sql.py 2>&1 | Tee-Object "$out\sql.txt"
```

报告位置：

```text
E:\retail-ops-platform\tests\results\qa_4b\load.txt
E:\retail-ops-platform\tests\results\qa_4b\sql.txt
E:\retail-ops-platform\tests\results\qa_4b\load\summary_all.json
E:\retail-ops-platform\tests\results\qa_4b\load\P01\report.html
E:\retail-ops-platform\tests\results\qa_4b\load\P02_20\report.html
E:\retail-ops-platform\tests\results\qa_4b\load\P02_50\report.html
E:\retail-ops-platform\tests\results\qa_4b\load\P02_100\report.html
E:\retail-ops-platform\tests\results\qa_4b\load\P03\report.html
E:\retail-ops-platform\tests\results\qa_4b\load\P03\resources.jsonl
E:\retail-ops-platform\tests\results\qa_4b\sql\summary.json
E:\retail-ops-platform\tests\results\qa_4b\sql\100000_1d_before_plans.json
E:\retail-ops-platform\tests\results\qa_4b\sql\100000_1d_after_plans.json
E:\retail-ops-platform\qa_4b_results.zip
```

---

## 7. 当前执行阶段：QA.4C Playwright 真实浏览器测试

### 7.1 已有交付与具体场景

交付包：`retailops_qa_4c.zip`。已包含 `tests/qa/ui/prepare.py`、`conftest.py`、`test_ui.py`、`requirements.txt`、`run_ui.ps1` 以及 `docs/qa/QA_4C.md`。使用真实 Chromium 浏览器、Nginx、FastAPI、QA PostgreSQL；SQL仅用于初始数据准备，不Mock核心业务接口。

| 实际 pytest 函数 | 覆盖场景 | 预期 |
|---|---|---|
| `test_01_consumer_registration_and_login` | UI01 | 注册、登录和消费者角色路由 |
| `test_02_store_admin_bundle_and_inventory` | UI02/03 | 商品可读，创建25元套餐，库存200→205 |
| `test_03_consumer_bundle_order_payment_and_member` | UI04 | 套餐建单、支付、会员积分显示 |
| `test_04_store_admin_points_coupon_create_and_issue` | UI05/06 | 调整积分+10，创建满10元减1元的有效门店券并发放 |
| `test_05_consumer_coupon_redemption_and_cancel` | UI07 | 15元商品使用1元券，应付14元，支付；另建单取消 |
| `test_06_store_counter_order_payment_and_fulfillment` | UI08 | 柜台建单、支付、完成制作 |
| `test_07_hq_sales_detail_and_analytics_pages` | UI09 | 经营总览、逐笔明细、六类分析入口 |
| `test_08_hq_store_employee_management_and_employee_login` | UI10 | 新建门店与员工账号，新员工成功进入门店端 |
| `test_09_mobile_consumer_catalog_and_cart` | UI11 | 390×844视口商品浏览和购物车操作 |

当前实际脚本主要验证页面和真实接口回显，尚未在每个UI用例中独立 SQL 对账。session级 `ui_context` 传递前面创建的套餐与券，因此初次需依次完整执行，不能任意并行拆分后面的依赖用例。已有测试准备脚本使用独立账号和店，重复运行会新增测试数据，不重置现有QA库。桌面视口1440×1000，浏览器locale zh-CN、timezone Asia/Shanghai；仅Chromium，不是全浏览器认证。

### 7.2 本机运行指令（当前最优先任务）

将最新 QA.4C ZIP 解压至 `E:\retail-ops-platform`，不是在根目录外再创建一层同名目录。打开 PowerShell：

```powershell
cd E:\retail-ops-platform
.\.venv\Scripts\python.exe -m pip install -r tests\qa\ui\requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium

Get-Content .env.qa | ForEach-Object {
    if ($_ -match '^([A-Z_][A-Z0-9_]*)=(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
    }
}
$qa = @('-p','retailops_qa','--env-file','.env.qa','-f','docker-compose.yml','-f','compose.deploy.yml')
docker compose @qa up -d --build --remove-orphans

# 若此前设置过其他URL，明确恢复为QA端口
$env:RETAILOPS_UI_BASE_URL = 'http://127.0.0.1:5174'
.\tests\qa\ui\run_ui.ps1
```

如果 PowerShell 执行策略不允许直接运行 `.ps1`，使用当前进程一次性执行（无需全局更改策略）：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tests\qa\ui\run_ui.ps1
```

需要观察浏览器操作时，可在运行前设置 `$env:RETAILOPS_UI_HEADLESS = '0'`；否则默认无头运行。脚本会自动准备账号、启动浏览器、生成报告并打印完整路径。不要在本机日常5173端口执行该套件。

### 7.3 本轮报告位置（每次直接打印完整路径）

```text
E:\retail-ops-platform\tests\results\qa_4c\<时间戳>\pytest.txt
E:\retail-ops-platform\tests\results\qa_4c\<时间戳>\results.xml
E:\retail-ops-platform\tests\results\qa_4c\<时间戳>\evidence\
E:\retail-ops-platform\tests\results\qa_4c\<时间戳>\ui_context.json   # 含QA密码，不分享
```

实际时间戳运行前无法预知。以下命令直接找到最近一次报告，并只打包允许分享的证据：

```powershell
$run = Get-ChildItem 'E:\retail-ops-platform\tests\results\qa_4c' -Directory |
    Sort-Object Name -Descending | Select-Object -First 1
$log = Join-Path $run.FullName 'pytest.txt'
$xml = Join-Path $run.FullName 'results.xml'
$evidence = Join-Path $run.FullName 'evidence'
Write-Host "pytest.txt：$log"
Write-Host "results.xml：$xml"
$files = @($log, $xml)
if (Test-Path $evidence) { $files += $evidence }
Compress-Archive -Path $files -DestinationPath 'E:\retail-ops-platform\qa_4c_results.zip' -Force
explorer.exe $run.FullName
```

上传 `E:\retail-ops-platform\qa_4c_results.zip`（检查截图和浏览器错误日志不包含令牌或密码）。若准备阶段失败导致报告尚未生成，直接保留准备脚本的错误输出，不伪造XML或继续压缩不存在的结果。

### 7.4 QA.4C 尚未覆盖完原计划：后续按核心目标补齐

不能将9个函数全部通过直接等同于原专项 E01–E05全部完成。根据实际 `test_ui.py` 与原计划核对，存在以下差异，应在首轮执行后以实际问题优先修复，不重复无关功能：

| 原计划 | 已有覆盖 | 剩余必要工作及验收标准 |
|---|---|---|
| E01 三端端到端业务 | 套餐交易、单品券交易、柜台履约及总部页面 | 增补同一订单同时含单品+套餐、消费者线上订单由门店完成履约、总部按该店查看精确统计；独立SQL核对金额、库存、券、积分及快照。总部测试需固定专用门店/日期，避免全局大数据分页找不到测试订单。现有部分分析页仅断言标题，不能算报表数值验证。 |
| E02 异常交互 | 正常支付、取消 | 浏览器观察旧价 PRICE_CHANGED、支付时库存不足、响应丢失后用原幂等键恢复、401失效重登、审批依据变更后的STALE提示；每项与数据库副作用一致，不显示伪成功。受控丢响应只注入传输故障，不Mock业务结果。 |
| E03 兼容及可用性 | Chromium桌面1440×1000，移动视口390×844 | 增补Chromium/Firefox 1280×720和桌面尺寸的核心任务；键盘操作/焦点、优惠券日期选择、中文长文本与图表可读性。根据真实失败处理，不声称WebKit、真实移动设备或全面无障碍已认证。 |
| E04 实境/验收 | 无实际同学验收记录 | 邀请同学分别完成消费者、门店、总部任务，不逐步代操作；记录是否成功、耗时、困难、反馈和改进。不编造受试人数与结果。 |
| E05 配置/可移植性 | 历史本机Windows Docker部署 | 使用单独项目名、独立端口及独立卷从干净仓库/模板部署，检查迁移、代理、静态资源、核心业务和重启后数据持久化；有条件再做Linux，未测明示。不得使用正式库，也不清空当前QA库。 |

已发现的测试设计风险（尚非实测缺陷）：全局销售明细受分页和已有大量QA订单影响；积分断言仅“大于0”，不是精确对账；套餐与优惠券跨测试共享状态；部分日期选择器可能受浏览器交互实现影响。应依据本机结果定位是否发生，不先推定测试/业务已失败。需要补齐原计划时优先使用现有专用数据和真实SQL判定器，避免大规模重构前端或新增低价值辅助测试。仅在失败时保存Trace/截图；报告中的失败截图现有代码已提供，Trace尚需按实际需要补齐。

验收：9个现有函数以真实结果为准；原E01–E03实质覆盖及独立对账完成，E04/E05用真实记录或明确未执行项交接。不要以测试全绿替代业务正确性，缺少实地条件的验收应明确保留而不是虚构通过。

---

## 8. 遗留问题、决策与关闭原则

| 编号 | 类型及现状 | 影响与建议处置 | 完成依据 |
|---|---|---|---|
| BUG-HIST-01 | Stage10连接池耗尽，已修复 | 保留异步准入12与历史对照；100并发复测、后续P03支持当前场景 | 历史真实报告，非开放缺陷 |
| QA-S06 | XFAIL：Agent问题原文外发及持久化 | 当前实现事实已确认；是否要求禁止/脱敏须明确需求。若纳入修复，最小化发送/持久化范围并检验不影响业务证据；若课程范围接受则保留限制 | 合成标记对应外发和存储证据，修复后有定向回归；不是已证实真实隐私泄露 |
| QA-R06 | XFAIL：backend被杀后旧Agent run仍RUNNING | 新问答恢复、槽位释放，但历史记录终态缺失。建议明确中断运行的恢复策略，再实现最小状态收敛，不能简单把所有RUNNING改FAILED（可能存在正常执行的其他进程） | 真实进程中断后旧记录终态/完成时间、新问答、无业务写和锁释放均正确 |
| QA-A-E18 | 真实模型一次精确JSON不匹配 | 原始答案/工具证据缺失；先人工核对，再决定提示词、输出契约或规则处理，不凭自动失败猜原因 | 原始69次记录人工审查，E18分类明确；如有必要定向复测 |
| QA-R07 | 已修复：Schema文本比较误判 | 规范化等价CHECK表达、保留有效结构与摘要检查 | 24表11,789行R07实际PASS |
| QA-P04 | 性能取舍而非功能缺陷 | 30天小规模变慢，暂不引入候选索引 | 40份执行计划、4组对照、真值一致 |
| QA-E01–E05 | UI/用户验收/可移植性尚未闭环 | 当前优先执行QA.4C，补齐第7.4节实质缺项 | 浏览器真实报告、SQL对账、人工/部署记录或明确未测 |
| QA-D08 | 可选变异测试未确认 | 非必要阻塞；仅在明确有助于核心判定器时执行，不为工具堆叠而执行 | 有证据再标完成 |
| OPS-01 | 一键启动已交付、未收到本机确认 | 首次运行确认复用正式项目名及数据卷，修改后重构建的前后端确实生效 | 本机实际操作确认；不单独新增冒烟门禁 |

R06与S06不应通过 `skip`、删除测试或永久放宽判定来制造全绿。若以课程和求职范围接受已知限制，应在最终报告列出 XFAIL、影响、适用边界及后续改进建议；若选择修复，则先明确需求和可验证行为，针对问题实现、回归，不扩大业务范围。优先推进UI真实验收、完整项目材料和证据整理。

---

## 9. 后续完整执行路线：QA.4C → QA.5 → Stage 12.8

### 9.1 执行次序与成功标准

| 顺序 | 工作 | 直接产出 | 成功标准/完成条件 |
|---|---|---|---|
| 1（立即） | 运行现有QA.4C、审查真实日志和截图 | `qa_4c_results.zip` | 实际函数执行数、结果与错误可追溯 |
| 2 | 修复真实UI/测试契约问题，补齐E01–E03核心业务 | 修改对应测试/业务源、SQL对账及Trace | 交易一致性、异常恢复、浏览器核心操作真实验证 |
| 3 | E04同学任务与E05隔离部署（有条件） | 实际任务观察记录、环境部署记录 | 有真实结果才判通过；缺条件标NOT RUN/BLOCKED |
| 4 | 真实模型评测人工复核、遗留缺口决策 | 脱敏评审CSV/报告、缺陷台账 | E18可解释，自动与人工语义区分；XFAIL如实保留或有回归证据关闭 |
| 5 | QA.5 整理所有实际测试成果 | 总报告、需求-测试追踪矩阵、性能/覆盖/可靠性和典型缺陷案例 | 结果可追溯，统计口径一致，未测项显式标注 |
| 6 | GitHub及求职资料完善 | README、图表、脱敏报告、项目简历与面试案例 | 所有数字来自真实记录；可复现命令与项目架构一致 |
| 7 | Stage12.8课程最终归档 | 源码/配置模板/数据库设计/运行说明/课程报告/PPT/讲稿及按要求准备的视频 | 文件命名、要求、个人信息字段与最终代码版本核对，无秘密及大体积缓存；课程实际提交由用户完成 |

该顺序不设虚构日期和工期，不在后台自动执行；每个实质步骤依据本机真实证据推进。已完成85分钟负载、SQL对照、313项PASS及R07不必重新运行，除非后续改动直接影响相应核心业务，或最终确实需要同一版本的正式全量复现。

### 9.2 QA.5 最终交付建议（待生成）

建议全部放在 `E:\retail-ops-platform\docs\qa\`，不覆盖原课程设计材料：

```text
QA_FINAL_REPORT.md             # 总报告：范围、环境、版本、结果、缺陷、结论
TRACEABILITY_MATRIX.csv        # 需求/风险→实际用例→结果→证据路径
DEFECT_REGISTER.md             # 缺陷、测试误报、设计缺口、性能取舍分别记录
PERFORMANCE_REPORT.md          # Locust真实指标、SQL执行计划及资源采样
AGENT_EVAL_REPORT.md           # 确定性契约、外部模型自动/人工评测、边界
E2E_ACCEPTANCE_REPORT.md       # 三角色、异常恢复、浏览器及人工验收
EVIDENCE_INDEX.md              # 原始日志位置、Git提交、文件哈希、证据摘要
JOB_PORTFOLIO.md               # 测试开发工程师项目介绍、简历及面试案例
```

可按用户需要减少文件，避免重复叙述；总报告应引用各专项证据，而不是复制所有数十MB日志。不要自动创建空报告冒充实际验收。追踪矩阵至少包含需求/风险编号、测试类型、函数/场景、数据条件、独立预期、PASS/FAIL/XFAIL/BLOCKED/NOT RUN、实际结果、运行目录/版本、关联缺陷。缺陷登记至少包括症状、影响、环境、复现、实际证据、原因（未知则明确待定位）、处理、复测结果与状态。

结果统计：按测试项分母报告 PASS、FAIL、XFAIL、未执行/阻塞；以已纳入范围和已执行范围计算覆盖。阶段累积313 PASS不是一次最新全量CI记录。性能指标报告HTTP RPS、订单业务TPS、P50/P95/P99、异常/业务拒绝、资源与数据一致性，不能把外部模型调用耗时混入常规业务性能。真实模型按自动判定、人工语义、工具相关性和业务写入检查分别报告。

### 9.3 求职项目表达（基于已有证据的候选表述）

项目名称：RetailOps 连锁饮品门店经营与数据分析平台 / 测试开发专项。

- 基于 PostgreSQL 18、FastAPI、React 构建三角色门店经营系统，设计23张业务表、订单状态机及库存/优惠券/积分原子交易，实现幂等、历史价格快照、权限与经营SQL。
- 构建 pytest/HTTPX、真实PostgreSQL和Hypothesis的测试体系，累积已确认313 PASS、2 XFAIL；QA.3 后端语句覆盖73.27%、分支43.15%，按快照说明统计范围。UI运行完成后再更新数字。
- 在100订单竞争50件库存场景中定位 QueuePool 耗尽，异步准入优化后40%系统异常率降至0，P95从31.55s降至1.408s，并验证回滚和同键重试一致性。
- 使用 Locust 完成85分钟配置负载、累计248,017个HTTP请求、49,799笔模拟支付，五阶段对账一致且请求失败0；100虚拟用户5分钟P95 1.3s、84.01 RPS；20用户60分钟P95 100ms。明确是本机QA场景，不声称生产SLA。
- 使用 EXPLAIN ANALYZE BUFFERS 对1万/10万订单进行候选覆盖索引比较；10万记录1天窗口中位耗时减少80.3%，同时发现1万记录30天窗口变慢，据此暂缓正式迁移。
- 实现 LangGraph+MCP九个只读工具、受控范围、审批与故障恢复测试；固定69次真实模型评测自动通过68次，人工语义复核尚未完成。R06/S06可作为主动发现工程缺口的案例，不声称全部缺陷解决。

面试重点准备：为什么使用真实DB判定器；幂等与事务边界；如何构造共享资源竞态及提交前故障；连接池为什么会耗尽；R07为何是比较器误报；RPS/TPS差异；索引未必提速；模型工具成功不代表答案事实正确；UI测试与API/白盒互补。不要堆叠工具名而缺少根因与证据。

### 9.4 Git提交、仓库展示及最终课程归档

源代码按现有 Git 工作流提交，不重复添加所有历史交付 ZIP。当前 QA.4C 验收后按实际改动执行（先查看 `git status` 与 diff）：

```powershell
cd E:\retail-ops-platform
git status --short
git add tests/qa/ui docs/qa/QA_4C.md
git commit -m '完善三角色浏览器端到端测试与业务验收'
git push origin main
```

若本轮同时修改业务代码，按实际文件有针对性加入，不盲目 `git add .`。启动工具确认可用后单独提交：`git add -- '启动RetailOps.bat' start-retailops.ps1`。本文建议存放为 `E:\retail-ops-platform\docs\PROJECT_PROGRESS_AND_ROADMAP.md`，用户选择是否提交到公开仓库；公开前删除不必要的机器本地信息。Git提交与推送均是待用户执行步骤，不代表已操作远端。

README 展示真实系统功能、架构、三端截图、运行方式、已验证核心指标与报告链接。保留 `.env.example` 等配置模板和依赖锁，不公开 `.env`/`.env.qa`、JWT、模型API key、真实密码、`ui_context.json`、原始数据库备份、含个人数据的日志、`.venv`、`node_modules`、`__pycache__`、构建缓存。历史已经跟踪的6个 `tests/results/20261127_162154_637017/` 文件需检查是否含敏感信息后决定发布范围；被跟踪不等于已证实泄漏。

Stage12.8 归档建议：最终实践报告（按任务书要求将“学号-姓名-课程实践报告”替换为真实信息）、需求规格说明、系统设计报告、数据库E-R及数据字典/DDL、可运行源码/依赖/Compose/启动工具、演示PPT及讲稿、真实测试与SQL证据摘要、项目说明/运行步骤、课程要求的演示视频或其他附件（如适用）。检查与教师实际要求一致；不将密码和数据卷直接打包进提交物。保留本机原始证据与正式数据库备份在独立目录，报告可引用脱敏摘要。最终确认提交版本Git SHA、完整文件清单、报告口径及课程个人字段后归档；尚未确认最终提交、视频录制或答辩成绩。

---

## 10. 原始交付与证据索引（用于交接）

### 10.1 历史交付包（聊天/本地保存的名称）

- `retailops_stage02.zip` 至 `retailops_stage10.zip`：数据库、接口、三端及正式事务验收；`retailops_stage11.zip`、`retailops_stage11_optimized.zip`、`retailops_stage11_csu_api_patch.zip`、`retailops_stage11_mcp.zip`：Agent异步与规则增强、学校API、MCP；`retailops_stage12_1.zip`、`retailops_stage12_1_dependency_fix.zip`、`retailops_stage12_2.zip`：部署与发布说明。
- `RetailOps_stage12_3_database_design_final.zip`、`RetailOps_data_dictionary_12_3.xlsx`、`retailops_stage12_4_architecture.zip`、`retailops_stage12_5.zip`、`学号-姓名-课程实践报告.docx`、`RetailOps_第12.7阶段_完整答辩资料.zip`：设计/事务/性能/课程材料。
- `RetailOps_测试开发专项实践方案.md`（另有Word版）、`retailops_qa_1a.zip` 至 `retailops_qa_1d.zip`、`retailops_qa_2.zip`、`retailops_qa_3.zip` 与 `retailops_qa_3_amount_fix.zip`、`retailops_qa_4a.zip` 与 `retailops_qa_4a_r07_final.zip`、`retailops_qa_4b.zip`、`retailops_qa_4c.zip`。
- `retailops_one_click_start.zip`：日常一键启动文件。以上是已交付历史包名，不代表文件都位于用户项目根目录；不需要从旧包重新安装。

### 10.2 证据定位表

| 证据 | 来源/位置 | 用途 |
|---|---|---|
| 需求/设计/推进方案 | 项目上传的三个Word文档及课程任务书 | 需求、设计与课程范围 |
| Stage10 原始结果 | `summary.json`、`summary(1).json`、`uvicorn.log`、`plan_before.json`、`plan_after.json`；`docs/performance/evidence/` | 连接池根因、并发/事务对账、历史SQL计划 |
| QA.1C | 上传 `pytest.txt`、`coverage.json` | 84 PASS及覆盖 |
| QA.2 | 上传 `concurrency_security.txt`、`agent_privacy.txt`、`coverage(1).json` | 并发/保密性与XFAIL |
| QA.3 | 上传 `pytest(1).txt`、`coverage(2).json`、`summary(2).json`、`review.csv` | 65 PASS、覆盖、真实模型自动结果；缺 `runs.jsonl` |
| QA.4A | 第5.5节实际Windows目录，上传 `pytest(4).txt`、`pytest(5).txt`、`results(3).xml` | R07诊断与最终通过；首轮可靠性统计来自用户提供终端输出 |
| QA.4B | 第6.3节Windows目录、上传 `qa_4b_results.zip` | 五阶段汇总、对账、资源采样、40份计划 |
| QA.4C | 第7.3节按本轮时间戳生成；尚未收到 | 当前待执行报告 |

其他历史 QA 执行目录的精确时间戳若本会话未提供，不猜测。可在 `E:\retail-ops-platform\tests\results\` 按阶段子目录查找。每次新交付/执行应打印实际完整 `pytest.txt`、`results.xml`、截图/Trace或性能报告路径，避免用户手工寻找。原始文件仅保存在本机，分享前脱敏。

### 10.3 方案审查依据与后续延续规则

- 课程任务书、《需求文档.docx》、《系统设计报告.docx》、《任务2_门店经营与数据分析系统_全链路完整推进方案_PostgreSQL版.docx》及课程实践报告。
- 原专项《RetailOps_测试开发专项实践方案.md》：测试层次、风险矩阵、F/D/Q/C/S/A/R/P/E用例、覆盖及缺陷管理、求职产出。
- 既有方案引用的审查方法：Proposal-Guard https://github.com/2802571705/Proposal-Guard ；research-idea-review https://github.com/saideao/research-idea-review 。采用证据校准、范围限定与反例审查，不引入额外防御性门禁，不宣称执行了独立双评审流程。
- 仓库提交、测试范围和原始报告是事实依据；未提供原始证据时标记缺失，不靠推测补齐。修改代码后验证直接受影响的业务及数据不变量，实际失败优先定位核心原因。

**最终接续点：QA.4C 尚待实际执行与验收；现有主业务与QA.4B结果无需重复。收到浏览器报告后，先解决真实失败与原计划关键缺项，再推进QA.5与最终归档。**
