# RetailOps MCP 九个只读经营工具

源码基准：`backend/app/api/agent.py` 的 `TOOLS` 字典，GitHub `main` 提交 `d397eff926c07a74b403d84940262c9dd218981f`。

| 工具标识 | 源码描述 |
|---|---|
| `get_replenishment` | 按近期实际 SKU 消耗和当前库存计算目标库存缺口 |
| `get_sku_sales` | 门店单品销量、同期比较、当前库存消耗 |
| `get_pricing_candidates` | 后端规则计算的门店 SKU 调价候选及依据 |
| `get_sales_summary` | 实付销售额、订单数、客单价、优惠金额 |
| `get_store_performance` | 门店销售业绩排行 |
| `get_low_stock_products` | 当前库存低于 10 件的门店 SKU |
| `get_product_sales` | 单品和套餐销售排行（优惠前金额） |
| `get_promotion_effect` | 发券队列核销率与优惠成本 |
| `get_price_change_history` | 区间内价格变更及前后经营指标 |

## 工具调用约束

- 工具名称来自 Host 的固定 `TOOLS` 白名单；Client 发现工具后要求服务端工具集合与白名单完全一致。
- 暴露给模型的 function schema 不允许额外参数，模型只能返回空对象 `{}`。
- 日期区间和 `store_id` 由 Host 从已校验的问答范围补齐，不由模型决定。
- MCP Server 从 Bearer JWT 重新解析用户身份并要求总部管理员权限。
- 经营查询事务执行 `SET TRANSACTION READ ONLY`；查询完成后 rollback。
- `MCP_TOOL_READ` 审计在独立事务中写入 `audit_logs` 并 commit。
- 调价建议、调价审批和补货确认不是 MCP 写工具；分别由 `/hq/agent/recommendations`、`/hq/agent/recommendations/{rec_id}/review`、`/hq/agent/replenishments` 处理。
