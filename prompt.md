从零实现一个课程实验项目。

项目名：PRPilot MCP Agent
项目定位：开源 PR 状态分析助手
核心目标：使用 MCP（Model Context Protocol）实现一个单一用途 AI Agent。Agent 能够通过 MCP 工具查询 GitHub PR 状态、CI 检查、评论、本地 Git 仓库状态，并生成面向开源新手的下一步建议。

重要要求：
必须实现 MCP 架构：
1. 一个 MCP Server，负责暴露工具；
2. 一个 Agent Client，负责连接 MCP Server、发现工具、调用工具；
3. LLM 只负责理解用户问题、选择工具调用计划、整合工具结果；
4. 工具能力必须来自 MCP Server，而不是直接在 Agent 里调用普通 Python 函数。

实验背景：
这是“自带 Agent”（BYOA, Bring Your Own Agent）实验，要求 Agent 依赖外部工具和上下文，而不是只依赖 LLM 基础知识。

本项目必须体现：
1. 至少两个不同工具 / 技能；
2. 使用 MCP 连接 Agent 的“大脑”（LLM）和外部工具 / 本地环境；
3. 使用 AI 辅助生成样板代码；
4. 有清晰的 orchestration loop；
5. 所有 prompts 必须保存在代码仓库中；
6. 适合截图展示运行过程。

技术栈要求：
- Python 3.11+
- MCP Python SDK
- FastMCP，如果当前 MCP SDK 推荐该写法，则优先使用
- OpenAI-compatible API 作为 LLM
- Pydantic 用于参数校验
- requests 调用 GitHub REST API
- subprocess 调用本地 git 命令
- python-dotenv 读取环境变量
- rich 可选，用于美化终端输出

请生成完整项目代码，项目结构由你决定

一、整体架构要求

架构必须是：

用户输入
  ↓
agent_client.py
  ↓
连接并启动 mcp_server.py
  ↓
通过 MCP list_tools 获取工具列表
  ↓
LLM 根据用户问题决定调用哪些 MCP tools
  ↓
agent_client.py 执行 MCP call_tool
  ↓
工具结果加入 messages
  ↓
LLM 输出中文分析报告

注意：
- MCP Server 只负责工具，不直接调用 LLM。
- Agent Client 负责 orchestration loop。
- 不要把所有逻辑都塞进一个文件。
- 运行方式要简单，最好 python agent_client.py 即可。

二、MCP Server：mcp_server.py

使用 MCP Python SDK 实现 MCP Server。
如果 SDK 支持 FastMCP，请用类似下面的风格：

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("PRPilot")

@mcp.tool()
def parse_pr_url(url: str) -> dict:
    ...

@mcp.tool()
def get_pr_info(owner: str, repo: str, pr_number: int) -> dict:
    ...

if __name__ == "__main__":
    mcp.run()

如果实际 SDK API 有变化，请按当前安装版本修正。

MCP Server 至少暴露以下工具：

1. parse_pr_url
功能：
- 解析 GitHub PR URL；
- 支持格式：
  https://github.com/OWNER/REPO/pull/NUMBER
- 返回：
  owner
  repo
  pr_number
- URL 不合法时返回 error 字段。

2. get_pr_info
参数：
- owner: str
- repo: str
- pr_number: int

功能：
- 调用 GitHub REST API 获取 PR 信息；
- 返回必要字段：
  title
  state
  draft
  merged
  mergeable
  mergeable_state
  head_ref
  base_ref
  head_sha
  user_login
  created_at
  updated_at
  html_url
- 不要把完整原始 JSON 塞给 LLM。

3. get_pr_comments
参数：
- owner: str
- repo: str
- pr_number: int

功能：
- 获取 issue comments；
- 获取 review comments；
- 返回每条评论：
  type: issue_comment 或 review_comment
  author
  created_at
  path，如果有
  line，如果有
  body_preview，最多 500 字符
- 如果没有评论，返回空列表和说明。

4. get_check_runs
参数：
- owner: str
- repo: str
- ref: str

