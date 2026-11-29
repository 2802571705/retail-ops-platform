# 依赖管理与可复现环境

## 统一入口

| 场景 | 文件或工具 |
| --- | --- |
| Python 正式构建 | `backend/requirements-deploy.txt`（第12.1阶段已验证的统一清单） |
| Python 实际安装版本快照 | `backend/requirements-lock.txt`（由成功运行的容器导出） |
| Node 直接依赖 | `frontend/package.json` |
| Node 传递依赖 | `frontend/package-lock.json` |
| 数据库 | `postgres:18`，通过 Alembic 管理结构 |
| 镜像 | `python:3.13-slim`、`node:22-alpine`、`nginx:1.28-alpine` |

保留旧 `requirements*.txt` 文件供历史阶段追溯；日常安装以部署清单为准。此阶段不覆盖已运行成功的 Dockerfile 或 requirements-deploy.txt，也不自动升级依赖。

## 从成功运行的容器锁定 Python 版本

本次无法直接读取你的 Docker Desktop 中的包版本，因此不虚构锁文件。项目根目录执行以下命令，将实际容器内的安装版本导出为 UTF-8 无 BOM 文本：

```powershell
$versions = docker compose -f docker-compose.yml -f compose.deploy.yml exec -T backend python -m pip freeze
if ($LASTEXITCODE -ne 0) { throw '读取容器依赖失败' }
[System.IO.File]::WriteAllLines((Join-Path $PWD 'backend\requirements-lock.txt'), [string[]]$versions, [System.Text.UTF8Encoding]::new($false))
```

检查导出文件不含私人仓库 URL、认证参数或本机绝对路径后，将其纳入 Git。锁文件为已部署 Linux 容器的版本快照，不保证与 Windows 的依赖解析完全相同；基础镜像标签也可能更新。当前 Dockerfile 仍使用部署清单，如果以后确认需要严格版本锁定，再将 Dockerfile 的安装入口切换为该锁文件并重新构建验证，避免为了整理而破坏现有环境。

## 前端依赖

现有前端 Dockerfile 会优先使用 `npm ci`（已有 package-lock.json），否则使用 `npm install`。本机已有的 `frontend/package-lock.json` 应原样提交，不要忽略、删除或重生成。若不存在，才在前端目录生成：

```powershell
cd frontend
npm.cmd install --package-lock-only
cd ..
```

新生成锁文件不一定等同于当前镜像内解析结果，需要在下一次正式构建时确认；不要将其称为已验证版本。不要提交 node_modules 或 dist。

## 本机开发及第10阶段验收

```powershell
# 仅在没有既有 .venv 时创建，已有环境不重复安装。
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-deploy.txt
```

使用项目根目录 `.env` 中的本机数据库连接。第10阶段验收脚本启动独立的本机 FastAPI 并创建独立数据库（需要 CREATE DATABASE 权限），不必关闭正在运行的容器部署；注意默认验收端口 8001 不可被其他程序占用。已有本机环境可直接沿用。

版本记录可以另外保存 `docker compose version` 和 `docker compose -f docker-compose.yml -f compose.deploy.yml images` 的输出。镜像版本、依赖快照与实际运行数据不是同一回事，不将未经验证的版本声明为已部署版本。
