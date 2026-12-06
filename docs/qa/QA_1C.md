# QA.1C 数据库约束、白盒覆盖与属性测试

## 1. 范围和证据

依据《RetailOps 测试开发专项实践方案》D01—D08、QA.1A/1B 实际测试源码、仓库基准 d11c037 的 Alembic、orders、agent_metrics、agent_graph。四份对应源码的 Git blob 与已有仓库记录一致。本次新增 84 个 pytest 实例；其中 5 个为 Hypothesis 属性测试实例，正常运行的计划预算为 130 个生成样本及 D04 的 2 个显式边界例（实际数量以统计报告为准）。历史 100 个业务测例不变。D08 是可选专项，不计入 84 个实例。未运行新增用例之前不能将任何预期写成通过。

| 编号 | 目标 | pytest 实例数 | 主要断言 |
|---|---|---:|---|
| D01 | 23 表代表性数据库约束 | 38 | SQLSTATE 23503/23505/23514；目标语句失败，保存点回滚 |
| D02 | 全新空库迁移及结构比对 | 1 | 23+1 表、176字段、23PK、39FK、12UK、68CHECK、45业务索引；字段类型/可空性/identity、现有QA结构与新库定义；重复升级不改变空库结构或业务数据 |
| D03 | 金额、优惠券与积分属性 | 3 | 合法40个生成样本；余额不足/金额不足各20个；独立整数计算、支付、流水与回滚 |
| D04 | 多行订单与重叠SKU库存属性 | 2 | 正常/缺货各25个生成样本及1个显式边界例；Counter、库存及流水；部分扣减回滚 |
| D05 | 幂等键内部逻辑 | 1 | 同 actor/scope/key、规范化哈希、异参、进行中、缺资源、跨 actor/scope 及回滚后重取 |
| D06 | 确定性调价规则 | 19 | 正负价格、无成本、±10%、20%毛利、价格上下限、24h冷却 |
| D07 | LangGraph 执行分支 | 8 | 正常总结、无证据、空回答、失败工具、轮次/调用上限、超预算响应补齐 |
| F10补充 | 优惠券精确时钟 | 12 | 起止时刻前/等于/后1微秒；建单读取及支付锁定两个路径 |
| 合计 | 本次自动化 | 84 | D08 可选独立变异验证 |

D01 不是穷举所有 142 个约束；覆盖每张表至少一个代表性约束和高风险复合约束。直接构造的 DDL 事实仅用于验证约束（不代表业务接口允许任意状态），外层事务回滚，标识序列可能前进。D02 使用随机命名 `retailops_qa_migration_*` 新库，完成后删除该新库，保留原 QA 数据库与数据卷。第12.3阶段 `docs/database/schema_manifest.json` 是依赖的基准文件，不能用 ORM 代替。若存在额外手工索引或结构变更，结构差异测试将如实失败，先核实差异而非擅自删除对象。

## 2. 环境和安装

在项目根目录运行；QA PostgreSQL 已启动时无需重建或重启容器。仍使用 127.0.0.1:5434/retailops_qa，`.env.qa` 中的用户名、密码、JWT。原有100个 HTTP 测例仍使用 5174/api。新 `test_whitebox.py` 覆盖率测试在本机 Python 进程通过 FastAPI TestClient 执行实际 app、路由、依赖、SQLAlchemy 和 QA PostgreSQL；不是网络端到端测试，不经过 Nginx 或 Docker 后端，模型和工具仅 D07 使用确定性替身。不会调用学校模型。需已有后端依赖，Windows 不直接使用 Linux 导出的 requirements-lock.txt。

```powershell
cd E:\retail-ops-platform
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-deploy.txt -r tests\qa\requirements-whitebox.txt
```

如果 QA 环境已停止，在专用终端按 QA_1A.md 第4节加载 `.env.qa` 和 `$qa`，执行 `docker compose @qa up -d`。不运行 seed.py；不使用日常业务库。

## 3. 执行与收集证据

```powershell
$run = Get-Date -Format 'yyyyMMdd_HHmmss'
$out = "tests/results/qa_1c/$run"
New-Item -ItemType Directory -Force $out | Out-Null
$env:COVERAGE_FILE = "$out/.coverage"
.\.venv\Scripts\python.exe -m coverage run --branch --source=backend/app -m pytest tests\qa\test_database.py tests\qa\test_whitebox.py -v --tb=short -o junit_family=xunit1 --hypothesis-seed=20261206 --hypothesis-show-statistics --junitxml="$out/results.xml" 2>&1 | Tee-Object "$out/pytest.txt"
```

