from __future__ import annotations

from urllib.parse import urlparse

from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError

from git_tools import inspect_local_repo as inspect_local_repo_impl
from github_tools import get_check_runs as get_check_runs_impl
from github_tools import get_pr_comments as get_pr_comments_impl
from github_tools import get_pr_info as get_pr_info_impl
from schemas import (
    GetCheckRunsArgs,
    GetPrCommentsArgs,
    GetPrInfoArgs,
    InspectLocalRepoArgs,
    ParsePrUrlArgs,
)


mcp = FastMCP("PRPilot")


def _validation_error(exc: ValidationError) -> dict:
    return {"error": "参数校验失败", "details": exc.errors()}


@mcp.tool()
def parse_pr_url(url: str) -> dict:
    """解析 GitHub PR URL，返回 owner、repo 和 pr_number。"""
    try:
        args = ParsePrUrlArgs(url=url)
    except ValidationError as exc:
        return _validation_error(exc)

    parsed = urlparse(args.url)
    parts = [part for part in parsed.path.split("/") if part]
    if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() != "github.com":
        return {"error": "URL 必须是 github.com 上的 PR 链接。"}
    if len(parts) != 4 or parts[2] != "pull":
        return {"error": "URL 格式应为 https://github.com/OWNER/REPO/pull/NUMBER。"}
    try:
        pr_number = int(parts[3])
    except ValueError:
        return {"error": "PR 编号必须是整数。"}
    if pr_number <= 0:
        return {"error": "PR 编号必须大于 0。"}
    return {"owner": parts[0], "repo": parts[1], "pr_number": pr_number}


@mcp.tool()
def get_pr_info(owner: str, repo: str, pr_number: int) -> dict:
    """获取 GitHub PR 的精简状态信息。"""
    try:
        args = GetPrInfoArgs(owner=owner, repo=repo, pr_number=pr_number)
    except ValidationError as exc:
        return _validation_error(exc)
    return get_pr_info_impl(args.owner, args.repo, args.pr_number)


@mcp.tool()
def get_pr_comments(owner: str, repo: str, pr_number: int) -> dict:
    """获取 PR 的 issue comments 和 review comments 摘要。"""
    try:
        args = GetPrCommentsArgs(owner=owner, repo=repo, pr_number=pr_number)
    except ValidationError as exc:
        return _validation_error(exc)
    return get_pr_comments_impl(args.owner, args.repo, args.pr_number)


@mcp.tool()
def get_check_runs(owner: str, repo: str, ref: str) -> dict:
    """获取 commit ref 对应的 GitHub Checks 状态。"""
    try:
        args = GetCheckRunsArgs(owner=owner, repo=repo, ref=ref)
    except ValidationError as exc:
        return _validation_error(exc)
    return get_check_runs_impl(args.owner, args.repo, args.ref)


@mcp.tool()
async def inspect_local_repo(path: str) -> dict:
    """检查本地 Git 仓库状态，仅执行白名单 git 命令。"""
    try:
        args = InspectLocalRepoArgs(path=path)
    except ValidationError as exc:
        return _validation_error(exc)
    try:
        return inspect_local_repo_impl(args.path)
    except Exception as exc:
        return {
            "error": "本地 Git 仓库检查异常",
            "path": args.path,
            "detail": str(exc),
        }


if __name__ == "__main__":
    mcp.run()
