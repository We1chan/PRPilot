from pydantic import BaseModel, Field


class ParsePrUrlArgs(BaseModel):
    url: str = Field(..., description="GitHub PR URL，例如 https://github.com/OWNER/REPO/pull/123")


class GetPrInfoArgs(BaseModel):
    owner: str = Field(..., min_length=1, description="GitHub 仓库 owner")
    repo: str = Field(..., min_length=1, description="GitHub 仓库名")
    pr_number: int = Field(..., ge=1, description="PR 编号")


class GetPrCommentsArgs(BaseModel):
    owner: str = Field(..., min_length=1, description="GitHub 仓库 owner")
    repo: str = Field(..., min_length=1, description="GitHub 仓库名")
    pr_number: int = Field(..., ge=1, description="PR 编号")


class GetCheckRunsArgs(BaseModel):
    owner: str = Field(..., min_length=1, description="GitHub 仓库 owner")
    repo: str = Field(..., min_length=1, description="GitHub 仓库名")
    ref: str = Field(..., min_length=1, description="commit SHA、branch 或 tag，通常使用 PR head_sha")


class InspectLocalRepoArgs(BaseModel):
    path: str = Field(..., min_length=1, description="本地 Git 仓库路径")
