"""GitHub Actions adapter (optional, read-only).

Configured when PLATFORM_GITHUB_REPOSITORY (owner/name) is set on the dashboard server.
GITHUB_TOKEN is optional (public repositories need none) and is only ever sent to
api.github.com; it is never returned or displayed. Run data is limited to public
metadata: name, status, conclusion, commit, branch, timestamps and link.
"""

import json
import os
import re
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API = "https://api.github.com"
REPOSITORY = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
NEEDS = ("PLATFORM_GITHUB_REPOSITORY", "GITHUB_TOKEN (optional, read-only)")


class GitHubError(Exception):
    pass


@dataclass(frozen=True)
class WorkflowRun:
    id: int
    workflow: str
    status: str
    conclusion: str | None
    commit_sha: str
    branch: str
    event: str
    created_at: str
    updated_at: str
    url: str


class GitHubActions:
    def __init__(self, repository: str | None = None, token: str | None = None, opener=urlopen):
        self.repository = repository if repository is not None else os.getenv(
            "PLATFORM_GITHUB_REPOSITORY", "")
        self._token = token if token is not None else os.getenv("GITHUB_TOKEN", "")
        self._open = opener

    @property
    def configured(self) -> bool:
        return bool(REPOSITORY.match(self.repository or ""))

    def runs(self, limit: int = 20, workflow_file: str | None = None) -> list[WorkflowRun]:
        if not self.configured:
            raise GitHubError("GitHub integration is not configured")
        limit = max(1, min(limit, 100))
        path = f"/repos/{self.repository}/actions"
        if workflow_file:
            if not re.fullmatch(r"[\w.-]+\.ya?ml", workflow_file):
                raise GitHubError("invalid workflow file name")
            path += f"/workflows/{workflow_file}"
        request = Request(f"{API}{path}/runs?per_page={limit}",
                          headers={"Accept": "application/vnd.github+json",
                                   "X-GitHub-Api-Version": "2022-11-28",
                                   "User-Agent": "data-product-platform-dashboard"})
        if self._token:
            request.add_header("Authorization", f"Bearer {self._token}")
        try:
            with self._open(request, timeout=5) as response:
                payload = json.load(response)
        except HTTPError as exc:
            raise GitHubError(f"GitHub API returned HTTP {exc.code}") from None
        except (URLError, OSError, ValueError) as exc:
            raise GitHubError(f"GitHub API unreachable ({type(exc).__name__})") from None
        return [WorkflowRun(
            id=run["id"], workflow=run.get("name") or "", status=run.get("status") or "",
            conclusion=run.get("conclusion"), commit_sha=run.get("head_sha") or "",
            branch=run.get("head_branch") or "", event=run.get("event") or "",
            created_at=run.get("created_at") or "", updated_at=run.get("updated_at") or "",
            url=run.get("html_url") or "",
        ) for run in payload.get("workflow_runs", [])]
