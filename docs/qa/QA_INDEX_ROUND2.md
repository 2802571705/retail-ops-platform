# P05 销售趋势索引第二轮专项

基线 ad30709。仅新增独立性能脚本，保留正式十个业务索引及业务接口。复用 `.env.qa`、QA Compose 和临时 schema-only 克隆库；不修改日常库、不重跑 Locust。候选索引只在临时库安装。

对照原始索引、原候选部分覆盖索引和 `paid_at IS NOT NULL` 部分覆盖索引（包含 id/status/payable_cents）。后者允许范围谓词推导非空条件，不要求优化器知道订单状态绑定参数的值。保留正式 SQL 的 count(id)、sum、北京时间分组及状态条件；两种 plan_cache_mode 分别用于分析 custom / generic，不改变正式配置。1万、10万订单，1/30/90日，全店及单店，各20次暖缓存实际执行计划；固定 Python 真值逐组校验。写入对照为 orders 表2000行建单→支付→履约，三次事务内 EXPLAIN ANALYZE，回滚数据，记录执行时间、WAL、索引大小。写入不是完整支付接口 TPS，不包含 commit/fsync 耗时；回滚也可能留下死元组及消耗序列，故在临时库中 VACUUM 后继续。读测试在暖缓存、VACUUM 后进行，不代表繁忙数据库；各方案顺序执行，非完全相同物理页布局。亚毫秒差异需结合20次分布和扫描节点判断。

保持 QA Docker 启动：

```powershell
cd E:\retail-ops-platform
.\.venv\Scripts\python.exe tests\qa\performance\run_index_round2.py
```

输出 `E:\retail-ops-platform\tests\results\qa_4b\index_round2\<时间戳>\summary.json` 和全部执行计划。上传该时间戳目录压缩包。采用标准：查询真值一致；主要查询（尤其10万订单及全门店）有稳定收益；小表、单店及宽窗口无实质退化；写入与空间成本可接受；generic 计划能否命中有证据。根据结果选择至多一个新增索引，再以新 Alembic revision 迁移及回滚；不提前承诺候选一定上线。
