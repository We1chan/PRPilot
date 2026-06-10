# PRPilot MCP Agent

PRPilot 是一个面向开源新手的 PR 状态分析助手。用户给出 GitHub PR 链接和可选的本地仓库路径后，Agent 会通过 MCP 工具查询 PR 基本状态、CI / Checks、评论与 Review、本地 Git 状态，并生成中文下一步建议。

## 为什么这是 MCP Agent

本项目把“大脑”和“工具”分开：

- `mcp_server.py` 只负责暴露 MCP tools，不调用 LLM。
- `agent_client.py` 负责启动 MCP Server、`list_tools` 发现工具、调用 LLM、执行 `call_tool`，并把工具结果放回对话。
- LLM 只负责理解问题、规划工具调用、整合结果，不直接调用 GitHub API 或本地 git 命令。

运行链路如下：

```text
用户输入
  ↓
agent_client.py
  ↓
stdio 启动 mcp_server.py
  ↓
MCP list_tools 发现工具
  ↓
LLM 决定调用哪些 MCP tools
  ↓
agent_client.py 执行 MCP call_tool
  ↓
工具结果加入 messages
  ↓
LLM 输出中文分析报告
```

## 实验要求对应关系

工具使用 / 技能：

- GitHub PR 查询：`get_pr_info`
- 评论查询：`get_pr_comments`
- CI 查询：`get_check_runs`
- 本地 Git 检查：`inspect_local_repo`
- URL 解析：`parse_pr_url`

上下文集成：

- MCP Server 暴露工具能力。
- Agent Client 通过 MCP 连接 LLM 和外部 API / 本地环境。
- 所有事实信息来自 MCP 工具结果。

Vibe Coding：

- 使用 Codex 生成 MCP Server、Pydantic schema、GitHub API 请求、本地 git 白名单检查、orchestration loop 等样板代码。
- 重点放在系统提示词、工具边界和调度流程上。

## 项目结构

```text
.
├── agent_client.py          # Agent orchestration loop
├── mcp_server.py            # MCP Server 和工具注册
├── github_tools.py          # GitHub REST API 只读请求
├── git_tools.py             # 本地 git 白名单检查
├── schemas.py               # Pydantic 参数模型
├── config.py                # .env 配置读取
├── prompts.py               # 系统提示词
├── gui.py                   # Tkinter 桌面图形界面
├── requirements.txt
├── start.bat                # 命令行一键启动
├── start_gui.bat            # GUI 一键启动
├── data/
│   └── sample_input.txt
└── docs/
    └── brief_report.md      # 课程简短报告草稿
```

## 安装步骤

建议使用 Python 3.11+：

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

如果 MCP SDK API 后续变化，优先检查：

```bash
python -c "from mcp.server.fastmcp import FastMCP; from mcp import ClientSession, StdioServerParameters; from mcp.client.stdio import stdio_client; print('ok')"
```

## .env 配置

复制 `.env.example` 为 `.env`：

```text
OPENAI_API_KEY=你的 OpenAI-compatible API Key
OPENAI_BASE_URL=可选，兼容服务地址；为空时使用 OpenAI SDK 默认地址
OPENAI_MODEL=gpt-4o-mini
GITHUB_TOKEN=可选，建议填写以提高 GitHub API 限额
```

说明：

- `OPENAI_API_KEY` 或 `OPENAI_BASE_URL` 至少应配置一种可用 LLM 连接方式。
- `GITHUB_TOKEN` 不配置时，公开仓库通常仍可匿名访问，但更容易限流，部分 Checks 也可能权限不足。

DeepSeek 配置示例：

```text
OPENAI_API_KEY=你的 DeepSeek API Key
OPENAI_BASE_URL=https://api.deepseek.com
OPENAI_MODEL=deepseek-v4-flash
GITHUB_TOKEN=可选
```

GUI 的 `API 配置` 弹窗里也有 `DeepSeek 预设` 按钮，会自动填入 Base URL 和模型名。

## 如何运行

图形界面：

```bat
start_gui.bat
```

打开窗口后，先点击左侧 `API 配置`。如果使用 DeepSeek，点击 `DeepSeek 预设`，填写 API Key 后保存；其他 OpenAI-compatible 服务则手动填写 `OPENAI_API_KEY`、`OPENAI_BASE_URL` 和 `OPENAI_MODEL`。

GUI 的最终回复区使用 `markdown-it-py` + `tkinterweb` 渲染 Markdown，会按 HTML/CSS 显示标题、表格、列表、代码块和引用。

一键启动：

```bat
start.bat
```

一键运行 demo：

```bat
start.bat --demo
```

交互模式：

```bash
python agent_client.py
```

直接传入问题：

```bash
python agent_client.py "分析 https://github.com/OWNER/REPO/pull/123，本地仓库路径是 D:\path\repo"
```

demo 模式：

```bash
python agent_client.py --demo
```

demo 会读取 `data/sample_input.txt`，但仍然真实调用 MCP 工具，不会伪造结果。

## 推荐截图

课程报告建议放 3 到 4 张截图：

- 终端出现 `[MCP] 已发现 5 个工具` 和 `[MCP Tool Call] ...` 的截图。
- PR 基本状态分析截图。
- CI / Checks 与 comments 分析截图。
- 本地 Git 状态分析截图。

## 安全限制

- GitHub API 只做只读 GET 请求。
- 本地仓库只执行固定白名单 git 命令。
- `subprocess.run` 使用 list 参数，`shell=False`。
- 不会自动 `push`、`merge`、`comment`、`checkout`、`rebase`、`reset` 或 `clean`。

如果本地仓库检查返回 `dubious ownership`，说明 Git 发现当前运行用户和仓库所有者不一致。确认该目录是你的仓库后，可以在普通终端运行工具提示的命令，例如：

```bash
git config --global --add safe.directory D:/Coding/MAAdev/MaaAssistantArknights
```

`inspect_local_repo` 允许的命令只有：

```text
git status --short
git status -sb
git branch --show-current
git remote -v
git rev-parse HEAD
git diff --stat
git log --oneline -5
```

## 开发反思草稿

本项目使用 Codex 快速生成 MCP Server、Pydantic 参数模型、GitHub API 请求逻辑和 Agent orchestration loop。一个具体技术障碍是 MCP Python SDK 的写法容易随版本变化，例如 FastMCP 工具注册和 stdio client 的导入路径如果混用旧示例，会出现工具无法注册或 Client 无法初始化的问题。

工程上的解决方法是把 `mcp_server.py` 和 `agent_client.py` 隔离，先固定 `requirements.txt` 中的 `mcp>=1.9,<2.0`，再单独验证 `list_tools` 是否能发现全部工具，最后才接入 LLM 工具调用。这样可以把协议层问题和 LLM 推理问题分开排查，避免把 SDK API 错误误判成提示词问题。
