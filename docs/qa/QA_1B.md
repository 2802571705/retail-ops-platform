# QA.1B｜完整业务接口自动化

基准：专项方案 F04、F06–F11、F13–F26；业务契约以已核对的 GitHub d11c037 源码及第02–06阶段实现为依据。QA.1A 的23个测例已由使用者确认通过，本阶段新增77个实例（21组），尚待本机执行。两阶段合计100个 pytest 实例，不包含历史 C01–C05，也不等于100项需求全部验证通过。

## 1. 安装和运行

将 ZIP 解压到 `E:\retail-ops-platform`。只新增 `tests/qa/test_business_api.py` 与本文件。保留 QA.1A 的 `conftest.py`、`test_api.py`、`requirements.txt`。不安装新依赖，不修改业务源码，不重新 seed，不删除数据卷。

若 QA 容器仍运行，直接在项目根目录运行第2节。如果已经停止，使用原 QA PowerShell（已有 `$qa` 变量）执行 `docker compose @qa up -d`。若重新打开 PowerShell，先恢复 QA 环境变量及 Compose 参数：

```powershell
cd E:\retail-ops-platform
Get-Content .env.qa | ForEach-Object {
    if ($_ -match '^([A-Z_][A-Z0-9_]*)=(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
    }
}
$qa = @('-p','retailops_qa','--env-file','.env.qa','-f','docker-compose.yml','-f','compose.deploy.yml')
docker compose @qa up -d
```

该窗口只用于 QA。测试仍访问 127.0.0.1:5174/api 与 5434/retailops_qa，复用 QA.1A 的独立连接夹具。不要使用日常环境的 5173/5433。

## 2. 正式执行

```powershell
cd E:\retail-ops-platform
$run = Get-Date -Format 'yyyyMMdd_HHmmss'
.\.venv\Scripts\python.exe -m pytest tests\qa\test_business_api.py -v --tb=short --junitxml="tests/results/qa_1b/$run/results.xml"
```

预期收集77个实例。若全部通过，可执行两个业务套件的完整回归（共100个实例）：

```powershell
$run = Get-Date -Format 'yyyyMMdd_HHmmss'
.\.venv\Scripts\python.exe -m pytest tests\qa\test_api.py tests\qa\test_business_api.py -v --tb=short --junitxml="tests/results/qa_business/$run/results.xml"
```

## 3. 场景与实例数

| 方案编号 | 场景 | 实例 |
|---|---|---:|
| F04 | 门店、商品、套餐目录与可售数 | 1 |
| F06 | 购物项列表长度、单品/套餐 ID 组合、类型与版本 | 10 |
| F07 | 旧价格版本拒绝与刷新建单 | 1 |
| F08 | 套餐价格和组成历史快照 | 1 |
| F09 | 优惠门槛与折扣封顶 | 4 |
| F10 | 券归属、范围、时间、模板与持券状态 | 9 |
| F11 | 积分余额与折后金额边界 | 8 |
| F13 | 取消及非法状态转换 | 1 |
| F14 | 履约及同键重放 | 1 |
| F15 | 支付前依据变化及事务回滚 | 6 |
| F16 | 柜台订单、员工关联及线上单支付限制 | 1 |
| F17 | 门店商品挂接 | 1 |
| F18 | 价格上下限、成本、版本与历史 | 7 |
| F19 | 套餐长度、数量、组成、编辑及版本 | 9 |
| F20 | 库存调整边界与幂等 | 4 |
| F21 | 会员范围、积分调整与流水 | 4 |
| F22 | 优惠券模板创建及编辑 | 1 |
| F23 | 发券条件与幂等 | 5 |
| F24 | 总部门店及员工账号管理 | 1 |
| F25 | 订单列表分页与响应契约 | 1 |
| F26 | 本人权益与核销后的状态 | 1 |
| 合计 | 21组 | 77 |

每个实例可有多次 HTTP 操作和多条数据库断言。F10 使用相对当前时间至少一天的有效/未开始/已过期数据，不在真实时钟上碰运气。`now == ends_at` 精确等值及 `now == starts_at` 留在 QA.1C 可控时钟白盒测例中，当前不宣称覆盖。

## 4. 源码阅读顺序

1. `make_actor`：使用本轮独立消费者的密码哈希建立测试专用身份；管理员令牌由真实登录 API 获取。身份初始化不是被测管理 API；F24 专门验证真实组织管理接口。每个测试的实体均独立，不依赖固定数据库 ID 或历史测试结果。
2. `write`：复用 expect/auth/key；默认新幂等键，只有重放显式复用。遇到业务拒绝同时核对数据库事实与失败键是否残留（相关测例）。
3. `test_F10_coupon_decision`：判定表，每次只改变一个决定条件；先记录券状态、库存、积分、订单数，再建单。有效券正常抵扣，无效券不产生新订单。
4. `test_F08_bundle_snapshot`：先建两份含2X+1Y的套餐，再改价和组成；支付时仍消费4X+2Y，支付金额7000分。
5. `test_F15_bundle_component_unavailable`：支付前使第二个组件下架；验证所有库存和订单事实不发生部分提交。与历史 C03 提交异常不同，本例验证真实业务校验失败。
6. `test_F14_completion_transitions`：待支付不能履约；已支付可履约；同键重试返回完成状态且不重复写入；新键重复履约409。
7. `test_F20_stock_adjustment`：独立库存5件，调整-6/-5/0/+1；相同键相同参数只产生一次流水，相同键异参409。

## 5. 失败定位与回归

如果 F10 失败：

```powershell
.\.venv\Scripts\python.exe -m pytest tests\qa\test_business_api.py -k F10 -v --tb=long
```

查看业务容器日志（在 QA 窗口）：

```powershell
docker compose @qa logs --tail 150 backend
```

先确定具体用例、前置事实、预期和实际差异，再决定是契约误解、夹具问题还是业务缺陷。不要通过放宽断言让测试通过。仅提交脱敏信息，不提交 .env.qa 或真实令牌。

通过后提交：

```powershell
git add tests/qa/test_business_api.py docs/qa/QA_1B.md
git commit -m "补充门店总部业务接口与订单状态自动化测试"
git push origin main
```

下一阶段 QA.1C：PostgreSQL 约束、迁移、金额/库存属性、幂等白盒分支、确定性规则及实际后端代码覆盖率。未执行的 D/Q/C/S/A/R/P/E 等套件仍为待实施。当前交付只做语法解析与静态实例数检查，无 Docker/PostgreSQL 实际运行环境；不能把77或100个预期通过写成结果。
