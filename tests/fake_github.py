import hashlib
import json

from hivegpu.github import GitHubError


class FakeGitHub:
    owner = "team"
    repo = "workspace"

    def __init__(self):
        self.files = {}
        self.releases = []
        self.assets = {}
        self._next_id = 1

    def _sha(self, data: bytes) -> str:
        return hashlib.sha1(data).hexdigest()

    def get_file(self, path):
        if path not in self.files:
            return None
        data = self.files[path]
        return {"bytes": data, "sha": self._sha(data), "size": len(data)}

    def get_text(self, path, default=None):
        found = self.get_file(path)
        return default if found is None else found["bytes"].decode("utf-8")

    def get_json(self, path, default=None):
        text = self.get_text(path)
        return default if not text or not text.strip() else json.loads(text)

    def put_file(self, path, content, message, sha=None):
        if isinstance(content, str):
            content = content.encode("utf-8")
        if path in self.files:
            if sha is None:
                raise GitHubError(422, '"sha" wasn\'t supplied.')
            if sha != self._sha(self.files[path]):
                raise GitHubError(409, "sha mismatch")
        self.files[path] = content
        return {"content": {"sha": self._sha(content)}}

    def create_file(self, path, content, message):
        if path in self.files:
            return False
        self.put_file(path, content, message)
        return True

    def update_json(self, path, updater, message, retries=4):
        for _ in range(retries):
            found = self.get_file(path)
            current = json.loads(found["bytes"].decode("utf-8")) if found and found["bytes"].strip() else None
            new = updater(current)
            if new is None:
                return current
            try:
                self.put_file(path, json.dumps(new, indent=2) + "\n", message, sha=found["sha"] if found else None)
                return new
            except GitHubError as exc:
                if exc.status in (409, 422):
                    continue
                raise
        raise GitHubError(409, "retries exhausted")

    def delete_file(self, path, message, sha=None):
        if path not in self.files:
            return False
        del self.files[path]
        return True

    def list_dir(self, path=""):
        path = path.strip("/")
        out = {}
        prefix = path + "/" if path else ""
        for full, data in self.files.items():
            if not full.startswith(prefix):
                continue
            rest = full[len(prefix):]
            if not rest:
                continue
            if "/" in rest:
                name = rest.split("/")[0]
                out.setdefault(name, {"name": name, "path": prefix + name, "type": "dir", "sha": "", "size": 0})
            else:
                out[rest] = {"name": rest, "path": full, "type": "file", "sha": self._sha(data), "size": len(data)}
        return sorted(out.values(), key=lambda item: item["name"])

    def ensure_release(self, tag, name=None, body=""):
        for rel in self.releases:
            if rel["tag_name"] == tag:
                return rel
        rel = {"id": len(self.releases) + 1, "tag_name": tag, "name": name or tag, "assets": []}
        self.releases.append(rel)
        return rel

    def upload_release_asset(self, release_id, filename, data, content_type="application/octet-stream"):
        rel = next(r for r in self.releases if r["id"] == release_id)
        asset = {"id": self._next_id, "name": filename, "size": len(data),
                 "browser_download_url": f"https://example.test/{filename}"}
        self._next_id += 1
        self.assets[asset["id"]] = data
        rel["assets"] = [a for a in rel["assets"] if a["name"] != filename] + [asset]
        return asset

    def download_release_asset(self, asset_id):
        return self.assets[asset_id]

    def list_releases(self):
        return self.releases
