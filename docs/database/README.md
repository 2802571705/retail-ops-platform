# 第12.3阶段 · 数据库设计资料包

基于仓库 main 的固定提交和唯一 Alembic 迁移提取；不修改业务库，不需要安装依赖或运行迁移。目录可直接合并到项目 `docs/database/`。

- `DATABASE_DESIGN.md`：关系基数、完整性、索引、第三范式及取舍。
- `DATA_DICTIONARY.md` / `DATA_DICTIONARY.xlsx`：23张表176个字段完整数据字典，包含所有约束原式；Excel 分为字段、约束、索引、来源四个工作表。
- `RELATIONAL_SCHEMA.md`：逐表关系模式、PK/UK/FK。
- `erd/00_global.svg`：全局物理 E-R 图；`01` 至 `05`：分模块图。SVG 可在浏览器、Inkscape 或支持 SVG 的 Office 中缩放使用；同名 DOT（Graphviz）和 MMD（Mermaid）供编辑。
- `schema_manifest.json`：机器可读的结构清单（含基准提交与源文件 blob）。
- `DDL_REFERENCE.txt`：原始建表及索引定义，仅参考，勿在已有库执行。
- `schema_catalog_readonly.sql` / `schema_columns_compare.sql`：DBeaver 只读核对本机实际结构。

## 图文件说明

| 图 | 本模块实体 | 外键条数（模块核心子表发出） |
|---|---:|---:|
| `00_global` | 23 | 39 |
| `01_identity` | 3 | 2 |
| `02_catalog_inventory` | 6 | 9 |
| `03_orders` | 5 | 11 |
| `04_membership` | 4 | 8 |
| `05_agent_audit` | 5 | 9 |

模块中的灰色实体为外部被引用表（不计入本模块核心实体数）；完整物理关系以全局图和关系矩阵为准。若需要重新渲染，Graphviz 可执行 `dot -Tsvg 00_global.dot -o 00_global.svg`；Mermaid 可将 `.mmd` 内容放入 Mermaid 编辑器。建议保留原 SVG，而不是截图缩放。

校对记录：全局 SVG 含23个实体节点和39条外键边，五个模块图的核心外键边总和39；迁移源文件 Git blob 与仓库一致。尚未直接查询用户本机 pg_catalog，不能宣称本机未发生手工结构漂移。
