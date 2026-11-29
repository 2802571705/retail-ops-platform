# 第12.5阶段 · 事务一致性与性能分析

主报告：[TRANSACTION_AND_PERFORMANCE.md](TRANSACTION_AND_PERFORMANCE.md)。

- `figures/`：C02实际响应分布与延迟对比，SVG矢量及PNG预览各2张。
- `evidence/http_metrics.csv`：两轮全部case的HTTP汇总；`before`为首次失败轮，`after`为最终通过轮。
- `evidence/order_reconciliation.csv`：从两轮保存的订单事实逐条复核后的聚合对账。
- `evidence/evidence_summary.json`：原始文件哈希、环境、回滚快照摘要、异常计数及连接采样峰值。
- `evidence/plan_before.json`、`evidence/plan_after.json`：原始执行计划。

在项目根目录解压即可，仅新增 `docs/performance/`。无需迁移、seed、安装或重启容器。保留原始验收材料于本地，不上传请求键或详细日志。报告没有重跑历史负载，也没有修改数据库或业务源码。
