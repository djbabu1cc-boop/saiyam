"""GitHub Contents API publisher with dry-run preview, retries, and rate-limit handling."""

from __future__ import annotations

import base64
import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

from .models import FileChange, PublishResult

GITHUB_API_BASE = "https://api.github.com"

LogCallback = Callable[[str], None]


def git_blob_sha(data: bytes) -> str:
    """Compute the exact Git blob SHA-1 used by GitHub's Contents API."""
    header = f"blob {len(data)}\0".encode("utf-8")
    return hashlib.sha1(header + data).hexdigest()


class GitHubAPIError(RuntimeError):
    """Raised when a GitHub API request fails after retries."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class GitHubPublisher:
    """Publishes extracted files to a GitHub repository via the Contents API."""

    def __init__(
        self,
        repo: str,
        token: str,
        branch: str = "main",
        base_path: str = "extracted",
        *,
        api_base: str = GITHUB_API_BASE,
        max_retries: int = 3,
        timeout: int = 30,
    ) -> None:
        repo = repo.strip().strip("/")
        if "/" not in repo:
            raise ValueError(f"Repository must be in 'owner/repo' format, got: '{repo}'")
        if not token or not token.strip():
            raise ValueError(
                "GitHub token is missing. Set GITHUB_TOKEN in .env or environment, "
                "or provide it at runtime."
            )
        self.repo = repo
        self.token = token.strip()
        self.branch = branch.strip() or "main"
        self.base_path = base_path.strip().strip("/")
        self.api_base = api_base.rstrip("/")
        self.max_retries = max_retries
        self.timeout = timeout

    def _repo_path_for(self, local_file: Path) -> str:
        if self.base_path:
            return f"{self.base_path}/{local_file.name}"
        return local_file.name

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, object] | None = None,
    ) -> tuple[int, dict[str, object]]:
        url = f"{self.api_base}{path}"
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "PDF-OCR-Extractor/1.0",
        }
        body: bytes | None = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"

        last_err: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            req = urllib.request.Request(url, data=body, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = resp.read().decode("utf-8")
                    data = json.loads(raw) if raw else {}
                    return resp.status, data
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="replace")
                status = exc.code
                if status == 404 and method == "GET":
                    return 404, {}
                if status in (429, 500, 502, 503, 504) or (
                    status == 403 and exc.headers.get("X-RateLimit-Remaining") == "0"
                ):
                    retry_after = exc.headers.get("Retry-After")
                    wait = float(retry_after) if retry_after and retry_after.isdigit() else (2 ** attempt)
                    if attempt < self.max_retries:
                        time.sleep(min(wait, 30.0))
                        last_err = GitHubAPIError(f"HTTP {status}: {err_body}", status)
                        continue
                raise GitHubAPIError(
                    f"GitHub API {method} {path} failed (HTTP {status}): {err_body[:400]}",
                    status_code=status,
                ) from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_err = exc
                if attempt < self.max_retries:
                    time.sleep(2 ** attempt)
                    continue
                raise GitHubAPIError(f"Network error contacting GitHub API: {exc}") from exc

        raise GitHubAPIError(f"Request failed after {self.max_retries} attempts: {last_err}")

    def _get_existing_file_sha(self, repo_path: str) -> str | None:
        encoded = urllib.parse.quote(repo_path, safe="/")
        query = urllib.parse.urlencode({"ref": self.branch})
        status, data = self._request("GET", f"/repos/{self.repo}/contents/{encoded}?{query}")
        if status == 404:
            return None
        sha = data.get("sha")
        return str(sha) if sha else None

    def plan_changes(
        self,
        local_files: list[Path],
        log_cb: LogCallback | None = None,
    ) -> list[FileChange]:
        """Compare local files against GitHub repo contents to build a dry-run plan."""
        changes: list[FileChange] = []
        for lf in local_files:
            if not lf.is_file():
                continue
            raw = lf.read_bytes()
            local_sha = git_blob_sha(raw)
            repo_path = self._repo_path_for(lf)
            if log_cb:
                log_cb(f"Checking {self.repo}:{self.branch}/{repo_path} ...")
            existing_sha = self._get_existing_file_sha(repo_path)
            if existing_sha is None:
                changes.append(
                    FileChange(
                        local_path=str(lf),
                        repo_path=repo_path,
                        action="create",
                        size_bytes=len(raw),
                        existing_sha=None,
                        reason="File does not exist on target branch",
                    )
                )
            elif existing_sha == local_sha:
                changes.append(
                    FileChange(
                        local_path=str(lf),
                        repo_path=repo_path,
                        action="unchanged",
                        size_bytes=len(raw),
                        existing_sha=existing_sha,
                        reason="Identical SHA on target branch",
                    )
                )
            else:
                changes.append(
                    FileChange(
                        local_path=str(lf),
                        repo_path=repo_path,
                        action="update",
                        size_bytes=len(raw),
                        existing_sha=existing_sha,
                        reason="Content differs from target branch",
                    )
                )
        return changes

    def publish(
        self,
        local_files: list[Path],
        *,
        commit_message: str = "chore: publish extracted PDF text",
        dry_run: bool = False,
        log_cb: LogCallback | None = None,
    ) -> PublishResult:
        """Preview or upload files to GitHub."""
        changes = self.plan_changes(local_files, log_cb=log_cb)
        result = PublishResult(
            dry_run=dry_run,
            repo=self.repo,
            branch=self.branch,
            changes=changes,
        )

        if dry_run:
            result.skipped = sum(1 for c in changes if c.action == "unchanged")
            return result

        for change in changes:
            if change.action == "unchanged":
                result.skipped += 1
                if log_cb:
                    log_cb(f"SKIP (unchanged): {change.repo_path}")
                continue

            try:
                raw = Path(change.local_path).read_bytes()
                encoded_content = base64.b64encode(raw).decode("ascii")
                payload: dict[str, object] = {
                    "message": f"{commit_message} ({Path(change.local_path).name})",
                    "content": encoded_content,
                    "branch": self.branch,
                }
                if change.existing_sha:
                    payload["sha"] = change.existing_sha

                encoded_path = urllib.parse.quote(change.repo_path, safe="/")
                self._request("PUT", f"/repos/{self.repo}/contents/{encoded_path}", payload=payload)
                result.uploaded += 1
                if log_cb:
                    log_cb(f"{change.action.upper()} OK: {change.repo_path}")
            except Exception as exc:
                result.failed += 1
                msg = f"Failed to {change.action} {change.repo_path}: {exc}"
                result.errors.append(msg)
                if log_cb:
                    log_cb(f"ERROR: {msg}")

        return result