功能：
- ref 通常传 PR 的 head_sha；
- 调用 GitHub checks API；
- 返回 check runs：
  name
  status
  conclusion
  html_url
  started_at
  completed_at
- 返回统计：
  success_count
  failure_count
  cancelled_count
  in_progress_count
  neutral_count
  skipped_count
  total_count
- 如果没有 token、权限不足或没有 checks，要返回清晰 error 或 warning，而不是崩溃。

5. inspect_local_repo
参数：
- path: str

功能：
- 使用 subprocess 调用 git；
- 只能执行白名单 git 命令；
- 禁止 shell=True；
- 捕获异常并返回 error；
- 运行以下命令：
  git status --short
  git status -sb
  git branch --show-current
  git remote -v
  git rev-parse HEAD
  git diff --stat
  git log --oneline -5
- 返回：
  current_branch
  head_sha
  status_short
  status_sb
  diff_stat
  recent_commits
  remotes
  has_uncommitted_changes
  suspected_unrelated_changes

suspected_unrelated_changes 的启发式规则：
如果 status_short 或 diff_stat 包含以下路径，加入疑似无关改动：
- .gitignore
- README.md
- docs/
- .vscode/
- node_modules/
- build/
- dist/
- __pycache__/
注意最终回答中必须说明这只是启发式判断。

三、github_tools.py

把 GitHub API 逻辑放在这里。
要求：
- 使用 requests；
- 从 config.py 读取 GITHUB_TOKEN；
- 如果有 token，添加 Authorization: Bearer <token>；
- 添加请求头：
  Accept: application/vnd.github+json
  X-GitHub-Api-Version: 2022-11-28
- 封装 github_get(path: str, params: dict | None = None)；
- 对 HTTP 错误返回结构化 error，不要直接崩溃；
- 控制返回字段长度，避免 LLM 上下文过长。

四、git_tools.py

把本地 git 检查逻辑放在这里。
要求：
- subprocess.run 使用 list 参数；
- shell=False；
- timeout=10；
- cwd=path；
- 只允许执行固定白名单命令；
- 返回 stdout / stderr；
- 所有注释用中文。

五、schemas.py

用 Pydantic 定义参数模型：
- ParsePrUrlArgs
- GetPrInfoArgs
- GetPrCommentsArgs
- GetCheckRunsArgs
- InspectLocalRepoArgs

即使 MCP tool 装饰器可以自动生成 schema，也要保留这些模型，用于：
1. 文档说明；
2. 参数校验；
3. README 解释。

六、prompts.py

写 SYSTEM_PROMPT，要求：

Agent 名字是 PRPilot。
它是开源 PR 状态分析助手。
它必须依赖 MCP 工具获取事实，不允许编造 GitHub 或本地仓库信息。

最终回答必须使用中文，并包含：

# PRPilot 分析结果

## 1. PR 基本状态
包括 title、state、draft、merged、head/base 分支、作者、更新时间。

## 2. CI / Checks 状态
总结成功、失败、进行中、跳过等情况。

## 3. 评论与 Review 摘要
区分 issue comments 和 review comments。
如果评论内容不足，明确说明。

## 4. 本地仓库状态
包括当前分支、HEAD、未提交改动、diff 摘要、最近提交。

## 5. 风险点
例如：
- CI 失败；
- 有未处理 review comments；
- 本地有未提交修改；
- 可能需要 rebase；
- 疑似误改无关文件。

## 6. 建议下一步
给出有顺序的操作建议，面向开源新手。

## 7. 可选维护者回复草稿
如果有 review comments 或需要说明改动，给一个简短礼貌的中文或英文草稿。

输出要求：
- 不要啰嗦；
- 不要假装已经 merge；
- 不要假装已经看到本地文件，除非工具返回了结果；
- 对不确定内容必须写“无法确认”或“需要进一步检查”。

七、agent_client.py

实现 Agent Client。

要求：
1. 启动 MCP Server
   - 使用 stdio transport 启动本地 mcp_server.py；
   - 或者使用当前 MCP SDK 推荐的 stdio client 写法；
   - 如果 SDK API 有变化，请按当前版本修正。

