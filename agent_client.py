from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any


MCP_DEPENDENCY_ERROR: ModuleNotFoundError | None = None
OPENAI_DEPENDENCY_ERROR: ModuleNotFoundError | None = None
CONFIG_DEPENDENCY_ERROR: ModuleNotFoundError | None = None

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ModuleNotFoundError as exc:
    MCP_DEPENDENCY_ERROR = exc
    ClientSession = None  # type: ignore[assignment]
    StdioServerParameters = None  # type: ignore[assignment]
    stdio_client = None  # type: ignore[assignment]

try:
    from openai import OpenAI
except ModuleNotFoundError as exc:
    OPENAI_DEPENDENCY_ERROR = exc
    OpenAI = None  # type: ignore[assignment]

try:
    from config import get_settings
    from prompts import SYSTEM_PROMPT
except ModuleNotFoundError as exc:
    CONFIG_DEPENDENCY_ERROR = exc
    get_settings = None  # type: ignore[assignment]
    SYSTEM_PROMPT = ""


try:
    from rich.console import Console
except ImportError:
    Console = None


MAX_TOOL_CALLS = 8
LLM_TIMEOUT_SECONDS = 90
MCP_TOOL_TIMEOUT_SECONDS = 90
SERVER_SCRIPT = Path(__file__).with_name("mcp_server.py")
SAMPLE_INPUT = Path(__file__).with_name("data").joinpath("sample_input.txt")
GUI_FINAL_BEGIN = "__PRPILOT_FINAL_BEGIN__"
GUI_FINAL_END = "__PRPILOT_FINAL_END__"


def print_line(message: str) -> None:
    if Console:
        Console().print(message)
    else:
        print(message)


def create_openai_client() -> OpenAI:
    if OPENAI_DEPENDENCY_ERROR is not None:
        raise RuntimeError(
            f"缺少 Python 依赖包：{OPENAI_DEPENDENCY_ERROR.name}。请先运行 pip install -r requirements.txt。"
        )
    if CONFIG_DEPENDENCY_ERROR is not None:
        raise RuntimeError(
            f"缺少 Python 依赖包：{CONFIG_DEPENDENCY_ERROR.name}。请先运行 pip install -r requirements.txt。"
        )
    if get_settings is None or OpenAI is None:
        raise RuntimeError("依赖加载失败，请先运行 pip install -r requirements.txt。")

    settings = get_settings()
    if not settings.openai_api_key and not settings.openai_base_url:
        raise RuntimeError("请在 .env 中配置 OPENAI_API_KEY，或配置 OPENAI_BASE_URL 连接本地兼容服务。")

    kwargs: dict[str, Any] = {"api_key": settings.openai_api_key or "EMPTY"}
    if settings.openai_base_url:
        kwargs["base_url"] = settings.openai_base_url
    return OpenAI(**kwargs)


def mcp_tool_to_openai(tool: Any) -> dict[str, Any]:
    parameters = getattr(tool, "inputSchema", None) or getattr(tool, "input_schema", None)
    if not parameters:
        parameters = {"type": "object", "properties": {}}
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description or "",
            "parameters": parameters,
        },
    }


def serialize_mcp_result(result: Any) -> str:
    structured = getattr(result, "structuredContent", None) or getattr(result, "structured_content", None)
    if structured is not None:
        return json.dumps(structured, ensure_ascii=False, default=str)

    content_items = getattr(result, "content", []) or []
    text_parts: list[str] = []
    for item in content_items:
        text = getattr(item, "text", None)
        if text is not None:
            text_parts.append(text)
        else:
            text_parts.append(str(item))
    return "\n".join(text_parts) if text_parts else json.dumps({"note": "工具没有返回内容"}, ensure_ascii=False)


def create_chat_completion(client: OpenAI, **kwargs: Any) -> Any:
    try:
        return client.chat.completions.create(timeout=LLM_TIMEOUT_SECONDS, **kwargs)
    except Exception as exc:
        raise RuntimeError(
            f"LLM 请求失败或超过 {LLM_TIMEOUT_SECONDS} 秒无响应：{exc}"
        ) from exc


