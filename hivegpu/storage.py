"""Artifact storage. Small files go into the repo. Big files go to GitHub Releases or Hugging Face."""
from __future__ import annotations

import datetime as _dt
import hashlib
import io
import os
import re
from typing import Any, Dict, List, Optional

import requests

from .github import GitHub, GitHubError

DEFAULT_SMALL_LIMIT_MB = 16
RELEASE_TAG = "artifacts"


def small_limit_bytes() -> int:
    try:
        return int(float(os.environ.get("HIVE_SMALL_FILE_MB", DEFAULT_SMALL_LIMIT_MB)) * 1024 * 1024)
    except ValueError:
        return DEFAULT_SMALL_LIMIT_MB * 1024 * 1024


def safe_name(name: str) -> str:
    name = str(name).replace("\\", "/").split("/")[-1]
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip(".-")
    return name or "file.bin"


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class ArtifactStore:
    """Upload and download artifacts, routing by size. No manual step is needed by users."""

    def __init__(self, gh: GitHub, releases_tag: str = RELEASE_TAG, small_limit: Optional[int] = None,
                 hf_repo: Optional[str] = None, hf_token: Optional[str] = None):
        self.gh = gh
        self.releases_tag = releases_tag
        self.small_limit = small_limit if small_limit is not None else small_limit_bytes()
        self.hf_repo = hf_repo or os.environ.get("HIVE_HF_REPO") or None
        self.hf_token = hf_token or os.environ.get("HIVE_HF_TOKEN") or None

    def upload_release(self, asset_name: str, data: bytes) -> Dict[str, Any]:
        release = self.gh.ensure_release(self.releases_tag, name="HiveGPU artifacts")
        asset = self.gh.upload_release_asset(int(release["id"]), asset_name, data)
        return {
            "backend": "release",
            "release_tag": self.releases_tag,
            "asset": asset_name,
            "asset_id": asset.get("id"),
            "url": asset.get("browser_download_url"),
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "created_at": now_iso(),
        }

    def upload_hf(self, path_in_repo: str, data: bytes) -> Optional[Dict[str, Any]]:
        if not (self.hf_repo and self.hf_token):
            return None
        try:
            from huggingface_hub import HfApi  # type: ignore
        except ImportError:
            return None
        api = HfApi(token=self.hf_token)
        api.create_repo(repo_id=self.hf_repo, repo_type="dataset", private=True, exist_ok=True)
        api.upload_file(path_or_fileobj=io.BytesIO(data), path_in_repo=path_in_repo,
                        repo_id=self.hf_repo, repo_type="dataset")
        return {
            "backend": "huggingface",
            "hf_repo": self.hf_repo,
            "path": path_in_repo,
            "url": f"https://huggingface.co/datasets/{self.hf_repo}/resolve/main/{path_in_repo}",
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "created_at": now_iso(),
        }

    def put(self, repo_path: str, data: Any, message: str, asset_prefix: str,
            force_backend: Optional[str] = None) -> Dict[str, Any]:
        """Store bytes at repo_path when small, else in Releases or Hugging Face. Returns the artifact entry."""
        if isinstance(data, str):
            data = data.encode("utf-8")
        backend = force_backend
        if backend is None:
            if len(data) <= self.small_limit:
                backend = "repo"
            elif self.hf_repo and self.hf_token:
                backend = "huggingface"
            else:
                backend = "release"
        if backend == "repo":
            found = self.gh.get_file(repo_path)
            self.gh.put_file(repo_path, data, message, sha=found["sha"] if found else None)
            return {"backend": "repo", "path": repo_path, "size": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(), "created_at": now_iso()}
        if backend == "huggingface":
            entry = self.upload_hf(repo_path, data)
            if entry is not None:
                return entry
        base = repo_path.replace("/", "-")
        asset_name = safe_name(asset_prefix + "--" + base[len(asset_prefix) + 1:] if base.startswith(asset_prefix + "-") else asset_prefix + "--" + repo_path.split("/")[-1])
        return self.upload_release(asset_name, data)

    def get(self, entry: Dict[str, Any]) -> bytes:
        backend = entry.get("backend", "repo")
        if backend == "repo":
            found = self.gh.get_file(entry["path"])
            if found is None:
                raise GitHubError(404, f"missing repo file {entry['path']}")
            return found["bytes"]
        if backend == "release":
            if entry.get("asset_id") is not None:
                return self.gh.download_release_asset(int(entry["asset_id"]))
            if entry.get("url"):
                resp = requests.get(entry["url"], headers={"Authorization": "Bearer " + self.gh.token}, timeout=600)
                if resp.status_code >= 400:
                    raise GitHubError(resp.status_code, "release asset download failed")
                return resp.content
            raise GitHubError(404, "release asset has no id or url")
        if backend == "huggingface":
            headers = {"Authorization": "Bearer " + self.hf_token} if self.hf_token else {}
            resp = requests.get(entry["url"], headers=headers, timeout=600)
            if resp.status_code >= 400:
                raise GitHubError(resp.status_code, "Hugging Face download failed")
            return resp.content
        raise GitHubError(400, f"unknown artifact backend {backend!r}")

    def list_release_artifacts(self) -> List[Dict[str, Any]]:
        entries: List[Dict[str, Any]] = []
        try:
            releases = self.gh.list_releases()
        except GitHubError:
            return entries
        for rel in releases:
            if rel.get("tag_name") != self.releases_tag:
                continue
            for asset in rel.get("assets", []):
                entries.append({
                    "backend": "release",
                    "release_tag": self.releases_tag,
                    "asset": asset.get("name"),
                    "asset_id": asset.get("id"),
                    "url": asset.get("browser_download_url"),
                    "size": asset.get("size"),
                    "created_at": asset.get("created_at"),
                })
        return entries
