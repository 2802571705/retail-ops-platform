# RetailOps 第12.4阶段：系统架构与业务流程图

## 源码基准

- 仓库：<https://github.com/2802571705/retail-ops-platform>
- 分支：`main`
- 读取提交：`d397eff926c07a74b403d84940262c9dd218981f`
- 生成原则：仅新增设计文档和图形源文件，不修改业务源码、数据库或远程仓库。

## 图纸清单

| 编号 | 图纸 | SVG | DOT | Mermaid |
|---|---|---|---|---|
| 01 | 系统总体架构图 | [SVG](diagrams/01_system_overview.svg) | [DOT](diagrams/01_system_overview.dot) | [MMD](diagrams/01_system_overview.mmd) |\n| 02 | 三类角色功能模块图 | [SVG](diagrams/02_functional_modules.svg) | [DOT](diagrams/02_functional_modules.dot) | [MMD](diagrams/02_functional_modules.mmd) |\n| 03 | Docker Compose 部署图 | [SVG](diagrams/03_docker_deployment.svg) | [DOT](diagrams/03_docker_deployment.dot) | [MMD](diagrams/03_docker_deployment.mmd) |\n| 04 | 订单创建与支付时序图 | [SVG](diagrams/04_order_create_payment_sequence.svg) | [DOT](diagrams/04_order_create_payment_sequence.dot) | [MMD](diagrams/04_order_create_payment_sequence.mmd) |\n| 05 | 并发库存扣减时序图 | [SVG](diagrams/05_inventory_concurrency.svg) | [DOT](diagrams/05_inventory_concurrency.dot) | [MMD](diagrams/05_inventory_concurrency.mmd) |\n| 06 | 幂等与事务回滚流程图 | [SVG](diagrams/06_idempotency_rollback.svg) | [DOT](diagrams/06_idempotency_rollback.dot) | [MMD](diagrams/06_idempotency_rollback.mmd) |\n| 07 | LangGraph 执行图 | [SVG](diagrams/07_langgraph_execution.svg) | [DOT](diagrams/07_langgraph_execution.dot) | [MMD](diagrams/07_langgraph_execution.mmd) |\n| 08 | MCP 调用时序图 | [SVG](diagrams/08_mcp_call_sequence.svg) | [DOT](diagrams/08_mcp_call_sequence.dot) | [MMD](diagrams/08_mcp_call_sequence.mmd) |\n| 09 | 调价审批与补货流程图 | [SVG](diagrams/09_pricing_replenishment_workflow.svg) | [DOT](diagrams/09_pricing_replenishment_workflow.dot) | [MMD](diagrams/09_pricing_replenishment_workflow.mmd) |\n
每张图同时附带 PNG 预览。SVG 是矢量图，可直接插入 Word、PowerPoint；DOT 和 Mermaid 源码可编辑。时序图以 Mermaid 源文件作为主要编辑版本，DOT 文件保留 Graphviz 辅助布局源。

## MCP 工具目录

九个工具的源码标识、描述和调用限制见 [MCP_TOOL_CATALOG.md](MCP_TOOL_CATALOG.md)。

## 关键实现边界

1. **建单与支付分离**：`POST /orders` 只建立订单、订单明细和套餐消耗快照；库存扣减发生在 `POST /orders/{order_id}/pay`。
2. **支付与取消串行化**：二者都通过 `SELECT orders ... FOR UPDATE` 锁定同一订单，且仅允许 `PENDING_PAYMENT` 状态进入对应操作。
3. **并发库存控制**：使用 `UPDATE inventory ... WHERE available_qty >= qty` 的条件更新检查 `rowcount`，不是先读库存再无锁扣减。多 SKU 按 `product_id` 排序处理。
4. **幂等与业务同事务**：`claim_key()` 的新幂等记录、业务写入和 `COMPLETED` 标记在同一数据库事务中；异常 rollback 会一并撤销新幂等键。
5. **LangGraph 限额**：`MAX_ROUNDS=4`、`MAX_TOOLS=6`；最终轮次强制模型不再请求工具。
6. **MCP 安全边界**：Host 动态发现后与九个固定工具白名单核对；模型只能给出工具名和空参数对象，日期与门店范围由 Host 补齐；Server 校验 JWT 与总部角色，并将经营查询放在只读事务中。审计日志在单独事务写入。
7. **Agent 不直接改业务数据**：调价建议、人工审批、补货确认分别走总部 FastAPI 路由；实际审批/补货会锁定目标记录或库存行、重算业务依据并写审计/流水。
8. **Docker 部署**：backend、mcp、migrate 使用同一个 `backend/Dockerfile` 构建；三者通过不同 command 运行。MCP 8003 和 backend 8000 均未发布宿主机端口；Nginx 将 `/api/` 去前缀后代理到 `backend:8000`。

## 更新图纸

- Graphviz：`dot -Tsvg diagrams/01_system_overview.dot -o diagrams/01_system_overview.svg`
- Mermaid：将 `.mmd` 内容粘贴到支持 Mermaid 的编辑器，或在 GitHub Markdown 中渲染。

## 适用范围

本资料是依据指定 GitHub 提交中的代码、Compose 配置和路由实现绘制的工程图。它不是数据库实时运行状态证明；数据库结构仍以 Alembic 迁移与实际 PostgreSQL catalog 核对结果为准。
