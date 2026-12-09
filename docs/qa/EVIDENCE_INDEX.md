# 证据索引

- `tests/results/qa_4c/20261209_194040/pytest.txt`、`results.xml`：9 PASS，19.79s，已核对上传的文本/XML。
- `tests/results/qa_4c_e01/20261209_195828/`：用户实际终端结果1 PASS，12.73s、E01 SQL/HQ对账数据；完整本地证据由用户保存。
- `tests/results/qa_4c_remaining/20261209_202250_bf1d/`：上传的合并结果ZIP，E02/E03/E05原始XML与pytest日志、E05部署日志、E04记录及截图；脱敏最小JSON摘要位于本目录 `evidence/`。E02-05原始失败图和完整日志保存在本机，未公开。
- E02-05定向复测：`tests/results/qa_4c_e02_05/<实际时间戳>/`；成功证据由脚本复制至 `evidence/E02_05_retest.json`；失败不生成新通过记录。
- 历史QA.1–QA.4B、Stage10、真实模型：依据全生命周期交接文档§5–6、§10摘要；本轮未重新取得历史全部原始日志。E18对应runs.jsonl缺失。
- E05构建基线：`dfbaf3f461ef577cb64858f07b99183141e2dbce`；不能当作所有测试的统一源码SHA。

运行证据、账号上下文、数据库备份不加入公共仓库；只提交本目录的脱敏结构化摘要。若复测成功，请保留原始XML/日志与生成的记录。
