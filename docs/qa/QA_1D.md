# QA.1D 经营统计与 SQL 自动化测试

## 基准与现状

- 专项方案 Q01—Q08。
- GitHub `main` 提交 `cceb7d98c757399b926ca52ffb559e99cba0821c`；核对 `hq_common.py`、`hq_analytics.py`、`hq_trend.py`、`sales_detail.py` 和初始 Alembic 迁移的 Git blob 与项目归档完全相同。
- QA.1A、QA.1B 用户确认 100 项通过。QA.1C 实际日志：84 passed、2 warnings、98.18s；Hypothesis 生成阶段 130 passing、0 failing、0 invalid。仅本机 QA.1C 后端语句覆盖 980/1919=51.07%，分支 81/438=18.49%，混合覆盖 45.01%。两个 warning 为 Alembic `path_separator` 弃用提示。D08 可选变异验证没有提供运行记录，不能声明通过。
- 本批 16 个测例尚未在实际 Windows QA 环境执行，不预填通过率。

## 文件与运行

解压到 `E:\retail-ops-platform`，只新增 `tests/qa/test_analytics.py` 和本说明。复用 QA.1A 的 `conftest.py`、QA.1B 的 `test_business_api.py`、QA.1C 的 `test_whitebox.py` 和 `test_database.py`，无需新依赖或重新构建镜像。确保 QA 数据库仍运行（5434、retailops_qa），不要在日常库运行。上一阶段已完成的测试不用重跑。

```powershell
cd E:\retail-ops-platform
$run = Get-Date -Format 'yyyyMMdd_HHmmss'
$out = "tests/results/qa_1d/$run"
New-Item -ItemType Directory -Force $out | Out-Null
$env:COVERAGE_FILE = "$out/.coverage"
.\.venv\Scripts\python.exe -m coverage run --branch --source=backend/app -m pytest tests\qa\test_analytics.py -v --tb=short --junitxml="$out/results.xml" 2>&1 | Tee-Object "$out/pytest.txt"
.\.venv\Scripts\python.exe -m coverage report -m
.\.venv\Scripts\python.exe -m coverage json -o "$out/coverage.json"
.\.venv\Scripts\python.exe -m coverage html -d "$out/coverage_html"
```

本批通过 QA.1C 的 TestClient 运行真实后端路由、ORM 和 PostgreSQL，因此 coverage 只统计本轮本机执行，不包含 Docker 中的前 100 项。此阶段不访问真实模型服务。测试数据仅写入 QA 库，按新门店和未使用的连续历史日期构造；不会删除历史 QA 数据。正常业务事实通过真实 API 产生，再调整合成数据时间戳；Q08 并发写入使用独立受控 SQL 事务构造报表输入，非支付 API 再次验收。历史记录用于指标边界测试，不是生产营业记录。

## 覆盖矩阵

| 编号 | 实例 | 核心判定 |
|---|---:|---|
| Q01 | 1 | 全品牌/两门店/零销量门店；仅已支付和已完成；金额、优惠、积分、半分客单价 |
| Q02 | 4 | 1/367/368 天及倒序；上海零点、截止次日零点；非法范围错误码 |
| Q03 | 1 | 三日趋势、中间空日、单店与全品牌、趋势和销售总览守恒 |
| Q04 | 1 | 同名单品与套餐按 ID 分组；重复订单行、COUNT DISTINCT、组件不重复算销量、逐页对账 |
| Q05 | 1 | 全门店分页、零销量门店、会员消费与最后支付、仅柜台归因、零业绩员工 |
| Q06 | 1 | 期内与期外发券、核销、GLOBAL 单店不可归属、零发券、空页 |
| Q07 | 3 | 阈值0/10/11、库存9/10/11、未上架商品、全品牌总计与单店分页 |
| Q08 | 4 | products/lines 两模式静态分页与独立明细聚合；总部/门店结果；并发新增订单提交前后单次响应一致性 |
| 合计 | 16 | 8 组方案场景 |

## 独立判定器

三日窗口内，A 门店首日订单：2X+1X+1Y+1套餐（X=1500、Y=1000、套餐=3500、组成2X+Y），原价9000分、券200分、积分15分、实付8785分。末日柜台单 X×1，实付1500分；B 门店末日实付1000分。另有 A 门店前后边界外已支付订单及未支付、取消订单，不应计入。A 门店两单原价10500、实付10285、客单价5143（5142.5 四舍五入）；品牌三单原价11500、实付11285。X 销售4件、6000分、2笔订单，而不是5条重复聚合或计入套餐组件；Y 销售1件、1000分；套餐销售1份、3500分。中间日补0。

优惠券本期发行3张、期末前核销1张，队列核销率33.33%；本期支付订单用券2张、成本400分。GLOBAL 品牌发券2张、核销2张、成本600分；单店发券及核销率为 null，单店成本300分。无发券时比率 null，而非0%。

Q08 单次响应的全量明细及总计由原始记录独立计算，跨 HTTP 分页只在静态场景对账。并发写入用 Barrier 协调读请求和事务提交，先明确检查未提交记录不可见，再检查提交后新增一笔99分订单、行项目及库存流水；竞争响应必须完全等于提交前或提交后事实。调度不保证提交发生在某条 SQL 的执行中间，单次通过不证明所有可能交错。不要为制造异常修改生产源码。

## 结果分析

预期收集 16 项；实际通过情况以 pytest 输出为准。每个失败先检查目标指标、测试输入及 SQL 事实，不能通过修改预期值掩盖真实缺陷。若失败可使用 `-k Q06` 等选定目标用例，查看其原始断言。完成后累计 200 个 pytest 测例（不含历史 C01—C05、Hypothesis 内部生成样本及可选变异测试）。

提交：

```powershell
git add tests/qa/test_analytics.py docs/qa/QA_1D.md
git commit -m "新增经营统计与SQL明细对账测试"
git push origin main
```

保留 `pytest.txt`、`coverage.json`、`results.xml` 于本机测试结果目录；无需提交原始日志、凭证或真实数据。下一阶段 QA.2 并发、安全与保密性，按 C06—C11 和 S 类方案推进。
