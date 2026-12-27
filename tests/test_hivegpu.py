import hashlib
import json

import pytest

from hivegpu.github import GitHubError
from hivegpu.jobs import register_job
from hivegpu.session import SessionGuard
from hivegpu.worker import Worker
from hivegpu.workspace import Workspace, parse_front_matter, slug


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


@pytest.fixture
def ws():
    return Workspace(FakeGitHub())


def test_queue_claim_and_complete(ws):
    ws.enqueue("codegen", {"prompt": "hi"}, title="first", job_id="job-a")
    ws.enqueue("video_render", {"prompt": "second"}, title="second", job_id="job-b")
    assert [j["id"] for j in ws.list_pending()] == ["job-a", "job-b"]

    first = ws.claim("colab-1")
    assert first["id"] == "job-a" and first["claim"]["account"] == "colab-1"
    assert len(ws.list_pending()) == 1 and len(ws.list_running()) == 1
    second = ws.claim("colab-2")
    assert second["id"] == "job-b"
    assert ws.claim("colab-3") is None

    done = ws.complete_job(first, {"result_text": "ok"})
    assert done["state"] == "done"
    assert len(ws.list_running()) == 1 and len(ws.list_done()) == 1
    assert ws.get_status("job-a")["state"] == "done"


def test_chain_enqueues_children_with_substitution(ws):
    job = ws.enqueue(
        "codegen", {"prompt": "x"}, title="story", job_id="job-parent",
        on_success=[{"kind": "video_render", "title": "render {{job_id}}",
                     "params": {"prompt": "{{result_text}}", "skill": "story_cards"},
                     "on_failure": [{"kind": "render_fix", "params": {"problem": "auto"}}]}],
    )
    done = ws.complete_job(job, {"result_text": "Line one. Line two."})
    children = ws.enqueue_children(done, "on_success", done["result"])
    assert len(children) == 1
    child = children[0]
    assert child["kind"] == "video_render"
    assert child["parent"] == "job-parent"
    assert child["title"] == "render job-parent"
    assert child["params"]["prompt"] == "Line one. Line two."
    assert child["on_failure"][0]["kind"] == "render_fix"

    failed = ws.fail_job(child, "boom")
    recovery = ws.enqueue_children(failed, "on_failure", {"error": "boom"})
    assert recovery[0]["params"]["failed_job"] == child["id"]


def test_context_files_and_big_file_links(ws):
    ws.artifacts.small_limit = 10
    small = ws.upload_file("brief.md", b"# Brief\n")
    assert small["backend"] == "repo"
    assert ws.download_file("brief.md") == b"# Brief\n"
    big = ws.upload_file("clip.mp4", b"x" * 100)
    assert big["backend"] == "release"
    assert ws.download_file("clip.mp4") == b"x" * 100
    names = [f["name"] for f in ws.list_files()]
    assert "brief.md" in names and "clip.mp4" in names
    ws.delete_file("clip.mp4")
    assert "clip.mp4" not in [f["name"] for f in ws.list_files()]


def test_skills_listing_and_get(ws):
    ws.gh.put_file("skills/demo/SKILL.md", "---\nname: demo\ndescription: Demo skill\nfps: 12\n"
                   "palette: [\"#000000\", \"#ffffff\"]\n---\n\nBody text.\n", "add skill")
    ws.gh.put_file("skills/demo/extra.py", "print('hi')\n", "add extra")
    skills = ws.list_skills()
    assert skills[0]["name"] == "demo" and skills[0]["description"] == "Demo skill"
    assert skills[0]["meta"]["fps"] == 12 and skills[0]["meta"]["palette"] == ["#000000", "#ffffff"]
    skill = ws.get_skill("demo")
    assert set(skill["files"]) == {"SKILL.md", "extra.py"}


def test_big_output_goes_to_release_and_is_listed(ws):
    ws.artifacts.small_limit = 10
    entry = ws.save_output("job-big", "video.mp4", b"y" * 64)
    assert entry["backend"] == "release"
    manifest = ws.load_manifest("job-big")
    assert manifest["artifacts"][0]["asset"] == "outputs--job-big--video.mp4"
    assert ws.artifacts.get(entry) == b"y" * 64
    listed = ws.list_outputs()
    assert any(a["name"] == "video.mp4" and a["backend"] == "release" for a in listed)


