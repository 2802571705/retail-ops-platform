"""增量接入容器部署，只修改网络配置及相关提示，保留原业务实现。"""
from pathlib import Path

root = Path(__file__).resolve().parent
patches = {
    'backend/app/core/database.py': [
        ('    port = os.getenv("POSTGRES_PORT", "5432")',
         '    # 本机运行默认连接宿主机；容器内由 Compose 注入数据库主机。\n'
         '    host = os.getenv("POSTGRES_HOST", "127.0.0.1")\n'
         '    port = os.getenv("POSTGRES_PORT", "5432")'),
        ('@127.0.0.1:{port}/{database}', '@{host}:{port}/{database}'),
    ],
    'backend/alembic/env.py': [
        ("    port = os.getenv('POSTGRES_PORT', '5432')",
         "    # 迁移与业务服务使用相同的数据库地址规则。\n"
         "    host = os.getenv('POSTGRES_HOST', '127.0.0.1')\n"
         "    port = os.getenv('POSTGRES_PORT', '5432')"),
        ('@127.0.0.1:{port}/{name}', '@{host}:{port}/{name}'),
    ],
    'backend/app/api/mcp_client.py': [
        ('import json\n', 'import json\nimport os\n'),
        ("MCP_URL = 'http://127.0.0.1:8003/mcp'",
         "# 本机开发保持原地址；部署时由 Compose 注入内部服务地址。\n"
         "MCP_URL = os.getenv('MCP_URL', 'http://127.0.0.1:8003/mcp')"),
    ],
    'backend/app/api/mcp_server.py': [
        ('from asyncio import Semaphore\n', 'from asyncio import Semaphore\nimport os\n'),
        ('from mcp.types import ToolAnnotations\n',
         'from mcp.types import ToolAnnotations\n'
         'from mcp.server.transport_security import TransportSecuritySettings\n'),
        ("# 仅监听本机；无状态 HTTP 请求，每次工具调用独立认证。\n"
         "mcp = FastMCP('RetailOps', host='127.0.0.1', port=8003,\n"
         "              stateless_http=True, json_response=True)",
         "# 本机默认仅监听回环地址；容器内监听内部网络，不发布宿主机端口。\n"
         "# 显式保留 DNS 重绑定防护，并允许 Compose 内的 MCP 服务名。\n"
         "mcp = FastMCP('RetailOps', host=os.getenv('MCP_HOST', '127.0.0.1'), port=8003,\n"
         "              stateless_http=True, json_response=True,\n"
         "              transport_security=TransportSecuritySettings(\n"
         "                  enable_dns_rebinding_protection=True,\n"
         "                  allowed_hosts=['127.0.0.1:*', 'localhost:*', '[::1]:*', 'mcp:8003'],\n"
         "                  allowed_origins=['http://127.0.0.1:*', 'http://localhost:*', 'http://[::1]:*']))"),
    ],
    'frontend/src/AgentAdmin.tsx': [
        ('MCP 经营工具服务不可用，请确认本机 8003 端口服务已启动',
         'MCP 经营工具服务不可用，请确认 MCP 服务已启动且网络配置正确'),
    ],
}

# 全部定位成功后再写入，避免只更新了一半的文件。
updates = []
for relative, changes in patches.items():
    path = root / relative
    content = path.read_text(encoding='utf-8-sig')
    original = content
    for old, new in changes:
        if new in content:
            continue
        if content.count(old) != 1:
            raise SystemExit(f'无法定位 {relative} 中的配置，请核对本机代码；未写入任何业务源文件。')
        content = content.replace(old, new, 1)
    if content != original:
        updates.append((path, content))
for path, content in updates:
    path.write_text(content, encoding='utf-8')
print('第12.1阶段容器网络配置已接入；现有业务逻辑、数据库和 .env 保持不变。')
