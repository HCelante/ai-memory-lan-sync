from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

log = logging.getLogger(__name__)


class AiMemoryClient:
    def __init__(
        self,
        base_url: str,
        *,
        auth_token: str = "",
        timeout: float = 30.0,
        label: str = "client",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.auth_token = auth_token.strip()
        self.timeout = timeout
        self.label = label

    def _headers(self, content_type: str | None = None) -> dict[str, str]:
        headers = {"Accept": "application/json", "User-Agent": "ai-memory-lan-sync/1.0"}
        if content_type:
            headers["Content-Type"] = content_type
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        return headers

    def request(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        expect_json: bool = True,
    ) -> Any:
        url = self.base_url + path
        if query:
            qs = urllib.parse.urlencode(
                {k: v for k, v in query.items() if v is not None}
            )
            url = f"{url}?{qs}"

        data = None
        headers = self._headers("application/json" if body is not None else None)
        if body is not None:
            data = json.dumps(body).encode("utf-8")

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                if not expect_json:
                    return raw
                if not raw:
                    return None
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            payload = exc.read().decode("utf-8", errors="replace")
            raise AiMemoryHttpError(exc.code, payload, url) from exc
        except urllib.error.URLError as exc:
            raise AiMemoryHttpError(0, str(exc.reason), url) from exc

    def list_workspaces(self) -> list[dict[str, Any]]:
        data = self.request("GET", "/api/v1/workspaces")
        return data if isinstance(data, list) else []

    def list_projects(self, workspace: str) -> list[dict[str, Any]]:
        data = self.request(
            "GET", "/api/v1/projects", query={"workspace": workspace}
        )
        return data if isinstance(data, list) else []

    def list_pages(self, workspace: str, project: str) -> list[dict[str, Any]]:
        ws = urllib.parse.quote(workspace, safe="")
        proj = urllib.parse.quote(project, safe="")
        data = self.request(
            "GET", f"/api/v1/workspaces/{ws}/projects/{proj}/pages"
        )
        return data if isinstance(data, list) else []

    def get_page(
        self, workspace: str, project: str, path: str
    ) -> dict[str, Any] | None:
        ws = urllib.parse.quote(workspace, safe="")
        proj = urllib.parse.quote(project, safe="")
        # path may contain slashes — keep them
        encoded = "/".join(urllib.parse.quote(part, safe="") for part in path.split("/"))
        try:
            data = self.request(
                "GET", f"/api/v1/workspaces/{ws}/projects/{proj}/pages/{encoded}"
            )
        except AiMemoryHttpError as exc:
            if exc.status == 404:
                return None
            raise
        return data if isinstance(data, dict) else None

    def page_exists(self, workspace: str, project: str, path: str) -> bool:
        return self.get_page(workspace, project, path) is not None

    def write_page(
        self,
        *,
        workspace: str,
        project: str,
        path: str,
        body: str,
        title: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "workspace": workspace,
            "project": project,
            "path": path,
            "body": body,
        }
        if title:
            payload["title"] = title
        data = self.request("POST", "/admin/write-page", body=payload)
        return data if isinstance(data, dict) else {}

    def health(self) -> bool:
        try:
            self.list_workspaces()
            return True
        except Exception as exc:  # noqa: BLE001
            log.debug("%s health failed: %s", self.label, exc)
            return False


class AiMemoryHttpError(Exception):
    def __init__(self, status: int, body: str, url: str) -> None:
        self.status = status
        self.body = body
        self.url = url
        super().__init__(f"HTTP {status} for {url}: {body[:200]}")
