# QA.4B：Locust 混合负载、持续负载与 PostgreSQL 执行计划

## 范围与环境

对应原方案 P01—P04。当前仓库 467f714729593d24227a10888adf7430155336cd。只新增性能脚本及文档，不改动业务代码、已有测试或正式迁移。所有业务请求固定在 127.0.0.1:5174/api，SQL 固定在 5434 的 retailops_qa 或本次创建的 retailops_qa_perf_*。不使用外部 LLM。运行期间不操作其他 QA 测试及网页。P01—P03 会增加合成业务数据，保留用于对账；P04 仅使用临时库，结束后删除该临时库及容器中的临时备份。不要在日常库运行。

## 1. 恢复普通 QA 环境，安装 Locust

PowerShell：

```powershell
cd E:\retail-ops-platform
Get-Content .env.qa | ForEach-Object { if ($_ -match '^([A-Z_][A-Z0-9_]*)=(.*)$') { [Environment]::SetEnvironmentVariable($Matches[1],$Matches[2],'Process') } }
$qa = @('-p','retailops_qa','--env-file','.env.qa','-f','docker-compose.yml','-f','compose.deploy.yml')
docker compose @qa up -d --remove-orphans
.\.venv\Scripts\python.exe -m pip install -r tests\qa\performance\requirements.txt
```

不执行 down -v，不重新灌入种子数据。普通 QA Compose 会移除 QA.4A 的 qa-model，不需要再调用外部模型。

## 2. 执行负载

```powershell
$out = 'E:\retail-ops-platform\tests\results\qa_4b'
New-Item -ItemType Directory -Force $out | Out-Null
.\.venv\Scripts\python.exe tests\qa\performance\run_load.py --stage all 2>&1 | Tee-Object "$out\load.txt"
```

| 负载 | 虚拟用户 | 配置运行时间 |
|---|---:|---:|
| P01 常规 | 20 | 10分钟 |
| P02_20 | 20 | 5分钟 |
| P02_50 | 50 | 5分钟 |
| P02_100 | 100 | 5分钟 |
| P03 持续 | 20 | 60分钟 |

Locust 计时包含短暂爬升；每秒启动10个用户，结束允许35秒完成任务。阶段间有20秒冷却观测，另有账号构造、资源采样及对账时间。配置负载总计85分钟（不含以上开销）。也可分别执行 `--stage P01`、`--stage P02`、`--stage P03`，汇总文件分别为 `summary_P01.json` 等。不是先跑小实验，三个是正式测试场景。每个阶段单独 Locust 进程及统计，独立门店和 SKU，避免阶段间混用请求统计；账号在同批次复用、积分基线重新记录。数据库总体数据会随阶段增长，非严格相同快照；阶梯压力测试结果反映该本地环境和热点库存模型，不代表生产全门店容量。

任务权重：目录:建单并支付:总部销售查询 = 5:2:1，正常完整任务的请求权重预期 5:2:2:1；失败建单不发支付，所以实际比例以 CSV 为准。每笔订单单品1件、1500分，无优惠或积分抵扣，奖励15积分。每阶段1000万库存，无预期缺货。单个消费者账号由一个虚拟用户持有；所有消费者竞争同一 SKU，体现热点库存行锁，而不是分散库存。等待0.2–0.8秒。账户准备、登录和对账不计入 Locust 请求统计。

独立对账：每单商品快照、金额、支付条数、库存流水、积分流水；待支付单无支付副作用；全部库存变化与成功支付数匹配，每个消费者钱包与支付奖励匹配；成功响应的订单必须存在，支付确认必须确实提交。响应未确认但已提交的订单另计。压测错误与数据一致性分别判断。HTTP 4xx 业务拒绝/鉴权等被计为 business_reject，其他网络、5xx、协议异常计为 system_error；两类都不是成功。用请求总数、失败数、RPS、P50/P95/P99（毫秒）、资源曲线判断，不强制某个 TPS。P01/P03 建议 P95≤2000ms、系统异常率<1%；业务拒绝在本负载也不预期，须单独说明。Locust 非零退出码、错误率、未确认提交全部保留。脚本以业务一致性、请求证据完整性作为最终退出状态。没有完成时长或证据的阶段不能算完整执行。

每隔约10秒（外加采样开销）收集 pg_stat_activity 的客户端会话、活跃会话、idle in transaction、锁等待，以及 Docker stats CPU/内存/网络/块 I/O 和 backend PID1 RSS。连接数不是 SQLAlchemy pool.checkedout 的直接测量，不能据此认定池泄漏；容器内存不是进程 RSS。20秒冷却只给出短期回落证据，持续趋势需结合完整历史。无真实 LLM。

### 报告绝对路径

- `E:\retail-ops-platform\tests\results\qa_4b\load.txt`
- `E:\retail-ops-platform\tests\results\qa_4b\load\summary_all.json`（或各专项 summary_P01.json / summary_P02.json / summary_P03.json）
- 各阶段 `E:\retail-ops-platform\tests\results\qa_4b\load\P01\`、`P02_20\`、`P02_50\`、`P02_100\`、`P03\` 下：`summary.json`、`locust_stats.csv`、`locust_stats_history.csv`、`locust_failures.csv`、`locust_exceptions.csv`（Locust 生成时）、`report.html`、`locust.txt`、`resources.jsonl`、`outcomes.json`。
- 同阶段重跑覆盖该阶段同名报告，若要保留旧证据先复制到归档位置。

## 3. 执行 SQL 性能对照（不要与负载同时运行）

```powershell
$out = 'E:\retail-ops-platform\tests\results\qa_4b'
New-Item -ItemType Directory -Force $out | Out-Null
.\.venv\Scripts\python.exe tests\qa\performance\run_sql.py 2>&1 | Tee-Object "$out\sql.txt"
```

复用第10阶段全门店销售趋势 SQL（`hq_trend.py`）及原候选部分覆盖索引。创建临时数据库，从 QA 库 pg_dump --schema-only / pg_restore 复制结构，批量构造 10000、100000 条约束有效的 orders 样本（100个合成消费者、10门店、365日分布，约90%已支付，10%待支付）。仅用于 orders 单表查询，不是完整交易数据、不含支付/订单明细或流水，不作为业务一致性证据。每规模在相同1日/30日窗口进行基线和候选索引对照，使用独立 Python 规则计算每日报表真值。两组各5次 EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)，共40份执行计划。各组先执行真值校验查询预热；VACUUM ANALYZE 后保持数据不变，使用暖缓存对比，不声称物理冷缓存、生产时延或写入影响已验证。比较中位执行时间、计划时间、扫描方式、估计及实际行数、缓冲命中/读取、Heap Fetches、索引占用及创建时间。不强制关闭 seqscan，不改变正式库索引。

```sql
CREATE INDEX ix_orders_paid_at_cover ON orders(paid_at)
INCLUDE(id,payable_cents) WHERE status IN ('PAID','COMPLETED');
```

报告绝对路径：

- `E:\retail-ops-platform\tests\results\qa_4b\sql.txt`
- `E:\retail-ops-platform\tests\results\qa_4b\sql\summary.json`
- `E:\retail-ops-platform\tests\results\qa_4b\sql\10000_1d_before_plans.json` 等8个文件（规模10000/100000，1d/30d，before/after）。

P01—P04 是独立性能脚本，不产生 pytest.txt 或 results.xml。将整个 qa_4b 报告目录压缩上传（不包含 .env.qa）。当前仅完成源码、语法及 ZIP 检查，未实际执行性能测试；不能预先声称性能达标。
