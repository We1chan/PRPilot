from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any


ALLOWED_GIT_COMMANDS: set[tuple[str, ...]] = {
    ("status", "--short"),
    ("status", "-sb"),
    ("branch", "--show-current"),
    ("remote", "-v"),
    ("rev-parse", "HEAD"),
    ("diff", "--stat"),
    ("log", "--oneline", "-5"),
}

SUSPECTED_PATH_MARKERS = [
    ".gitignore",
    "README.md",
    "docs/",
    ".vscode/",
    "node_modules/",
    "build/",
    "dist/",
    "__pycache__/",
]

MAX_GIT_OUTPUT_CHARS = 1200


def _truncate(text: str) -> str:
    if len(text) <= MAX_GIT_OUTPUT_CHARS:
        return text
    return text[:MAX_GIT_OUTPUT_CHARS] + "\n...[输出已截断]"


def _friendly_git_error(result: dict[str, Any], path: str) -> dict[str, Any] | None:
    stderr = result.get("stderr", "")
    if "detected dubious ownership" in stderr:
        safe_path = path.replace("\\", "/")
        return {
            "error": "Git 拒绝检查该仓库，因为触发了 dubious ownership 安全保护。",
            "path": path,
            "detail": "当前运行用户和仓库所有者不一致，Git 为了安全拒绝读取仓库状态。",
            "suggestion": f"如果确认这是你的仓库，可以在终端运行：git config --global --add safe.directory {safe_path}",
        }
    if result.get("returncode") not in (0, None):
        return {
            "error": "本地 Git 仓库检查失败",
            "path": path,
            "failed_command": result.get("args"),
            "stderr": stderr,
        }
    return None


def run_git(path: str, args: tuple[str, ...]) -> dict[str, Any]:
    if args not in ALLOWED_GIT_COMMANDS:
        return {"error": "该 git 命令不在白名单内", "args": list(args)}

    repo_path = Path(path).expanduser()
    if not repo_path.exists() or not repo_path.is_dir():
        return {"error": "本地仓库路径不存在或不是目录", "path": str(repo_path)}

    try:
        env = {
            **os.environ,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
        }
        completed = subprocess.run(
            ["git", *args],
            cwd=str(repo_path),
            shell=False,
            timeout=5,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
    except FileNotFoundError:
        return {"error": "未找到 git 可执行文件，请确认 Git 已安装并加入 PATH。"}
    except subprocess.TimeoutExpired:
        return {"error": "git 命令执行超时", "args": list(args)}
    except OSError as exc:
        return {"error": "git 命令执行失败", "detail": str(exc), "args": list(args)}

    return {
        "returncode": completed.returncode,
        "stdout": _truncate(completed.stdout.strip()),
        "stderr": _truncate(completed.stderr.strip()),
        "args": ["git", *args],
    }


def inspect_local_repo(path: str) -> dict[str, Any]:
    commands = {
        "status_short": ("status", "--short"),
        "status_sb": ("status", "-sb"),
        "current_branch": ("branch", "--show-current"),
        "remotes": ("remote", "-v"),
        "head_sha": ("rev-parse", "HEAD"),
        "diff_stat": ("diff", "--stat"),
        "recent_commits": ("log", "--oneline", "-5"),
    }

    raw_results: dict[str, dict[str, Any]] = {}
    first_result = run_git(path, commands["status_short"])
    raw_results["status_short"] = first_result
    early_error = _friendly_git_error(first_result, path)
    if early_error:
        return early_error

    for name, args in commands.items():
        if name == "status_short":
            continue
        raw_results[name] = run_git(path, args)

    command_errors = {
        name: result
        for name, result in raw_results.items()
        if result.get("error") or result.get("returncode") not in (0, None)
    }
    if command_errors:
        first_error = next(iter(command_errors.values()))
        friendly_error = _friendly_git_error(first_error, path)
        if friendly_error:
            friendly_error["command_errors"] = command_errors
            return friendly_error
        return {
            "error": "本地 Git 仓库检查失败",
            "path": path,
            "command_errors": command_errors,
        }

    status_short = raw_results["status_short"]["stdout"]
    diff_stat = raw_results["diff_stat"]["stdout"]
    scan_text = f"{status_short}\n{diff_stat}".replace("\\", "/")
    suspected = [marker for marker in SUSPECTED_PATH_MARKERS if marker in scan_text]

    return {
        "current_branch": raw_results["current_branch"]["stdout"],
        "head_sha": raw_results["head_sha"]["stdout"],
        "status_short": status_short,
        "status_sb": raw_results["status_sb"]["stdout"],
        "diff_stat": diff_stat,
        "recent_commits": raw_results["recent_commits"]["stdout"],
        "remotes": raw_results["remotes"]["stdout"],
        "has_uncommitted_changes": bool(status_short),
        "suspected_unrelated_changes": suspected,
        "heuristic_note": "suspected_unrelated_changes 只是根据路径名进行的启发式判断，不代表一定误改。",
    }
