# RetailOps · 连锁饮品门店经营与数据分析系统

> 面向连锁饮品门店的交易管理、总部经营分析与可审计智能决策平台。

**PostgreSQL 18 · FastAPI · React 19 · TypeScript · LangGraph · MCP · Docker Compose**

RetailOps 是数据库系统实践课程项目。系统围绕订单、支付确认、库存、优惠券与积分建立统一的关系数据库，并提供消费者、门店管理员、总部管理员三个业务入口。在此基础上，以 LangGraph 编排大模型经营分析，通过 MCP 调用标准化只读工具，以人工审批完成受控的价格和库存调整。

支付属于系统内部结算确认，不接入第三方真实资金扣款。当前部署面向本机课程展示与开发，不等同于已完成公网生产安全加固。

## 1. 功能概览

| 角色 | 主要能力 |
| --- | --- |
| 普通用户 | 注册与登录、门店及商品/套餐浏览、购物车、优惠券与积分、建单、支付确认、订单查询与取消 |
| 门店管理员 | 门店商品与套餐、价格与库存管理、会员与优惠券、柜台订单及履约、销售明细 |
| 总部管理员 | 门店/员工管理、销售趋势、门店/商品/会员/员工/促销分析、库存预警、销售明细、智能经营与调价审批 |

核心工程特性：

- 金额以整数分存储；订单保存成交商品、价格版本与组成 SKU 快照。
- 支付事务原子完成扣库、支付流水、优惠券核销及积分记账；支持幂等键和支付/取消状态竞争控制。
- PostgreSQL 行锁、条件更新与数据库约束共同保护业务一致性；FastAPI 异步信号量控制数据库访问准入。
- 经营统计以 `PAID` / `COMPLETED` 订单及 `paid_at` 为基础，采用 Asia/Shanghai 业务日；销售额与商品行原价金额口径区分。
- Agent 采用显式状态图和受限工具预算，九个经营工具经 MCP 发现及调用；模型不拥有业务写权限。
- 人工审批调价、确认实物到货后入库；价格版本、历史记录、工具轨迹和审计可追溯。

## 2. 系统架构

```mermaid
flowchart TD
    U[浏览器：三类角色] --> W[React / Nginx]
    W -->|/api| B[FastAPI：业务 API 与 Agent Host]
    B --> G[LangGraph 状态图]
    G -->|Chat Completions| L[兼容工具调用的大模型 API]
    G --> C[MCP Client]
    C -->|Streamable HTTP| M[MCP Server：九个只读工具]
    M --> D[(PostgreSQL 18)]
    B --> D
    B --> H[独立人工审批与入库接口]
    H --> D
    D --- V[持久化数据卷]
```

| 层次 | 技术及职责 |
| --- | --- |
| 前端 | React、TypeScript、Vite；Nginx 静态资源及反向代理 |
| 应用 | FastAPI、Uvicorn、JWT、RBAC、Pydantic |
| 数据 | SQLAlchemy、psycopg、Alembic、PostgreSQL |
| Agent | LangGraph、HTTPX、MCP Python SDK；模型接入通过环境变量统一配置 |
| 部署 | Docker Compose、内部服务 DNS、持久化 Volume |

## 3. 项目目录

以下展示最终工程的主要入口，历史阶段说明及增量脚本仍可保留用于追溯，不必重新执行。

```text
retail-ops-platform/
├── backend/
│   ├── app/
│   │   ├── api/                  # 订单、门店、总部、Agent 与 MCP 接口
│   │   ├── core/                 # 数据库、身份认证、模型配置
│   │   ├── models.py            # 核心业务 ORM
│   │   ├── admin_models.py      # 管理及审计相关 ORM
│   │   └── main.py              # FastAPI 应用入口
│   ├── alembic/                 # 数据库迁移
│   ├── requirements-deploy.txt  # 部署依赖唯一安装入口
│   └── Dockerfile
├── frontend/
│   ├── src/                     # 三端界面、API 客户端、智能经营页面
│   ├── public/                  # 商品图片等静态源资源（如有）
│   ├── package.json
│   ├── package-lock.json         # 依赖锁文件（应纳入版本管理）
│   ├── nginx.conf
│   └── Dockerfile
├── scripts/seed.py               # 仅用于新环境的初始业务数据
├── tests/stage10_acceptance.py    # 真实订单接口并发与事务验收
├── docs/                         # 数据库设计、SQL 对账、性能与发布说明
├── docker-compose.yml            # 原数据库服务与数据卷
├── compose.deploy.yml            # 完整应用部署扩展
├── .env.example                  # 公开环境变量模板
├── .gitignore
└── README.md
```

## 4. 快速启动

### 4.1 已有数据的环境

依赖 Docker Desktop / Docker Engine 与 Compose v2。保留项目原目录、Compose 项目名、数据库卷及真实 `.env`。已经完成第12.1阶段部署的环境无需再次执行任何初始化脚本。

```powershell
# 在项目根目录执行，复用原数据库卷。
docker compose -f docker-compose.yml -f compose.deploy.yml up -d --build
```

