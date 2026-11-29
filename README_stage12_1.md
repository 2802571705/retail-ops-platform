# RetailOps 第12.1阶段：Docker Compose 部署

## 1. 部署边界

基于第11.5阶段已经在本机运行成功的业务项目。保留原 `docker-compose.yml`、PostgreSQL 18 数据卷 `retailops_pgdata:/var/lib/postgresql`、`.env`、已有业务数据、用户修改过的源码及 `frontend/public` 商品图片。新增 `compose.deploy.yml`，通过 Compose 文件合并而不是创建另一个项目。

运行服务：`db`（原 PostgreSQL）、`backend`（FastAPI 单 worker）、`mcp`（Streamable HTTP）、`frontend`（React 静态资源 / Nginx）。`migrate` 是一次性 Alembic 迁移服务，成功后退出属于正常现象。不会执行 `seed.py`，不会清库或导入数据。

| 访问对象 | 宿主机访问 | 容器内地址 |
|---|---|---|
| 网页 | http://127.0.0.1:5173 | frontend:80 |
| FastAPI/Swagger | http://127.0.0.1:5173/api/docs | backend:8000 |
| PostgreSQL | 127.0.0.1:5433（以原 `.env` 为准） | db:5432 |
| MCP | 不发布宿主机端口 | http://mcp:8003/mcp |

数据库与网页仅绑定宿主机回环地址，不提供公网部署、域名、HTTPS 或多副本编排。学校 API 从后端容器向外访问，密钥只注入 backend 服务，不进入前端镜像或 MCP 服务。FastAPI/MCP 共用原 JWT 密钥。

## 2. 首次部署（Windows PowerShell）

将 ZIP 解压至 `E:\retail-ops-platform`，不要覆盖原 `.env` 和 `docker-compose.yml`。先确认 Docker Desktop 已启动。

```powershell
cd E:\retail-ops-platform
.\.venv\Scripts\python.exe apply_stage12_1.py
```

脚本只增量修改数据库主机、Alembic 主机、MCP Client URL、MCP Server 监听和 Host 白名单、Agent 页面错误提示。保留现有连接池、Semaphore(12)、JWT、审批、库存、订单和各阶段 API。可重复运行。如果本机修改过相应配置且匹配失败，脚本不写入任何业务源文件，应根据本机差异手动合并，不要覆盖完整业务文件。

### 2.1 确认连接的是现有数据库

```powershell
$dbId = docker compose -f docker-compose.yml ps -a -q db
$dbId
```

应返回原数据库容器 ID。若为空，先停止部署，执行 `docker compose ls -a` 与 `docker volume ls` 找回原项目名称及卷；如果原项目使用了 `-p` 或 `COMPOSE_PROJECT_NAME`，本说明中的所有 Compose 命令都必须继续沿用该项目名称。不要在新项目名下启动一个同名数据库。

```powershell
docker inspect $dbId --format '{{range .Mounts}}{{println .Name .Destination}}{{end}}'
```

确认原 named volume 对应 `/var/lib/postgresql`。常见名称是 `retail-ops-platform_retailops_pgdata`，但以实际检查结果为准。若原数据库容器处于停止状态，执行 `docker compose -f docker-compose.yml start db`。

### 2.2 停止旧业务进程并备份

在原来的 Vite、FastAPI 和 MCP Server 终端分别按 Ctrl+C；不要删除数据库容器或数据卷。为避免数据继续写入，在切换部署期间暂停其他业务客户端。

```powershell
New-Item -ItemType Directory -Force E:\retailops-backups | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$dump = "retailops_before_stage12_$stamp.dump"
docker compose -f docker-compose.yml exec -T db pg_dump -U retailops -d retailops -Fc -f "/tmp/$dump"
if ($LASTEXITCODE -ne 0) { throw '数据库备份失败，不继续部署' }
docker compose -f docker-compose.yml cp "db:/tmp/$dump" "E:\retailops-backups\$dump"
if ($LASTEXITCODE -ne 0) { throw '数据库备份复制失败，不继续部署' }
Get-Item "E:\retailops-backups\$dump"
```

如果用户名或数据库名不是 retailops，替换为原 `.env` 的真实值。采用容器内 pg_dump + docker compose cp，避免 Windows PowerShell 文本重定向损坏二进制备份。备份含业务数据，放在仓库外妥善保存。

### 2.3 环境变量

继续使用原根目录 `.env`。参考 `.env.deploy.example`，不复制覆盖。原有 POSTGRES_USER/PASSWORD/DB/PORT、JWT_SECRET、LLM_API_URL/API_KEY/MODEL/TIMEOUT 保持原值。若使用 LLM_BASE_URL 或 CSU_*、DEEPSEEK_* 旧别名，亦沿用已有配置。可追加 `WEB_PORT=5173`，不写则默认5173。

Compose 对容器显式注入 POSTGRES_HOST=db、POSTGRES_PORT=5432、DATABASE_URL=''，从原 PostgreSQL 三项凭据拼接数据库 URL。不会把宿主机 `127.0.0.1:5433` 的 DATABASE_URL 传进容器。MCP_URL 与 MCP_HOST 也由 Compose 注入。不要将这些容器内部地址写入本机开发用 `.env`。

