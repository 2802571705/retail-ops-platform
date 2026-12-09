# 缺陷及限制台账

| 编号 | 类别 | 现象与依据 | 状态/处置 |
|---|---|---|---|
| C02 | 真实并发缺陷 | 历史QueuePool耗尽，100并发40 HTTP 500 | CLOSED，准入优化后0系统异常，P95 1.408s |
| R07 | 测试误报 | PostgreSQL约束语义等价但文本不同；数据摘要一致 | CLOSED，规范化后复测PASS |
| QA.4C基础 | 测试定位/同步 | 商品名与SKU、重复标签、日期按钮中文空格、异步页面 | CLOSED，20261209_194040 9 PASS |
| E02-05 | 测试定位失败 | 门店下拉框exact label超时；失败截图已有经营分析范围，未进入审批 | PATCHED / RETEST PENDING；scope内唯一select及审批筛选定位修正，成功需真实409、STALE、价格1600/V2、仅人工调价流水 |
| S06 | 需求/设计缺口 | 合成标记可随Agent原问题外发并持久化；不等同真实隐私泄漏 | XFAIL；未修改业务，公开前明确输入限制 |
| R06 | 恢复缺口 | backend进程被杀后旧Agent run仍RUNNING，新运行和锁恢复 | XFAIL；未修改业务，不声称历史记录自动收敛 |
| E18 | 评测待复核 | 69次中一次精确JSON不匹配，原始答案缺失 | OPEN，人工复核而非猜测修复 |
| P04 | 性能取舍 | 1万订单30天宽窗口候选索引后变慢 | ACCEPTED，不加入正式迁移 |
| E04 | 人工验收 | 三角色记录均NOT RUN | NOT RUN，实际参与后填写 |
| E05 | 环境边界 | Windows Docker独立部署通过；工作树dirty，使用已提交SHA | PASS for recorded commit；Linux未测；启动短时502及合成SKU图片404记录为环境/夹具现象 |

E02-05若后续生成真实 `evidence/E02_05_retest.json` 且单项XML通过，可将该行按复测证据关闭；本快照保留初次失败原因。XFAIL不是PASS；不删除用例或放宽业务判定制造全绿。