网页默认地址：[http://127.0.0.1:5173](http://127.0.0.1:5173)。接口文档：[http://127.0.0.1:5173/api/docs](http://127.0.0.1:5173/api/docs)。DBeaver 默认连接 `127.0.0.1:5433`，数据库名与用户名以现有 `.env` 为准。

> 不要用模板覆盖已有 `.env`，不要重跑 seed，不要改变 Compose 项目名或执行 `down -v`。停启或重建应用容器不会主动删除数据库卷。

### 4.2 全新部署（仅针对空库）

从最终源码仓库克隆后，在项目根目录操作。若目录中已有 `.env`，跳过复制步骤。

```powershell
Copy-Item .env.example .env
# 编辑配置：替换数据库密码、JWT_SECRET，以及可选的大模型密钥和模型 ID。
notepad .env
# 创建数据库、执行 Alembic 迁移并启动应用。
docker compose -f docker-compose.yml -f compose.deploy.yml up -d --build
```

首次部署只初始化数据库结构，不自动生成角色账号。需要初始数据时，**仅在新建的空业务库**中执行以下命令，交互式输入至少 8 字符的初始账号密码：

```powershell
docker compose -f docker-compose.yml -f compose.deploy.yml run --rm --no-deps --volume "${PWD}/scripts:/app/scripts:ro" backend python -c "import os,getpass,runpy; os.environ['DEMO_ADMIN_PASSWORD']=getpass.getpass('Initial account password: '); runpy.run_path('/app/scripts/seed.py',run_name='__main__')"
```

角色邮箱由当前 `scripts/seed.py` 中的 `identities` 决定。早期交付版使用 `demo.consumer@example.com`、`demo.store@example.com`、`demo.hq@example.com`；若发布者已按最终账号命名修改种子数据，则以实际源码和初始化输出为准。密码由部署者设置，仓库不提供真实账号密码。

原有运行库中的账号、商品及经营数据不属于公开仓库内容，不能靠重新 seed 恢复。

### 4.3 服务与配置

| 服务 | Compose 内部地址 | 宿主机入口 |
| --- | --- | --- |
| frontend | `frontend:80` | `127.0.0.1:5173`（默认） |
| backend | `backend:8000` | 由 Nginx `/api` 代理 |
| mcp | `mcp:8003/mcp` | 不发布宿主机端口 |
| db | `db:5432` | `127.0.0.1:5433`（默认） |
| migrate | 一次性 Alembic 服务 | 成功执行后退出 |

配置以根目录 `.env` 为准；完整变量见 [.env.example](.env.example)。`LLM_API_URL` 接受完整 Chat Completions 地址，`LLM_MODEL` 必须使用平台支持工具调用的准确模型 ID；没有模型密钥时，普通业务与确定性经营规则仍可使用，但智能问答不能调用模型。中南大学 API 需要合法授权与网络访问权限，第三方部署者应配置自己的服务。

### 4.4 维护

```powershell
# 查看服务状态（migrate 正常退出码为 0）。
docker compose -f docker-compose.yml -f compose.deploy.yml ps -a
# 查看智能经营与工具调用日志。
docker compose -f docker-compose.yml -f compose.deploy.yml logs -f backend mcp
# 停止服务，保留数据卷。
docker compose -f docker-compose.yml -f compose.deploy.yml stop
# 源码修改后重新构建。
docker compose -f docker-compose.yml -f compose.deploy.yml up -d --build
```

修改模型配置后执行 `up -d` 使 Compose 更新相关容器；修改商品图片或前端源码后需要重新构建前端。不要将 `.env`、备份或带真实数据的日志上传到公开仓库。

## 5. 关键业务设计

### 5.1 支付事务与库存并发

订单建立时保存价格及商品快照，库存仅在支付确认成功时扣减。支付与取消操作竞争同一订单状态，幂等键防止重复提交。事务发生异常时库存、积分、优惠券及支付等写入全部回滚。

```mermaid
flowchart LR
    P[待支付] -->|支付事务成功| A[已支付]
    P -->|取消成功| C[已取消]
    A -->|门店履约| F[已完成]
```

### 5.2 Agent 与 MCP

模型通过 Function Calling 选择工具，LangGraph 管理执行循环，MCP Client 通过标准协议访问服务端。MCP Server 使用 JWT 和总部角色校验并执行固定只读查询；业务查询事务与审计写入分离。人工批准价格建议、确认实物到货入库使用独立的业务 API。

| 工具 | 作用 |
| --- | --- |
| `get_sales_summary` | 销售汇总 |
| `get_store_performance` | 门店业绩 |
| `get_low_stock_products` | 低库存查询 |
| `get_product_sales` | 商品及套餐销量 |
| `get_promotion_effect` | 促销效果 |
| `get_sku_sales` | 门店 SKU 销售与库存消耗 |
| `get_replenishment` | 补货建议 |
| `get_pricing_candidates` | 差异化调价候选 |
| `get_price_change_history` | 价格变化及效果观察 |

补货和调价数字由数据库事实与确定性规则计算，模型负责理解问题、选择工具和解释结果。销量变化及库存覆盖天数等指标是规则依据，不代表已证明的因果价格弹性。实际调价需通过人工审批和版本、边界、毛利、冷却期等校验。

## 6. 事务验收与性能

2026-11-27 的真实订单接口验收：C01（100单争1件）、C02（100单争50件）、C03（提交异常回滚）、C04（支付/取消竞态）、C05（幂等）全部通过。

| C02 指标 | 优化前 | 优化后 |
| --- | ---: | ---: |
| 并发 HTTP 请求数 | 100 | 100 |
| 支付成功 | 50 | 50 |
| 库存不足 | 10 | 50 |
| HTTP 500 | 40 | 0 |
| P50 | 31231.716 ms | 1003.765 ms |
| P95 | 31549.658 ms | 1407.857 ms |

优化采用单 worker 下的异步数据库访问准入（12），不降低客户端并发请求数。结果仅适用于本次本机验收环境，不是生产容量承诺。SQL 候选索引在203条订单的样本中仍未改变顺序扫描计划，因此未加入正式迁移。详见 [性能记录](docs/PERFORMANCE.md)。

需要复现历史验收时，按 [依赖管理](docs/DEPENDENCIES.md) 建立本机 Python 环境，保持宿主机数据库可访问。以下脚本会创建独立验收数据库，使用正式 FastAPI 订单端点，不会重置日常业务库；验收库与原始证据留在本地。

```powershell
.\.venv\Scripts\python.exe tests\stage10_acceptance.py
```

该脚本为第10阶段的订单、报表与事务验收，不代替 Agent/MCP 或完整容器部署联调。DBeaver 可使用 `docs/stage10_reconcile.sql` 及 `docs/stage11_mcp_audit.sql` 对账，按实际范围选择查询参数。

## 7. 常见问题

| 现象 | 处理 |
| --- | --- |
| Docker Hub token 请求超时 | 配置 Docker Desktop 的网络代理，确认基础镜像可下载 |
| 依赖清单缺失 | 使用最终 Dockerfile 与 `backend/requirements-deploy.txt`，不要回退到分阶段安装方式 |
| 网页无法连接 | 查看 `ps -a` 和 backend/frontend 日志；确认宿主机端口未被旧 Vite 进程占用 |
| MCP 工具无法调用 | 查看 backend/mcp 日志，确认内部服务地址和两服务的 JWT_SECRET 一致 |
| 大模型调用失败 | 确认 API URL、密钥、模型 ID、工具调用能力及网络权限；不要在日志或截图中暴露密钥 |
| 已有数据不见 | 停止进一步写入，检查原项目名和数据库数据卷；不要重新 seed 或删除原卷 |

## 8. 开发与发布

- [依赖管理与可复现环境](docs/DEPENDENCIES.md)
- [GitHub 发布准备与数据保护](docs/PUBLISHING.md)
- [数据库设计资料](docs/02_database_design.md)
- [E-R 图 Mermaid 源文件](docs/02_ER_core.mmd)

新增及修改代码使用中文注释和 Docstring；变量、类、函数、API 和数据库字段保持规范英文命名。现有业务源码不做无关重构。

项目当前完成本机 Docker Compose 部署（由项目使用者确认）。源码公开前需确认课程作品权属、第三方素材授权及拟采用的开源许可证；未确认前不宣称已采用某个开源许可证，也不将真实数据库或密钥随仓库发布。

## 9. 测试开发专项与验收证据

2026-12-09 分阶段验收快照（不是单次全量CI）见 [QA总报告](docs/qa/QA_FINAL_REPORT.md)、[需求追踪矩阵](docs/qa/TRACEABILITY_MATRIX.csv) 与 [缺陷台账](docs/qa/DEFECT_REGISTER.md)。

- 分阶段累计333 PASS、2 XFAIL（最后1项E02-05由项目使用者确认复测通过）；QA.4C共20项自动化用例确认通过，包括基础9项、三端混合交易与SQL对账、5项异常恢复、四组Chromium/Firefox兼容性、独立Docker部署及重启持久化。原始复测XML及证据由项目使用者保存。
- 85分钟Locust负载：248,017个HTTP请求、49,799笔模拟支付、请求失败0、五阶段对账一致；100用户阶段84.01 RPS、P95 1.3秒。详见[性能报告](docs/qa/PERFORMANCE_REPORT.md)，仅代表历史本机QA环境。
- 固定模型评测68/69自动通过，人工语义复核待完成；见[Agent评测报告](docs/qa/AGENT_EVAL_REPORT.md)。已知限制及E04真人验收未执行项均单独记录，不宣称生产级认证。
- 独立部署验证基线为 `dfbaf3f461ef577cb64858f07b99183141e2dbce`；本机原始证据不随公开仓库分发，脱敏摘要见 [证据索引](docs/qa/EVIDENCE_INDEX.md)。
