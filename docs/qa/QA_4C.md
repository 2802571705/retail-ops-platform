# QA.4C：Playwright 三角色端到端测试

## 1. 测试目标

基于 RetailOps 当前 React + TypeScript 前端和 FastAPI 真实接口，使用 Chromium 完成消费者、门店管理员、总部管理员三类角色的浏览器端到端业务旅程。测试不 Mock 业务 API，不使用假响应；账号与初始商品通过受控 SQL 写入独立 `retailops_qa`，业务操作全部经浏览器和现有 FastAPI 接口完成。

本阶段只使用 QA 数据库 `retailops_qa`（本机端口 5434），不连接日常经营数据库，不修改业务源码或 Alembic 迁移。

## 2. 覆盖场景

| 编号 | 场景 | 核心验收 |
|---|---|---|
| UI01 | 消费者注册与登录 | 页面注册、账号创建、登录、角色路由 |
| UI02 | 门店商品与套餐管理 | 商品读取、创建套餐、组成 SKU 保存 |
| UI03 | 门店库存管理 | 库存调整、调整结果回显 |
| UI04 | 消费者套餐交易 | 浏览套餐、建单、支付、订单快照、积分 |
| UI05 | 会员与积分 | 本店消费会员查询、积分调整 |
| UI06 | 优惠券 | 创建门店券、发放给会员、消费者使用 |
| UI07 | 订单取消 | 创建待支付订单、取消、状态回显 |
| UI08 | 柜台履约 | 柜台代下单、支付、完成制作 |
| UI09 | 总部经营分析 | 销售明细、逐笔成交、六类分析页面 |
| UI10 | 总部组织管理 | 新增门店、创建员工登录账号、新员工登录 |
| UI11 | 移动端视口 | 390×844 视口下浏览商品并加入购物车 |

测试文件包含 9 个 pytest 测试函数；UI02/UI03、UI05/UI06、UI09/UI10 在同一业务旅程内分别覆盖多个关联功能。

## 3. 安装

在项目根目录 `E:\retail-ops-platform` 执行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r tests\qa\ui\requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
```

## 4. 启动 QA 部署环境

确保 `.env.qa` 配置数据库 `retailops_qa`、端口 `5434`，前端端口 `5174`。然后：

```powershell
Get-Content .env.qa | ForEach-Object {
    if ($_ -match '^([A-Z_][A-Z0-9_]*)=(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
    }
}

$qa = @('-p','retailops_qa','--env-file','.env.qa','-f','docker-compose.yml','-f','compose.deploy.yml')
docker compose @qa up -d --remove-orphans
```

默认浏览器地址为 `http://127.0.0.1:5174`。如果 `.env.qa` 使用其他 `WEB_PORT`，可在当前 PowerShell 设置 `RETAILOPS_UI_BASE_URL` 后运行。

## 5. 执行

```powershell
.\tests\qa\ui\run_ui.ps1
```

脚本自动完成：

1. 校验 `.env.qa` 数据库必须为 `retailops_qa:5434`。
2. 创建唯一命名的 QA 门店、商品、消费者、门店管理员、总部管理员及员工关联。
3. 使用浏览器执行三类角色的真实业务流程。
4. 保存 pytest 文本日志、JUnit XML、失败截图和账号上下文。

## 6. 报告文件位置

每次运行使用独立时间戳目录：

```text
E:\retail-ops-platform\tests\results\qa_4c\<时间戳>\
├── ui_context.json
├── pytest.txt
├── results.xml
└── evidence\
    └── <失败用例>_failed.png
```

`ui_context.json` 含 QA 测试账号密码，只保存在本机结果目录，不得提交 Git 或上传公开仓库。报告提交前应删除或脱敏该文件。

## 7. 判定标准

- 真实浏览器交互完成，不 Mock FastAPI 业务接口。
- 消费者下单、支付、取消结果与页面状态一致。
- 门店管理员能够完成套餐、库存、积分、优惠券及柜台履约操作。
- 总部能够查看销售明细及经营分析，并创建门店和员工账号。
- 新建员工账号能够登录并进入门店管理端。
- 所有用例无未处理的浏览器 JavaScript page error。
- 失败用例保留截图、pytest 日志和 XML 报告。

## 8. 重要说明

- 每次运行会在 QA 数据库新增一组唯一测试数据，不会重置或删除此前 QA 数据。
- 浏览器端的支付是项目现有业务流程，不接入真实支付渠道，不会发生外部资金扣款。
- 本阶段覆盖 Chromium 桌面与移动视口，不宣称已完成 Firefox、WebKit 或真实移动设备兼容性认证。
- 测试未通过时，先根据失败截图、请求响应和页面日志定位实际缺陷，不通过跳过断言或放宽验收标准来制造通过结果。
