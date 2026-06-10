from __future__ import annotations

from typing import Any

import requests

from config import get_settings


GITHUB_API_BASE = "https://api.github.com"
MAX_COMMENT_PREVIEW = 500


def _headers() -> dict[str, str]:
    settings = get_settings()
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "PRPilot-MCP-Agent",
    }
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    return headers


def github_get(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    url = f"{GITHUB_API_BASE}{path}"
    try:
        response = requests.get(url, headers=_headers(), params=params, timeout=20)
    except requests.RequestException as exc:
        return {
            "error": "GitHub API 请求失败",
            "detail": str(exc),
            "path": path,
        }

    if response.status_code >= 400:
        try:
            payload = response.json()
        except ValueError:
            payload = {"message": response.text[:300]}
        return {
            "error": "GitHub API 返回错误",
            "status_code": response.status_code,
            "message": payload.get("message", ""),
            "documentation_url": payload.get("documentation_url", ""),
            "path": path,
        }

    try:
        return {"data": response.json()}
    except ValueError:
        return {"error": "GitHub API 响应不是 JSON", "path": path}


def get_pr_info(owner: str, repo: str, pr_number: int) -> dict[str, Any]:
    result = github_get(f"/repos/{owner}/{repo}/pulls/{pr_number}")
    if "error" in result:
        return result

    data = result["data"]
    return {
        "title": data.get("title"),
        "state": data.get("state"),
        "draft": data.get("draft"),
        "merged": data.get("merged"),
        "mergeable": data.get("mergeable"),
        "mergeable_state": data.get("mergeable_state"),
        "head_ref": (data.get("head") or {}).get("ref"),
        "base_ref": (data.get("base") or {}).get("ref"),
        "head_sha": (data.get("head") or {}).get("sha"),
        "user_login": (data.get("user") or {}).get("login"),
        "created_at": data.get("created_at"),
        "updated_at": data.get("updated_at"),
        "html_url": data.get("html_url"),
    }


def _comment_preview(body: str | None) -> str:
    if not body:
        return ""
    text = body.replace("\r\n", "\n").strip()
    return text[:MAX_COMMENT_PREVIEW]


def get_pr_comments(owner: str, repo: str, pr_number: int) -> dict[str, Any]:
    issue_result = github_get(
        f"/repos/{owner}/{repo}/issues/{pr_number}/comments",
        params={"per_page": 100},
    )
    review_result = github_get(
        f"/repos/{owner}/{repo}/pulls/{pr_number}/comments",
        params={"per_page": 100},
    )

    errors = [item for item in (issue_result, review_result) if "error" in item]
    if errors:
        return {"error": "获取评论失败", "details": errors}

    comments: list[dict[str, Any]] = []
    for item in issue_result["data"]:
        comments.append(
            {
                "type": "issue_comment",
                "author": (item.get("user") or {}).get("login"),
                "created_at": item.get("created_at"),
                "path": None,
                "line": None,
                "body_preview": _comment_preview(item.get("body")),
            }
        )

    for item in review_result["data"]:
        comments.append(
            {
                "type": "review_comment",
                "author": (item.get("user") or {}).get("login"),
                "created_at": item.get("created_at"),
                "path": item.get("path"),
                "line": item.get("line") or item.get("original_line"),
                "body_preview": _comment_preview(item.get("body")),
            }
        )

    comments.sort(key=lambda value: value.get("created_at") or "")
    response: dict[str, Any] = {
        "comments": comments,
        "issue_comment_count": sum(1 for item in comments if item["type"] == "issue_comment"),
        "review_comment_count": sum(1 for item in comments if item["type"] == "review_comment"),
    }
    if not comments:
        response["note"] = "没有获取到 issue comments 或 review comments。"
    return response


def get_check_runs(owner: str, repo: str, ref: str) -> dict[str, Any]:
    result = github_get(
        f"/repos/{owner}/{repo}/commits/{ref}/check-runs",
        params={"per_page": 100},
    )
    if "error" in result:
        return result

    runs = result["data"].get("check_runs", [])
    simplified_runs = [
        {
            "name": item.get("name"),
            "status": item.get("status"),
            "conclusion": item.get("conclusion"),
            "html_url": item.get("html_url"),
            "started_at": item.get("started_at"),
            "completed_at": item.get("completed_at"),
        }
        for item in runs
    ]

    stats = {
        "success_count": 0,
        "failure_count": 0,
        "cancelled_count": 0,
        "in_progress_count": 0,
        "neutral_count": 0,
        "skipped_count": 0,
        "total_count": len(simplified_runs),
    }
    for item in simplified_runs:
        status = item.get("status")
        conclusion = item.get("conclusion")
        if status != "completed":
            stats["in_progress_count"] += 1
        elif conclusion == "success":
            stats["success_count"] += 1
        elif conclusion in {"failure", "timed_out", "action_required"}:
            stats["failure_count"] += 1
        elif conclusion == "cancelled":
            stats["cancelled_count"] += 1
        elif conclusion == "neutral":
            stats["neutral_count"] += 1
        elif conclusion == "skipped":
            stats["skipped_count"] += 1

    response: dict[str, Any] = {"check_runs": simplified_runs, "stats": stats}
    if not get_settings().github_token:
        response["warning"] = "未配置 GITHUB_TOKEN，当前使用匿名 GitHub API，可能遇到限流或权限不足。"
    if not simplified_runs:
        response["note"] = "没有获取到 check runs，可能是该 ref 没有 Checks，或当前 token 权限不足。"
    return response