async def call_tool_with_timeout(session: Any, tool_name: str, arguments: dict[str, Any]) -> Any:
    try:
        return await asyncio.wait_for(
            session.call_tool(tool_name, arguments),
            timeout=MCP_TOOL_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError as exc:
        raise RuntimeError(
            f"MCP 工具 {tool_name} 超过 {MCP_TOOL_TIMEOUT_SECONDS} 秒没有返回。"
        ) from exc


async def run_agent(user_input: str) -> str:
    if MCP_DEPENDENCY_ERROR is not None:
        raise RuntimeError(
            f"缺少 Python 依赖包：{MCP_DEPENDENCY_ERROR.name}。请先运行 pip install -r requirements.txt。"
        )
    if ClientSession is None or StdioServerParameters is None or stdio_client is None:
        raise RuntimeError("MCP SDK 未加载，请先运行 pip install -r requirements.txt。")

    client = create_openai_client()
    settings = get_settings()

    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER_SCRIPT)],
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools_response = await session.list_tools()
            tools = [mcp_tool_to_openai(tool) for tool in tools_response.tools]
            print_line(f"[MCP] 已发现 {len(tools)} 个工具。")

            messages: list[dict[str, Any]] = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_input},
            ]

            used_tool_calls = 0
            while used_tool_calls < MAX_TOOL_CALLS:
                print_line(f"[LLM] 正在请求模型 {settings.openai_model}...")
                response = create_chat_completion(
                    client,
                    model=settings.openai_model,
                    messages=messages,
                    tools=tools,
                    tool_choice="auto",
                )
                print_line("[LLM] 已收到模型响应。")
                assistant_message = response.choices[0].message
                tool_calls = assistant_message.tool_calls or []

                assistant_entry: dict[str, Any] = {
                    "role": "assistant",
                    "content": assistant_message.content or "",
                }
                if tool_calls:
                    assistant_entry["tool_calls"] = [
                        {
                            "id": tool_call.id,
                            "type": "function",
                            "function": {
                                "name": tool_call.function.name,
                                "arguments": tool_call.function.arguments,
                            },
                        }
                        for tool_call in tool_calls
                    ]
                messages.append(assistant_entry)

                if not tool_calls:
                    return assistant_message.content or ""

                for tool_call in tool_calls:
                    tool_name = tool_call.function.name
                    if used_tool_calls >= MAX_TOOL_CALLS:
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tool_call.id,
                                "name": tool_name,
                                "content": json.dumps(
                                    {"error": "工具调用次数已达到上限，该调用未执行。"},
                                    ensure_ascii=False,
                                ),
                            }
                        )
                        continue

                    try:
                        arguments = json.loads(tool_call.function.arguments or "{}")
                    except json.JSONDecodeError:
                        arguments = {}

                    print_line(f"[MCP Tool Call] {tool_name} {json.dumps(arguments, ensure_ascii=False)}")
                    result = await call_tool_with_timeout(session, tool_name, arguments)
                    tool_content = serialize_mcp_result(result)
                    print_line(f"[MCP Tool Result] {tool_name} 返回 {len(tool_content)} 字符。")
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "name": tool_name,
                            "content": tool_content,
                        }
                    )
                    used_tool_calls += 1

            messages.append(
                {
                    "role": "user",
                    "content": "工具调用次数已达到上限。请只基于已经获得的工具结果输出最终中文报告，并说明缺失信息。",
                }
            )
            print_line(f"[LLM] 工具调用达到上限，正在请求模型 {settings.openai_model} 输出最终报告...")
            response = create_chat_completion(
                client,
                model=settings.openai_model,
                messages=messages,
                tools=tools,
                tool_choice="none",
            )
            print_line("[LLM] 已收到最终报告。")
            return response.choices[0].message.content or ""


def read_user_input(args: argparse.Namespace) -> str:
    if args.demo:
        return SAMPLE_INPUT.read_text(encoding="utf-8")
    if args.question:
        return " ".join(args.question)
    return input("请输入要分析的 PR 和本地仓库路径：\n").strip()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="PRPilot MCP Agent")
    parser.add_argument("question", nargs="*", help="可选：直接在命令行传入自然语言问题")
    parser.add_argument("--demo", action="store_true", help="读取 data/sample_input.txt 作为输入")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    user_input = read_user_input(args)
    if not user_input:
        raise SystemExit("输入为空，请提供 PR URL 或使用 --demo。")
    try:
        report = asyncio.run(run_agent(user_input))
    except RuntimeError as exc:
        print_line(f"[配置错误] {exc}")
        raise SystemExit(1) from exc
    if os.getenv("PRPILOT_GUI") == "1":
        print_line(GUI_FINAL_BEGIN)
        print_line(report)
        print_line(GUI_FINAL_END)
    else:
        print_line(report)


if __name__ == "__main__":
    main()
