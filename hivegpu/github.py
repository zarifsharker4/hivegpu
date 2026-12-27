"""Minimal GitHub REST client used by HiveGPU workers and CLI."""
from __future__ import annotations

import base64
import json
import time
from typing import Any, Callable, Dict, List, Optional

import requests

API_URL = "https://api.github.com"
UPLOAD_URL = "https://uploads.github.com"


class GitHubError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"GitHub API error {status}: {message}")
        self.status = status
        self.message = message


def _message(resp: requests.Response) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict) and data.get("message"):
            return str(data["message"])
    except Exception:
        pass
    return (resp.text or resp.reason or "request failed")[:300]


class GitHub:
    """A tiny client for one repository. Needs a token with Contents: read and write."""

    def __init__(self, token: str, owner: str, repo: str, api_url: str = API_URL,
                 upload_url: str = UPLOAD_URL, session: Optional[requests.Session] = None):
        if not token:
            raise GitHubError(401, "No GitHub token. Set HIVE_REPO_TOKEN or pass --token.")
        self.token = token
        self.owner = owner
        self.repo = repo
        self.api_url = api_url.rstrip("/")
        self.upload_url = upload_url.rstrip("/")
        self.session = session or requests.Session()
        self.session.headers.update({
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "hivegpu/0.1",
        })

    def _repo(self, path: str = "") -> str:
        path = path.lstrip("/")
        base = f"/repos/{self.owner}/{self.repo}"
        return base + ("/" + path if path else "")

    def request(self, method: str, url: str, retries: int = 3, **kwargs: Any) -> requests.Response:
        if not url.startswith("http"):
            url = self.api_url + url
        timeout = kwargs.pop("timeout", 60)
        last_error: Optional[Exception] = None
        for attempt in range(retries):
            try:
                resp = self.session.request(method, url, timeout=timeout, **kwargs)
            except requests.RequestException as exc:
                last_error = exc
                time.sleep(1.5 * (attempt + 1))
                continue
            if (resp.status_code in (403, 429) and resp.headers.get("X-RateLimit-Remaining") == "0"
                    and attempt < retries - 1):
                reset = int(resp.headers.get("X-RateLimit-Reset", "0") or 0)
                time.sleep(min(max(reset - int(time.time()), 2), 60))
                continue
            if resp.status_code >= 500 and attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            return resp
        raise GitHubError(0, f"network error: {last_error}")

    def get_file(self, path: str) -> Optional[Dict[str, Any]]:
        """Return {"bytes": bytes, "sha": str, "size": int}, or None when missing."""
        path = path.lstrip("/")
        resp = self.request("GET", self._repo("contents/" + path))
        if resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            raise GitHubError(resp.status_code, _message(resp))
        data = resp.json()
        if isinstance(data, list):
            raise GitHubError(400, f"{path} is a directory, not a file")
        raw = b""
        if data.get("encoding") == "base64" and data.get("content"):
            raw = base64.b64decode(data["content"])
        if data.get("size", 0) > len(raw):
            raw_resp = self.request("GET", self._repo("contents/" + path), headers={"Accept": "application/vnd.github.raw+json"})
            if raw_resp.status_code == 200:
                raw = raw_resp.content
        return {"bytes": raw, "sha": data["sha"], "size": int(data.get("size", len(raw)))}

    def get_text(self, path: str, default: Optional[str] = None) -> Optional[str]:
        found = self.get_file(path)
        if found is None:
            return default
        return found["bytes"].decode("utf-8", errors="replace")

    def get_json(self, path: str, default: Any = None) -> Any:
        text = self.get_text(path)
        if text is None or not text.strip():
            return default
        return json.loads(text)

    def put_file(self, path: str, content: Any, message: str, sha: Optional[str] = None) -> Dict[str, Any]:
        if isinstance(content, str):
            content = content.encode("utf-8")
        body: Dict[str, Any] = {"message": message, "content": base64.b64encode(content).decode("ascii")}
        if sha:
            body["sha"] = sha
        resp = self.request("PUT", self._repo("contents/" + path.lstrip("/")), json=body)
        if resp.status_code >= 400:
            raise GitHubError(resp.status_code, _message(resp))
        return resp.json()

    def create_file(self, path: str, content: Any, message: str) -> bool:
        """Create a file only when it does not exist yet. Used to claim jobs atomically."""
        if self.get_file(path) is not None:
            return False
        try:
            self.put_file(path, content, message)
            return True
        except GitHubError as exc:
            if exc.status in (409, 422):
                return False
            raise

    def update_json(self, path: str, updater: Callable[[Any], Any], message: str, retries: int = 4) -> Any:
        """Read, change and write a JSON file. updater(current) returns the new value."""
        for attempt in range(retries):
            found = self.get_file(path)
            current = None
            if found is not None and found["bytes"].strip():
                current = json.loads(found["bytes"].decode("utf-8"))
            new_value = updater(current)
            if new_value is None:
                return current
            try:
                self.put_file(path, json.dumps(new_value, indent=2) + "\n", message,
                              sha=found["sha"] if found else None)
                return new_value
            except GitHubError as exc:
                if exc.status in (409, 422) and attempt < retries - 1:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise
        raise GitHubError(409, f"could not update {path} after {retries} retries")

    def delete_file(self, path: str, message: str, sha: Optional[str] = None) -> bool:
        path = path.lstrip("/")
        if sha is None:
            found = self.get_file(path)
            if found is None:
                return False
            sha = found["sha"]
        resp = self.request("DELETE", self._repo("contents/" + path), json={"message": message, "sha": sha})
        if resp.status_code == 404:
            return False
        if resp.status_code >= 400:
            raise GitHubError(resp.status_code, _message(resp))
        return True

    def list_dir(self, path: str = "") -> List[Dict[str, Any]]:
        path = path.strip("/")
        url = self._repo("contents/" + path) if path else self._repo("contents")
        resp = self.request("GET", url)
        if resp.status_code == 404:
            return []
        if resp.status_code >= 400:
            raise GitHubError(resp.status_code, _message(resp))
        data = resp.json()
        if isinstance(data, dict):
            return [data]
        return list(data)

    def ensure_release(self, tag: str, name: Optional[str] = None, body: str = "") -> Dict[str, Any]:
        resp = self.request("GET", self._repo("releases/tags/" + tag))
        if resp.status_code == 200:
            return resp.json()
        resp = self.request("POST", self._repo("releases"), json={
            "tag_name": tag,
            "name": name or tag,
            "body": body or f"HiveGPU large artifacts ({tag}). Files that are too big for the git repo live here.",
        })
        if resp.status_code == 422:
            again = self.request("GET", self._repo("releases/tags/" + tag))
            if again.status_code == 200:
                return again.json()
        if resp.status_code >= 400:
            raise GitHubError(resp.status_code, _message(resp))
        return resp.json()

    def upload_release_asset(self, release_id: int, filename: str, data: bytes,
                             content_type: str = "application/octet-stream") -> Dict[str, Any]:
        url = f"{self.upload_url}/repos/{self.owner}/{self.repo}/releases/{release_id}/assets"
        headers = {"Content-Type": content_type, "Accept": "application/vnd.github+json"}
        resp = self.request("POST", url, params={"name": filename}, data=data, headers=headers, timeout=600)
        if resp.status_code == 422:
            release = self.request("GET", self._repo(f"releases/{release_id}")).json()
            for asset in release.get("assets", []):
                if asset.get("name") == filename:
                    self.request("DELETE", self._repo(f"releases/assets/{asset['id']}"))
            resp = self.request("POST", url, params={"name": filename}, data=data, headers=headers, timeout=600)
        if resp.status_code >= 400:
            raise GitHubError(resp.status_code, _message(resp))
        return resp.json()

    def download_release_asset(self, asset_id: int) -> bytes:
        resp = self.request("GET", self._repo(f"releases/assets/{asset_id}"),
                            headers={"Accept": "application/octet-stream"}, timeout=600)
        if resp.status_code >= 400:
            raise GitHubError(resp.status_code, _message(resp))
        return resp.content

    def list_releases(self) -> List[Dict[str, Any]]:
        resp = self.request("GET", self._repo("releases"), params={"per_page": 100})
        if resp.status_code >= 400:
            raise GitHubError(resp.status_code, _message(resp))
        return resp.json()
