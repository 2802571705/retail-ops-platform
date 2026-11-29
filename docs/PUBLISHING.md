# GitHub 发布准备

## 公开范围

建议仓库名 `retail-ops-platform`，描述：`RetailOps：基于 PostgreSQL、FastAPI、React、LangGraph 与 MCP 的连锁门店经营分析系统`。建议 topics：`postgresql`、`fastapi`、`react`、`typescript`、`langgraph`、`mcp`、`docker-compose`、`retail-management`。

发布源码、数据库迁移、公开配置模板、依赖清单/锁文件、Dockerfile、Compose、业务验收脚本、对账 SQL 与脱敏技术文档。保留自己创作或已获授权的商品图片；真实用户数据、数据库转储、学校 API 密钥、JWT 密钥、原始经营问答和测试结果目录不发布。课程报告、学校内部材料及团队信息需另行确认是否可公开。

`.gitignore` 已覆盖常见本机文件，但不会撤销已经跟踪或已经进入历史的秘密文件，也不能代替检查代码中硬编码的真实密钥、私人地址及图片权属。若发现真实密钥曾提交，先停止公开发布、撤销或轮换密钥，再按 GitHub 指南处理历史；不要只依赖删除工作区文件。不要把模型平台提供的密钥交给 GitHub。

## 本机 Git 整理

在 `E:\retail-ops-platform` 执行。如果目录已存在 Git 仓库，保留原历史和远程，不重复初始化。

```powershell
# 仅首次建立 Git 仓库时执行。
if (-not (Test-Path .git)) { git init -b main }
git status --short --ignored
git remote -v
git ls-files -- .env '*/.env' 'tests/results/*' '*.dump' '*.backup'
```

最后一条若出现敏感文件，先处理跟踪和历史问题。对于尚未提交的普通新增文件，先审阅公开范围，再暂存明确的项目路径；不要无条件将整个工作区加入提交。

```powershell
# 仅暂存已审阅的源码、部署文件与公开文档。
git add -- README.md .gitignore .env.example docker-compose.yml compose.deploy.yml backend frontend scripts/seed.py tests/stage10_acceptance.py docs
git diff --cached --stat
git diff --cached --name-only
# 确认暂存内容仅包含拟公开文件后提交。
git commit -m "完善 RetailOps 部署与工程发布文档"
```

上述 `docs`、`backend`、`frontend` 路径仍须实际审阅；`.gitignore` 不能覆盖未知的自定义秘密文件。若需发布其他阶段说明，单独选择已脱敏文件，不必把历史 ZIP 或增量脚本作为当前运行入口。

## 创建远程仓库并推送

在 GitHub 新建空仓库，建议先选 Private，确认课程及团队授权后再改 Public。已有本机 README，不要让远程自动创建 README、.gitignore 或 LICENSE，避免首次合并冲突。

```powershell
# 仅当尚未配置 origin 时执行，替换为你实际创建的仓库地址。
git remote add origin https://github.com/YOUR_ACCOUNT/retail-ops-platform.git
# 确认当前分支名和远程地址。
git branch --show-current
git remote -v
# 当前分支为 main 时执行；其他分支使用实际名称。
git push -u origin main
```

已有 origin 时不要覆盖或强制推送；确认当前远程是否正确。GitHub 身份认证使用 Git Credential Manager、GitHub CLI 或 GitHub 支持的方式，不将 token 嵌入 URL。

## 许可证与版本

课程团队原创代码在获得共同作者及课程规定允许的前提下，可以考虑 MIT 许可证；如果希望提供明确专利授权，可考虑 Apache-2.0。此次未获明确许可证及版权主体授权，因此不代填 LICENSE，不声称项目已经取得开源授权。确认后使用 GitHub 官方许可证模板，填写真实版权主体和年份。

完成文档、报告和发布范围确认后，可将首个完整版本标记为 `v1.0.0`（建议版本号，非已发布版本）。如当前已有版本策略，遵循原策略，不强行改写历史版本。建议公开截图只使用脱敏数据，并说明该系统支付为内部结算确认。

参考：[GitHub 本地代码发布指南](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github)、[敏感数据移除指南](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)。
