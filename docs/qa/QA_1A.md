# QA.1A｜接口与数据库自动化（第一批）

基准：专项方案 F01、F02、F03、F05、F12，RetailOps 课程设计已完成版本。新增 23 个 pytest 测例实例；当前仅已设计、编写与语法解析，未执行实际 HTTP/PG 测试。其余 F、D、Q 用例后续扩展，不能称 QA.1 全部完成。

## 1. 环境隔离（Windows PowerShell）

从项目根目录执行。使用原两个 Compose 文件，另建项目 `retailops_qa`、库 `retailops_qa`、用户 `retailops_qa`、宿主网页端口 5174、数据库端口 5434。原 Compose 的卷是项目作用域的 `retailops_pgdata`，因此 QA 卷为 `retailops_qa_retailops_pgdata`。若本机修改过原 Compose 的卷名/端口，以展开配置为准。不要复用真实 `.env`、日常库或学校密钥。

```powershell
cd E:\retail-ops-platform
if (-not (Test-Path .env.qa)) {
    $dbPassword = [guid]::NewGuid().ToString('N')
    $jwtSecret = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    @(
        'POSTGRES_USER=retailops_qa'
        "POSTGRES_PASSWORD=$dbPassword"
        'POSTGRES_DB=retailops_qa'
        'POSTGRES_PORT=5434'
        "JWT_SECRET=$jwtSecret"
        'WEB_PORT=5174'
        'LLM_API_URL='
        'LLM_BASE_URL='
        'LLM_API_KEY='
        'LLM_MODEL='
        'CSU_API_KEY='
        'CSU_MODEL='
        'DEEPSEEK_API_KEY='
        'DEEPSEEK_MODEL='
    ) | Set-Content .env.qa -Encoding ascii
}
# 当前专用终端中，使用 QA 文件值覆盖可能存在的同名进程环境变量。
Get-Content .env.qa | ForEach-Object {
    if ($_ -match '^([A-Z_][A-Z0-9_]*)=(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
    }
}
$qa = @('-p','retailops_qa','--env-file','.env.qa','-f','docker-compose.yml','-f','compose.deploy.yml')
$c = docker compose @qa config --format json | ConvertFrom-Json
$c.services.db.environment.POSTGRES_DB
$c.services.backend.environment.POSTGRES_DB
$c.services.mcp.environment.POSTGRES_DB
$c.services.db.ports | Select-Object host_ip,published,target
$c.services.frontend.ports | Select-Object host_ip,published,target
$c.volumes.retailops_pgdata.name
```

前三行库名均应为 `retailops_qa`，数据库映射 5434→5432，网页 5174→80，卷应为 `retailops_qa_retailops_pgdata`。不要直接输出完整展开配置（含密钥）。只有确认是隔离环境后才启动：

```powershell
docker compose @qa up -d --build
docker compose @qa ps -a
```

迁移服务正常退出码 0，其余四个服务运行。不执行原 seed.py；测试夹具直接构造最小受控初始事实。在 DBeaver 新建连接：127.0.0.1:5434，库名/用户名 retailops_qa，密码为 .env.qa 的 POSTGRES_PASSWORD。日常端口 5173/5433 不变。注意当前 PowerShell 的环境变量已经是 QA 值，日常服务的 Compose 命令应在另一个未修改环境的终端执行。

## 2. 运行真实业务自动化

```powershell
.\.venv\Scripts\python.exe -m pip install -r tests\qa\requirements.txt
$run = Get-Date -Format 'yyyyMMdd_HHmmss'
.\.venv\Scripts\python.exe -m pytest tests\qa\test_api.py -v --tb=short --junitxml="tests/results/qa_1a/$run/results.xml"
```

预期（不是已测结果）：23 个测例全部通过，无失败、跳过或错误。F01 1、F02 10、F03 1、F05 6、F12 5。若失败，保留 pytest 输出和 XML，不改断言去迎合当前错误。单独重跑真正失败的场景，例如 `-k F12`；通过时不需要额外小实验。首次完整运行即为本批正式验收。所有 fixture 创建唯一实体，保留 QA 记录用于复核；重复运行累积测试数据，不清库。原 `stage10_acceptance.py` 与历史记录不动。

## 3. 学习路线

- conftest.py：fixture 是测试依赖；client 是整个会话复用的 HTTP 客户端，db/user/make_product 按测例使用。`yield` 保证连接结束关闭。`db.transaction()` 只用于隔离库夹具，`expect` 校验 HTTP 状态、错误包及请求号。
- test_api.py：F01 等价类与重复注册；F02 边界值；F03 身份状态；F05 建单数量边界及不扣库存；F12 支付业务和奖励边界。`parametrize` 将输入/期望组合扩展成独立测例。SQL oracle 不调用生产 ORM 或支付函数。
- F12 固定 1500 分原价、200 分优惠、15 积分、库存3，预期1285分应付、12积分奖励、库存2、券已核销，支付1条、库存流水1条、积分流水2条。
- 不要直接对宿主 pytest 使用 `--cov` 来声称 Docker 后端覆盖率；服务器覆盖率需要后续专门对服务进程插桩。第一批为真实 API/DB 集成测试，不是单元测试。

## 4. 独立复核与缺陷定位

在 DBeaver 的 QA 连接中执行 `SELECT current_database();`，应为 retailops_qa。查阅订单与流水：

```sql
SELECT o.id, o.status, o.gross_cents, o.coupon_discount_cents,
       o.points_used, o.payable_cents,
       (SELECT count(*) FROM payments p WHERE p.order_id=o.id) AS payment_count,
       (SELECT COALESCE(sum(delta_qty),0) FROM inventory_ledger l WHERE l.order_id=o.id) AS stock_delta,
       (SELECT COALESCE(sum(delta_points),0) FROM points_ledger l WHERE l.order_id=o.id) AS point_delta
FROM orders o JOIN users u ON u.id=o.user_id
WHERE u.email LIKE 'qa-%@retailops.com'
ORDER BY o.id DESC;
```

对 F12 带券订单，预期 PAID、1500/200/15/1285、1条支付、库存净变动−1、订单积分净变动−3（余额15→12）。不同重复运行产生不同 ID；不要把累计数据量视为单轮结果。若接口失败，看 `docker compose @qa logs --tail 100 backend`；若断言失败，根据实际与预期定位业务问题；若 fixture ERROR，先定位数据准备或连接问题。

## 5. 保存与结束

保留 XML 与终端结果，不公开原始测试日志。Git 只提交新增测试代码与说明；原 `.gitignore` 已忽略 `.env.qa` 和 `tests/results/`。停止 QA 环境：`docker compose @qa stop`，保留独立数据卷。无需 `down -v`。

下一批：F04、F06–F11、F13–F26，随后 D01–D05、Q01–Q08；D06–D07 与 Agent 专项对齐，D08 可选。当前不加 CI 门禁、冒烟套件或额外测试平台。