2. 发现 MCP tools
   - 调用 list_tools；
   - 把 MCP tools 转换成 OpenAI-compatible tools schema，交给 LLM；
   - 保持工具名和参数一致。

3. orchestration loop
   - 用户输入自然语言；
   - 把 SYSTEM_PROMPT 和用户输入发给 LLM；
   - 如果 LLM 返回 tool_calls：
     - 打印：
       [MCP Tool Call] tool_name {args}
     - 通过 MCP call_tool 调用；
     - 把结果作为 tool message 放回对话；
     - 继续让 LLM 生成下一步；
   - 最多允许 8 次工具调用循环，防止死循环；
   - 最终输出中文分析报告。

4. 支持命令行参数
   - python agent_client.py
   - python agent_client.py --demo
   - demo 模式读取 data/sample_input.txt 作为输入；
   - demo 模式仍然真实调用 MCP 工具，不要伪造结果。

5. 兼容 OpenAI-compatible API
   - OPENAI_API_KEY
   - OPENAI_BASE_URL
   - OPENAI_MODEL
   - 如果 OPENAI_BASE_URL 为空，则使用默认 OpenAI SDK 配置。
   - 使用新版 openai Python SDK。

八、config.py

读取 .env：
- OPENAI_API_KEY
- OPENAI_BASE_URL
- OPENAI_MODEL
- GITHUB_TOKEN

提供 get_settings()。

九、requirements.txt

包含必要依赖：
- mcp
- openai
- pydantic
- requests
- python-dotenv
- rich

如果 MCP SDK 的包名或版本需要固定，请写一个合理版本范围，并在 README 中说明。

十、README.md

README 必须写清楚：

1. 项目简介；
2. 为什么这是 MCP Agent；
3. 实验要求对应关系：
   - 工具使用 / 技能：
     GitHub PR 查询、评论查询、CI 查询、本地 Git 检查；
   - 上下文集成：
     使用 MCP Server 暴露工具，Agent Client 通过 MCP 调用；
   - Vibe Coding：
     使用 Codex 生成 MCP Server、Pydantic schema、API 请求、orchestration loop 等样板代码；
4. 安装步骤；
5. .env 配置；
6. 如何运行；
7. demo 模式；
8. 推荐截图：
   - MCP Server 工具调用日志；
   - PR 基本状态分析；
   - CI / comments 分析；
   - 本地 git 状态分析；
9. 安全限制：
   - 只读 GitHub API；
   - 本地只执行白名单 git 命令；
   - 不使用 shell=True；
   - 不会自动 push、merge、comment；
10. 开发反思草稿：
   - 提到 Codex 在开发 MCP 时容易生成过时 SDK API；
   - 例如 stdio client/server 写法和 FastMCP 装饰器容易不匹配；
   - 解决方法：
     固定 SDK 版本、隔离 mcp_server.py 和 agent_client.py、先用 list_tools 验证工具注册，再接入 LLM。

十一、data/sample_input.txt

内容写：
分析 https://github.com/MaaAssistantArknights/MaaAssistantArknights/pull/16841
本地仓库路径是 D:\Coding\MAAdev\MaaAssistantArknights

十二、重要安全要求

inspect_local_repo 只能执行这些 git 命令：
- git status --short
- git status -sb
- git branch --show-current
- git remote -v
- git rev-parse HEAD
- git diff --stat
- git log --oneline -5

禁止：
- git push
- git reset
- git clean
- git checkout
- git rebase
- git merge
- 任意 shell 命令
- shell=True

十三、代码质量要求

- 给出完整可运行代码；
- 不要写伪代码；
- 不要省略文件；
- 所有代码注释用中文；
- 错误信息要清楚；
- README 可以直接用于课程提交；
- 先保证最小可运行版本，不要做 Web 前端；
- 如果 MCP SDK 的写法不确定，请在代码里选择一种当前稳定写法，并在 README 说明如何排错。

请现在直接生成所有文件的完整内容。
