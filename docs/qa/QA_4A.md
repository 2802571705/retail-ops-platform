# QA.4A｜可靠性与恢复测试

基准：GitHub `bc3d9218029955b1537704747f03d218b2a2f444`，沿用 QA.1A–QA.3。原专项方案 R01–R08。本轮新增 11 个 pytest 实例，尚未实际运行；R06 若观察到旧 run 仍 RUNNING，记 XFAIL，不计通过。此前 S06 仍独立保留。QA.4B 负载/SQL、QA.4C 浏览器/验收随后实施。

## 操作

只在 Windows 项目根目录 `E:\retail-ops-platform` 的 QA 专用 PowerShell 操作。不要并行运行其他 QA 测试、不要访问正式 5173/5433，不要执行 down -v。测试将有意中断 QA backend/db/mcp；R07 备份含 QA 数据，勿公开转储文件。不要改正式 .env。

```powershell
cd E:\retail-ops-platform
Get-Content .env.qa | ForEach-Object {
    if ($_ -match '^([A-Z_][A-Z0-9_]*)=(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
    }
}
$qa = @('-p','retailops_qa','--env-file','.env.qa','-f','docker-compose.yml','-f','compose.deploy.yml')
$rel = $qa + @('-f','compose.qa.reliability.yml')
# 新增容器内可控模型，同时仅改变 QA backend 的模型配置。
docker compose @rel up -d --build
$run = Get-Date -Format 'yyyyMMdd_HHmmss'
$out = "tests/results/qa_4a/$run"
New-Item -ItemType Directory -Force $out | Out-Null
.\.venv\Scripts\python.exe -m pytest tests\qa\test_reliability.py -v -s -rxX --tb=short --junitxml="$out/results.xml" 2>&1 | Tee-Object "$out/pytest.txt"
```

测试期间模型不使用学校 API，Compose 增量配置指向 qa-model:8080，仅容器网络可访问。测试无需新增 pip 依赖。故障后的业务可用性由真实目录/支付/问答验证。不得并行运行本套件或其他 QA 程序。恢复测试若未观察到指定阶段应失败，不得宣称已验证。建议恢复目标 60 秒，不以此设置全局通过门槛。

完成后恢复原 QA 部署（同一终端）：

```powershell
docker compose @rel stop qa-model
docker compose @qa up -d --remove-orphans
```

仅清除同一 QA 项目的孤立模型容器，不删除 QA 数据卷。不要把 `$qa` 用于日常经营环境。

## 证据与判定

| ID | 实例数 | 实施 | 核验 |
|---|---:|---|---|
| R01 | 1 | HTTPX BaseTransport 发出真实支付请求，完整接收 HTTP 200 后有意抛 ReadError | 原幂等键重试；订单1285分，支付1条，库存3→2，积分15→12，券核销一次。不是物理网络丢包测试。 |
| R02 | 1 | QA payments 临时 BEFORE INSERT trigger，独立会话持有 advisory lock；观察 pg_locks NOT granted；stop -t 0 backend 后释放锁 | 支付尚未提交；独立连接核对订单、券、库存、积分及 marker；停止后数据库连接退出，断言回滚；删除自建 trigger/function 后启动并同键支付。 |
| R03 | 1 | 停止 QA PostgreSQL，读取已付订单，启动 DB | 停机请求不得伪成功，已提交与待支付事实保留，待支付订单可正常支付。记录启动命令至首笔成功交易时间，不是断电或高可用测试。 |
| R04 | 1 | 停 MCP，实际 Agent 问答与目录、支付、规则查询 | MCP_UNAVAILABLE，普通订单支付正确；重启 MCP 后使用容器内模型完成真实工具查询。 |
| R05 | 4 | HTTP 429、500、坏 JSON、真实 HTTP 读取超时（模型替身延迟32秒，Host超时30秒） | FAILED 和正确错误码，业务快照不变，释放 advisory lock，后续正常问答成功。 |
| R06 | 1 | 本地模型暂停，确认 RUNNING 已提交且全局锁占用，再终止 QA backend | 重启后新问答成功、业务事实不变、槽位释放；旧 run 若仍 RUNNING 则 XFAIL，属于明确恢复缺口。进程终止测试不是浏览器取消语义测试。 |
| R07 | 1 | pg_dump -Fc，pg_restore 到随机独立库 | 全部 public 表逐表行数及顺序无关的行内容摘要、列定义、业务约束、索引、序列状态一致；PostgreSQL 18 的 NOT NULL 在 information_schema.columns.is_nullable 中比较，不重复比较 pg_constraint 的 contype=n 系统目录记录（升级前后目录表示可能不同）；记录备份和恢复+校验耗时；临时转储和恢复库仅测试结束时删除。未验证自动备份、PITR 或灾备 SLA。 |
| R08 | 1 | 2条实际问答暂停模型响应；第三请求发送；释放后一个正常一个429失败；另以独立会话占满两槽验证拒绝 | 真实 pg_locks 观测2槽；第三请求在观察点未完成且未建 run；恢复后第三成功；全部锁释放；外部会话占满时 HTTP429 AGENT_BUSY；最终可用。客户端发出第三请求不能严格证明到达某个内部 await，独立占槽验证确定的全局拒绝路径。 |

合计 11；预计 10 PASS、1 XFAIL（R06 取决于实际观察）。如 R06 正常修复并记录 FAILED，则 11 PASS。此前 QA.3 的错误金额判定器修正不涉及生产源码。

## 失败分析

- R02 不得在未观察到精确锁等待时宣称提交前退出；若异常中止留下 `qa_pause_*` 临时 trigger/function，只在 QA 库中核对对象后删除对应对象。不要删除原业务约束或重建库。
- R03 数据库断开后原 psycopg 会话失效，使用新连接核对；不能通过重新初始化数据来恢复。
- R05 读取超时包含真实30秒等待，是故障注入本身。
- R06 旧 RUNNING 记录保留以作为缺陷证据，无人工改状态来让测试通过；当前恢复需求尚未实现，后续如增加补偿机制应重新测试。
- R07 比较静止数据集，不允许其他客户端写入；摘要为工程一致性判定，不是密码学证明。
- 可用 `docker compose @rel logs --tail 100 backend mcp qa-model` 定位错误。日志仅本地审阅，发送前脱敏。

## 提交

```powershell
git add compose.qa.reliability.yml tests/qa/test_reliability.py tests/qa/reliability_model.py docs/qa/QA_4A.md
git commit -m "新增真实容器故障注入与数据库恢复测试"
git push origin main
```

用户实际完成后保留 pytest.txt、results.xml；暂不重复 QA.1–QA.3 已通过的 303 项。当前环境未能运行 Docker/PostgreSQL，代码仅静态检查；预期结果不作为实测。