@register_job("test_chunks", description="test job", needs_gpu=False)
def run_test_chunks(ctx):
    steps = int(ctx.params.get("steps", 5))
    cp = ctx.load_checkpoint().get("test", {"done": []})
    for i in range(steps):
        if i in cp["done"]:
            continue
        ctx.check_stop()
        cp["done"].append(i)
        ctx.checkpoint({"test": cp})
        if ctx.params.get("warn_after") and len(cp["done"]) >= int(ctx.params["warn_after"]):
            ctx.guard.trigger_warning("test warning")
    ctx.save_output("result.txt", ",".join(str(i) for i in cp["done"]).encode())
    return {"result_text": "steps=%d" % len(cp["done"])}


def test_worker_checkpoints_and_another_account_resumes(tmp_path):
    ws1 = Workspace(FakeGitHub())
    ws1.enqueue("test_chunks", {"steps": 5, "warn_after": 2}, title="chunked", job_id="job-chunk",
                on_success=[{"kind": "test_chunks", "title": "follow up", "params": {"steps": 1}}])
    claimed = ws1.claim("colab-1")
    assert claimed["id"] == "job-chunk"
    worker1 = Worker(ws1.gh, account="colab-1", provider="local", once=True,
                     work_root=str(tmp_path / "w1"), workspace=ws1, flush_interval=5)
    worker1.guard = SessionGuard("local", max_minutes=0)
    worker1.run_job(claimed)
    assert [j["id"] for j in ws1.list_pending()] == ["job-chunk"]
    assert ws1.list_running() == []
    assert ws1.load_checkpoint("job-chunk")["test"]["done"] == [0, 1]
    assert ws1.list_done() == []

    ws2 = Workspace(ws1.gh)
    claimed2 = ws2.claim("kaggle-1")
    assert claimed2["id"] == "job-chunk"
    worker2 = Worker(ws2.gh, account="kaggle-1", provider="local", once=True,
                     work_root=str(tmp_path / "w2"), workspace=ws2, flush_interval=5)
    worker2.run_job(claimed2)
    done = ws2.list_done()
    assert len(done) == 1 and done[0]["result"]["result_text"] == "steps=5"
    assert ws2.load_manifest("job-chunk")["artifacts"][0]["name"] == "result.txt"
    assert [j["kind"] for j in ws2.list_pending()] == ["test_chunks"]


def test_front_matter_and_slug():
    meta, body = parse_front_matter('---\nname: demo\nfps: 24\ntunnel: true\npalette: ["#000", "#fff"]\n---\n\nHello\n')
    assert meta == {"name": "demo", "fps": 24, "tunnel": True, "palette": ["#000", "#fff"]}
    assert body.strip() == "Hello"
    assert slug("Colab 1 / Amina's") == "Colab-1-Amina-s"


def test_video_plan_splits_prompt_into_scenes():
    from hivegpu.jobs.video_render import build_plan

    skill = {"name": "story_cards",
             "meta": {"fps": 24, "width": 640, "height": 360, "per_scene_seconds": 2, "max_scenes": 3}}
    plan = build_plan("One. Two. Three. Four. Five. Six.", skill, {"title": "Demo"})
    assert len(plan["scenes"]) == 3
    assert plan["duration"] == 6.0
    assert plan["title"] == "Demo"
    plan2 = build_plan("A. B.", skill, {"duration_seconds": 10})
    assert len(plan2["scenes"]) == 2 and plan2["scenes"][0]["seconds"] == 5.0


def test_session_guard_warning_and_budget():
    guard = SessionGuard("local", max_minutes=1, margin_minutes=0.5)
    assert not guard.should_stop()
    guard.trigger_warning("Colab warning")
    assert guard.should_stop() and "warning" in guard.reason()
    guard2 = SessionGuard("local", max_minutes=0)
    assert guard2.time_left() is None and not guard2.should_stop()
