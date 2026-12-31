# MCP 多平台接入指南（v1.17）

本知识库的 MCP 服务器在 `app/mcp_server.py`，纯标准库、无需 pip 安装任何东西。
它作为「桥」把 MCP 的 `tools/call` 转到本地主程序 HTTP API（默认 `http://127.0.0.1:8765`），
所以使用前请先打开「助跑AI 文本知识库」桌面端（或确认 8765 端口在跑）。

提供 **9 个工具**：`kb_search`、`kb_tree`、`kb_point`、`kb_add`、`kb_duplicates`、`kb_delete`、`kb_split`、`kb_ask`、`kb_chat`。

支持两种传输：

| 传输 | 命令 | 适用客户端 |
|---|---|---|
| **stdio**（本地进程） | `python mcp_server.py` | DeepSeek/DSH 本地、Claude Desktop、Cursor、Cline 等能在本机拉起进程的客户端 |
| **HTTP**（远程 URL） | `python mcp_server.py --http --port 8766` | ChatGPT 自定义连接器、豆包、WorkBuddy、DeepSeek 网页版等云端客户端 |

HTTP 端点：
- `POST /mcp` —— Streamable HTTP（推荐），JSON-RPC 请求/响应
- `GET /sse` + `POST /messages?session_id=` —— 旧版 HTTP+SSE 传输
- `GET /health` —— 说明页（含工具清单）

---

## 一、stdio 方式（本地客户端）

### 1. DeepSeek / DSH（本机 mcp.json）

```json
{
  "mcpServers": {
    "text-knowledge-base": {
      "command": "python",
      "args": ["D:/01/文本数据库/源码与构建记录/app/mcp_server.py"],
      "env": { "ZP_API_BASE": "http://127.0.0.1:8765" }
    }
  }
}
```

### 2. Claude Desktop（`claude_desktop_config.json`）

```json
{
  "mcpServers": {
    "text-knowledge-base": {
      "command": "python",
      "args": ["D:/01/文本数据库/源码与构建记录/app/mcp_server.py"]
    }
  }
}
```

### 3. Cursor / Cline（MCP 设置里的 stdio 服务器）

command = `python`，args = `["D:/01/文本数据库/源码与构建记录/app/mcp_server.py"]`。

---

## 二、HTTP 方式（云端 / 远程客户端）

云端客户端（ChatGPT、豆包、WorkBuddy 等）访问不到你电脑的 `127.0.0.1`，
所以需要先把它用隧道暴露成**公网 HTTPS 地址**，再把该地址填到客户端。

### 步骤 1：启动 HTTP 模式

双击根目录 `启动MCP服务.bat`，或命令行：

```bat
cd /d "D:\01\文本数据库\源码与构建记录\app"
python mcp_server.py --http --host 127.0.0.1 --port 8766
```

### 步骤 2：开一条公网隧道（任选其一）

**cloudflared（免费、最省事）**
```bat
cloudflared tunnel --url http://127.0.0.1:8766
```
会打印一个 `https://xxxx.trycloudflare.com` 地址，这就是你的 MCP 公网地址。

**ngrok**
```bat
ngrok http 8766
```
得到 `https://xxxx.ngrok-free.app`。

### 步骤 3：设置访问令牌（强烈建议）

云端暴露务必加令牌。先设环境变量再启动 MCP：

```bat
set ZP_MCP_TOKEN=你的随机长令牌
python mcp_server.py --http --port 8766
```

之后客户端连接时需带 `Authorization: Bearer 你的随机长令牌`
（或 URL 加 `?token=你的随机长令牌`）。

### 步骤 4：按客户端填写

| 客户端 | 填法 |
|---|---|
| **ChatGPT**（设置 → 连接器/Connectors → 添加自定义连接器） | URL 填 `https://你的隧道地址/mcp`；认证选 Bearer，填令牌。ChatGPT 需要 HTTPS 公网地址。 |
| **豆包 / Doubao**（MCP 插件/扩展设置） | 服务器类型选「远程/SSE 或 Streamable HTTP」；URL 填 `https://你的隧道地址/mcp`（若只支持 SSE 则填 `/sse`）；带 Bearer 令牌。 |
| **WorkBuddy** | 同上：远程 MCP，URL `https://你的隧道地址/mcp`，Bearer 令牌。 |
| **DeepSeek 网页版 / 其他支持远程 MCP 的** | URL 填 `https://你的隧道地址/mcp`，Bearer 令牌。 |
| **Claude Desktop（远程）** | 配置 `"url": "https://你的隧道地址/mcp"`，可加 `"headers": {"Authorization": "Bearer 令牌"}`。 |

> 说明：不同客户端的 MCP 界面字段叫法略有差异（Remote / HTTP / Streamable / SSE），
> 本质只有两点——**地址** 和 **认证头**。支持 Streamable HTTP 就用 `/mcp`；
> 只支持旧版 SSE 就用 `/sse`（配合 `/messages`）。

---

## 三、自检（可选）

本机验证 HTTP 服务是否正常：

```bat
curl http://127.0.0.1:8766/health
curl -X POST http://127.0.0.1:8766/mcp -H "Content-Type: application/json" -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/list\"}"
```

带令牌时加：`-H "Authorization: Bearer 你的令牌"`。

---

## 四、常见问题

- **连上但工具都报「无法连接知识库主程序」**：说明主程序（桌面端）没开，或 8765 端口不对；先打开助跑AI 文本知识库。
- **ChatGPT 添加连接器失败**：确认地址是 `https://` 公网地址且以 `/mcp` 结尾；隧道是否还在运行；令牌是否正确。
- **豆包/WorkBuddy 只支持 SSE**：用 `https://隧道地址/sse`。
- **端口被占用**：改 `--port 8767`，同时改隧道与客户端地址。
- **安全**：不要把无令牌的隧道地址长期公开；不用时关掉隧道与 `启动MCP服务.bat`。