### 2.4 一次启动完整系统

```powershell
docker compose -f docker-compose.yml -f compose.deploy.yml up -d --build
```

首次构建需访问 Docker 镜像仓库、Python 包索引和 npm 仓库。后端镜像按现有各阶段 requirements 安装依赖；前端有 package-lock.json 时使用 npm ci，随后执行原 npm run build（包含完整 TypeScript 检查），Nginx 仅运行静态产物。不会将本机 `.venv`、node_modules 或 `.env` 复制进镜像。

Compose 等待数据库就绪后执行 `alembic upgrade head`，仅应用现有未执行的迁移；已有 schema 位于 head 时不重复建表。迁移成功后启动 MCP、FastAPI 与 Nginx。原数据库容器可能因增加 healthcheck/restart 配置而重建，但仍使用原卷。

```powershell
docker compose -f docker-compose.yml -f compose.deploy.yml ps -a
```

`db`、`mcp`、`backend`、`frontend` 为运行状态，`migrate` 为 Exited (0)。打开 http://127.0.0.1:5173 使用原来的账号与密码。DBeaver 原连接继续使用宿主机 5433（或现有配置）。

## 3. 维护命令

以下命令均在项目根目录运行。已有 Compose 文件通过两个 `-f` 合并使用。

```powershell
# 查看日志
docker compose -f docker-compose.yml -f compose.deploy.yml logs --tail 100 backend mcp frontend migrate
# 持续查看 Agent 与 MCP 调用日志
docker compose -f docker-compose.yml -f compose.deploy.yml logs -f backend mcp
# 停止全部服务（不删除容器及卷）
docker compose -f docker-compose.yml -f compose.deploy.yml stop
# 重新启动已停止的服务，重新处理一次性迁移依赖
docker compose -f docker-compose.yml -f compose.deploy.yml up -d
# 更新源码、依赖或商品图片后重新构建
docker compose -f docker-compose.yml -f compose.deploy.yml up -d --build
```

修改 `.env` 中模型配置后，通过 `up -d` 重新创建环境变量发生变化的容器；仅 `restart` 不会读取新环境变量。修改源码、前端图片或依赖后必须重新构建，不再使用 Vite 热更新。若仍需本机开发，先停止 Compose 中的 frontend/backend/mcp，保留 db；然后使用之前的三个本机启动命令。网络补丁保留本机默认地址。

绝对不要使用 `docker compose down -v`、`docker volume rm` 或删除 PostgreSQL 数据目录。不要重新 seed 已有业务数据库。

## 4. 按真实业务完成部署验收

- 使用原三个账号登录，确认已有门店、商品、图片和历史订单仍在。
- 通过正式消费者订单完成支付与门店履约，检查总部销售与商品明细同步更新。
- 在总部智能经营页面询问真实库存或销售问题，确认 MCP 工具证据及双侧审计仍正常；人工审批边界不变。
- 停止并重新启动整个 Compose 服务，检查同一笔订单与库存余额仍在。

不重跑已有并发验收，不重新制造经营数据。如果要执行第10阶段独立验收，仍按原本机说明运行；该脚本的宿主机服务与部署配置是两套启动方式。

## 5. 常见部署问题

- `5173` 端口占用：关闭旧 Vite；或追加 `WEB_PORT=8080`，改用 http://127.0.0.1:8080。更换网页端口会改变浏览器 origin，须重新登录；数据库不受影响。
- `migrate` 非0退出：查看 `logs migrate`。确认是原数据库、原用户名密码、现有 Alembic 版本；不要删除数据库或修改迁移历史。
- 前端 `npm run build` 出现 TypeScript 报错：按构建日志具体定位本机源码。Dockerfile 保留正式类型检查，不通过删除检查强行发布。
- `MCP_UNAVAILABLE` 或 421：检查 `logs mcp backend`；容器间地址应为 `http://mcp:8003/mcp`，Server 必须监听 `0.0.0.0` 且允许 Host `mcp:8003`。不要关闭 JWT 或 DNS 重绑定防护。
- 模型调用失败：学校 API 需要容器也能访问校园网/VPN、DNS 和 HTTPS；本机能访问不代表 Docker Desktop 网络一定能访问。使用实际报错检查网络、学校访问策略和模型配置，不关闭 TLS 校验、不将密钥写进前端。
- 后端容器未启动：查看 `logs backend`；保留原 JWT_SECRET（至少32字符），与 MCP 一致。
- 数据看似消失：立即检查 Compose 项目名、数据库卷和数据库名，不要重新初始化数据。

## 6. 本次验证范围

在第02—11.5阶段合并源码副本上应用并重复执行部署补丁，保留第10阶段数据库并发准入；Python 语法检查通过，Compose YAML 可解析，原数据库卷与端口配置保持不变，Nginx 配置语法检查通过。当前制作环境无 Docker CLI、无法获取实际本机 node_modules/完整锁定依赖及学校 API 密钥，未执行镜像构建、容器联调或真实部署验收；必须以本机运行结果为准。前端正式构建可能暴露此前开发服务器未执行的 TypeScript 类型检查问题。