先关注实际断言、FAILED/ERROR 与 Hypothesis 反例。无论是否通过都可导出覆盖率报告（失败后的覆盖率只是部分执行）。

```powershell
.\.venv\Scripts\python.exe -m coverage report -m
.\.venv\Scripts\python.exe -m coverage html -d "$out/coverage_html"
.\.venv\Scripts\python.exe -m coverage json -o "$out/coverage.json"
Invoke-Item "$out/coverage_html/index.html"
```

计划验收：84 passed；D01 记录约束名及 SQLSTATE；D02 结构比对通过；D03/D04 无未解释反例；D07 不调用真实模型；覆盖率报告存在并记录遗漏的语句/分支。覆盖率只属于本轮实际执行的本机后端路径。报告包含尚未执行的权限、报表、MCP 及其他业务代码，不要求全项目 90%；后续根据风险解释缺口。coverage.py 的 branch 是控制流弧覆盖，不等于每个布尔子条件的独立覆盖，更不是完整路径覆盖。对 D06 的布尔条件靠判定表和边界实例补足。

若需单独复现：

```powershell
.\.venv\Scripts\python.exe -m pytest tests\qa\test_database.py -k D02 -v --tb=long
.\.venv\Scripts\python.exe -m pytest tests\qa\test_whitebox.py -k D04 -v --hypothesis-seed=20261206 --hypothesis-show-statistics
```

## 4. D08（可选，正式变异测试）

D04 正常通过后，可以用真实库存边界变异验证测试是否能发现缺陷：将 `>= qty` 改为 `> qty`。脚本仅复制 `backend/app` 到临时目录，在临时副本上先执行原实现，再修改一个谓词，重跑同一个 D04 正常库存属性测例。原实现必须通过；变异必须由于本应支付成功却返回 OUT_OF_STOCK 而失败。任意导入错误或其他断言失败不算杀死变异。不修改业务源码、Git分支、运行容器。

```powershell
.\.venv\Scripts\python.exe tests\qa\run_mutation.py
```

记录 baseline.xml、mutant.xml；这是一个选定的非等价变异，不是全项目变异得分。变异运行中的失败为预期证据，不要把它当成原系统故障。无需为这一项增加新的 CI 或质量门禁。

## 5. 分析方法

- D01：约束拒绝的准确错误码：23505 唯一/主键，23503 外键，23514 CHECK。内层保存点回滚后外层夹具回滚。
- D02：表名/字段类型/可空性/identity 与第12.3阶段清单比较；约束与索引数量及显式索引名核对；新库与现有QA库实际目录的字段默认值、约束定义及索引定义比较。重复 upgrade 不产生业务记录；不是备份恢复测试。
- D03：独立期望 `gross=price*qty; discount=min(coupon,gross); payable=gross-discount-points; earned=payable//100`。验证支付、库存、积分流水；生成失败后 Hypothesis 缩减输入，保留 seed、实际反例及重现信息。关闭函数级夹具警告只因复用连接/工厂，每个例子独立构造业务对象。
- D04：从输入计算 SKU Counter，而不是读取订单组件后再把实际值当作预期。重复单品及套餐共享同一 SKU；Y 缺一件时断言 X 的先前扣减也被撤销。
- D05：直接调用生产 claim_key 和真实 PostgreSQL；测试同一事务内部逻辑和回滚；C05 仍是跨连接、真实并发提交的证据。
- D06：旧价2000，建议2100，毛利率恰好20%时成本1680；成本1681则不足。变化幅度10%和冷却24小时都包含等号。
- D07：固定模型返回序列和工具结果，测试真正运行的 LangGraph；不声称真实模型语义准确或 MCP 传输已测试。
- F10精确时间：固定 starts_at 和 ends_at，测试模块 datetime.now；实际数据库记录不需要等待到期；该测例直接检查 coupon_discount，而不是声称完整支付时间竞态已经测试。

新增用例写入独立QA库的合成账号、订单、商品保留供追溯（D01与D02除外）；不要将原始报告和真实环境密钥公开提交。

## 6. Git 与下一阶段

```powershell
git add tests/qa/test_database.py tests/qa/test_whitebox.py tests/qa/requirements-whitebox.txt tests/qa/run_mutation.py docs/qa/QA_1C.md
git commit -m "新增数据库约束迁移白盒覆盖与属性测试"
git push origin main
```

待 QA.1C 实际结果确认后，进入 QA.1D（Q01—Q08）：经营指标、时区边界、分页聚合、流水对账及 SQL 执行计划。保留历史业务套件，不增加无关小实验。
