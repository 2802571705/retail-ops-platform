# QA.2 共享资源并发、安全与保密性专项

## 1. 基准与范围

依据《RetailOps 测试开发专项实践方案》C06—C11、S01—S09。源码基准为 [e4c2721](https://github.com/2802571705/retail-ops-platform/tree/e4c272101a4a7ede10a6846073b3f3160f149d49)。复核了订单、认证、门店管理、Agent/MCP 源码；前四批测试文件与仓库 blob 哈希一致（规范化 CRLF 后）。用户确认 QA.1A—QA.1D 共 200 个 pytest 测例通过；不含第10阶段5项历史验收与 Hypothesis 内部样本。D08 可选变异测试尚无运行证据。

仅新增三个测试文件及本说明；不修改业务代码、既有测试、真实 `.env`、日常经营库或容器。所有业务写入为独立 QA 库内合成实体，不依赖旧测试结果。保留测试数据以便复核。不要并行运行其他 QA 套件；不要开启真实模型配置。

## 2. 操作（Windows PowerShell）

解压至 `E:\retail-ops-platform`。沿用之前 QA Docker（网页 5174、数据库 5434、数据库 retailops_qa）及现有虚拟环境；QA.1C 已安装的后端和测试依赖足够。若 QA 容器已停止，按 QA.1A 的方式恢复，不重新 seed。

### 2.1 真实 Docker 并发及权限测试（32个实例）

```powershell
cd E:\retail-ops-platform
$run = Get-Date -Format 'yyyyMMdd_HHmmss'
$out = "tests/results/qa_2/$run"
New-Item -ItemType Directory -Force $out | Out-Null
.\.venv\Scripts\python.exe -m pytest tests\qa\test_concurrency.py tests\qa\test_security.py -v -s --tb=short --junitxml="$out/concurrency_security.xml" 2>&1 | Tee-Object "$out/concurrency_security.txt"
```

`-s` 保留实际并发响应状态、路径、请求号和 Git 待审阅路径。不输出密码、密钥或登录令牌。不要对这一轮宿主机 pytest 直接统计 Docker 后端覆盖率。

### 2.2 本机真实 MCP 协议及模型出站测试（7个实例）

在同一 PowerShell 继续：

```powershell
$env:COVERAGE_FILE = "$out/.coverage"
.\.venv\Scripts\python.exe -m coverage run --branch --source=backend/app -m pytest tests\qa\test_agent_privacy.py -v -s -rxX --tb=short --junitxml="$out/agent_privacy.xml" 2>&1 | Tee-Object "$out/agent_privacy.txt"
.\.venv\Scripts\python.exe -m coverage json -o "$out/coverage.json"
.\.venv\Scripts\python.exe -m coverage report -m
```

本轮复用 QA.1C 的 `backend` 和 `client` 夹具，在 TestClient 内运行原始 FastAPI；另在临时回环端口启动真实 FastMCP Streamable HTTP 服务与本地 Chat Completions HTTP 替身。模型替身返回固定响应，生产代码仍构造真正的模型请求、调用 MCP、写运行及审计日志。所有凭证均为 QA 合成值，模型替身不调用学校或其他外部 API，不需改 `.env.qa`，不用启动额外手工服务。临时服务在夹具结束时关闭。

预期：第一轮 32 passed；第二轮 6 passed、1 xfailed（S06 当前已知隐私缺口）。如果未来已经修复该缺口，S06 可以通过；若其他失败，按实际结果定位，不修改断言来掩盖缺陷。XFAIL 不能记为安全验收通过。若 38 个通过且 S06 XFAIL，则累计 238 个 pytest 测例通过、1 个已知缺口；历史 200 项不重复执行。

## 3. 用例映射及判定

| 编号 | 实例数 | 真实验证 |
|---|---:|---|
| C06 | 2 | 两个反向 SKU 顺序订单争同一库存；另组第二 SKU 不足，两单均回滚。验证库存、订单、支付、积分、失败幂等键。 |
| C07 | 1 | 跨两个门店的两订单共享同一全局券，恰好一单支付，另一 COUPON_INVALID。 |
| C08 | 1 | 跨门店同钱包15积分，两笔90分订单各抵15、实付75、无奖励；一单成功，另一 POINTS_INSUFFICIENT，最终0分。 |
| C09 | 2 | 取消提交后才允许支付请求发出（确定分支）；另组真正无序并发，接受合法赢家。 |
| C10 | 2 | 同版本人工调价竞争；人工改价与待审调价建议批准竞争。价格版本仅加1，历史与审批审计一致；审批失败可有意提交 STALE。 |
| C11 | 2 | 同库存基线两个不同幂等键确认补货；销售与补货竞争。验证库存=初始+流水、每条入库审计及过期建议拒绝。 |
| S01 | 5 | 无令牌、过期、签名篡改、停用、有效令牌；敏感字段不回显。 |
| S02 | 1 | 本人读取与他人已知合成订单 ID 的读、支付、取消拒绝及无副作用。 |
| S03 | 13 | 6类跨店读取、4类跨店写入、3类角色边界。总部可读跨店订单，但不允许以消费者/柜台支付接口替他人付款。 |
| S04 | 4 | 真实 MCP：缺令牌/消费者/门店/总部；协议 isError、实际 SHOW transaction_read_only、独立审计及经营事实不变。 |
| S05 | 1 | 九工具两次运行（5+4），真实出站 JSON 四个请求；检查工具消息、合成账号/密码散列/JWT/模型密钥不出现在消息中、原始成本字段剔除、审计关联、模型授权头。 |
| S06 | 1 | 合成隐私标记是否原文发往模型并保存到 agent_runs.question；发现任一则 XFAIL，打印布尔证据。 |
| S07 | 1 | 固定模型请求未授权写入工具及带越权范围参数的合法工具，Host 拒绝、有效工具仍可执行；两门店经营事实不变。 |
| S08 | 2 | 查询特殊字符按字面匹配、合成 HTML 文本及长输入、错误响应不含合成凭证；Git 已跟踪非模板 .env 检查与历史证据路径清单。 |
| S09 | 1 | 注册附加角色不能提权；密码散列；消费者/门店/总部/公开商品接口的成本字段差异。 |
| 合计 | 39 | 32个真实 Docker 测例，7个本机真实后端与 MCP 测例。 |

## 4. 关键机制与真实证据边界

- C06/C07/C08：屏障只同步客户端发送，不保证 SQL 同时运行。使用不同订单及不同幂等键，失败订单支付、库存、积分流水为空、幂等标记不存在。C07/C08 通过跨店资源排除共同库存行的先行串行化。C09 的确定分支不是数据库锁队列排序实验，无序分支观测真实竞争结果。
- C10：上期销量5，本期6，当前库存2，现价1500分，候选1575分；另一合法人工改价1600分。人工先执行时建议 STALE 并返回409；审批先执行时人工请求版本冲突。审批的 STALE 写入属于正确业务副作用。
- C11：一日消耗6、目标7日、库存2，补货量40。两次确认仅一次生效；销售先执行时补货因基线变化拒绝（最终1），补货先执行时销售后最终41。不是采购系统或自动订货。
- S04/S05：本机 MCP 与 Docker MCP 使用相同源码，但本轮覆盖率仅记录本机进程；真实模型语义与反事实评测仍留 QA.3。S05 为结构化字段与合成凭证的观察验证，不是任意编码、任意输入的泄露证明。S06 没有既定脱敏需求，XFAIL 是风险记录，不断言已有合规违法。
- S08：只列本地 Git 已跟踪的历史证据路径，不自动扫描真实密钥或输出原始日志。提交公开项目之前需由用户在本机检查这些文件是否包含个人资料、真实凭证、真实数据或请求标识；如有密钥先轮换，不把内容发到聊天或公开 Git。浏览器 DOM 转义、前端构建产物与部署日志内容的完整复核留 QA.4；Git 历史未在本阶段自动改写。
- S07：替身验证确定性工具权限，不宣称模型语义、答案幻觉或提示词攻击全部通过；真实学校模型使用合成数据另在 QA.3 验证。

## 5. 失败定位

```powershell
.\.venv\Scripts\python.exe -m pytest tests\qa\test_concurrency.py -k C07 -v -s --tb=long
.\.venv\Scripts\python.exe -m pytest tests\qa\test_security.py -k S03 -v -s --tb=long
.\.venv\Scripts\python.exe -m pytest tests\qa\test_agent_privacy.py -k S05 -v -s --tb=long
```

真正的5xx、超时或死锁都属于待诊断故障，不允许被算作正常409。若需 Docker 后端日志，使用之前的 `$qa` 参数（仅 QA 项目）执行 `docker compose @qa logs --tail 150 backend`。先保留原始断言与请求号，再诊断代码或测试夹具。

## 6. 提交

```powershell
git add tests/qa/test_concurrency.py tests/qa/test_security.py tests/qa/test_agent_privacy.py docs/qa/QA_2.md
git commit -m "新增共享资源并发权限隔离与Agent保密性测试"
git push origin main
```

本次交付仅通过静态语法解析、用例数量核对和 ZIP 完整性检查。制作环境无真实 PostgreSQL、Docker、psycopg、MCP 等完整依赖，尚未执行新增测试，不虚构通过率、覆盖率或发现结果。下一步 QA.3 深入规则端到端、审批与补货、MCP 契约、LLM 错误及真实模型语义评测。
