import asyncio
import inspect
import json

import pytest
from fake_github import FakeGitHub
from hivegpu import mcp_server
from hivegpu.mcp_server import (
    McpConfigError,
    fetch_output,
    job_status,
    list_job_kinds,
    list_skills,
    pool_status,
    submit_job,
    upload_file,
    wait_for_job,
    workspace_from_env,
)
from hivegpu.workspace import Workspace


@pytest.fixture
def ws():
    return Workspace(FakeGitHub())


def test_workspace_from_env(monkeypatch):
    built = workspace_from_env({"HIVE_REPO": "team/workspace", "HIVE_REPO_TOKEN": "tok"})
    assert built.gh.owner == "team" and built.gh.repo == "workspace"
    with pytest.raises(McpConfigError):
        workspace_from_env({"HIVE_REPO_TOKEN": "tok"})
    with pytest.raises(McpConfigError):
        workspace_from_env({"HIVE_REPO": "team/workspace"})


def test_pool_status_lists_accounts_idle_busy_offline(ws):
    ws.register_account("colab-1", "colab", "Amina Colab")
    ws.heartbeat("colab-1", "colab", "idle", gpu="Tesla T4")
    ws.enqueue("video_render", {"prompt": "One. Two."}, title="clip", job_id="job-run")
    ws.claim("kaggle-1")
    ws.heartbeat("kaggle-1", "kaggle", "busy", job_id="job-run", progress=40, stage="scene 2", gpu="T4 x2")
    ws.enqueue("codegen", {"prompt": "hi"}, title="later", job_id="job-wait")
    ws.put("state/heartbeats/colab-old.json", json.dumps({
        "account": "colab-old", "provider": "colab", "status": "idle", "updated_at": "2020-01-01T00:00:00Z",
    }), "stale heartbeat")

    status = pool_status(ws)
    assert status["workspace"] == "team/workspace"
    accounts = {a["account"]: a for a in status["accounts"]}
    assert accounts["colab-1"]["status"] == "idle"
    assert accounts["colab-1"]["gpu"] == "Tesla T4"
    assert accounts["kaggle-1"]["status"] == "busy"
    assert accounts["kaggle-1"]["job_id"] == "job-run"
    assert accounts["colab-old"]["status"] == "offline"
    assert status["online"] == 2 and status["idle"] == 1 and status["busy"] == 1
    assert status["queue"] == {"pending": 1, "running": 1, "done": 0, "failed": 0}
    assert [j["job_id"] for j in status["pending_jobs"]] == ["job-wait"]
    assert status["running_jobs"][0]["account"] == "kaggle-1"


def test_list_job_kinds_exposes_input_fields():
    result = list_job_kinds()
    kinds = {k["name"]: k for k in result["kinds"]}
    assert {"inference", "codegen", "video_render", "render_fix"} <= set(kinds)
    video = kinds["video_render"]
    props = video["input_schema"]["properties"]
    assert "prompt" in props and "skill" in props and "duration_seconds" in props
    assert video["needs_gpu"] is True and kinds["codegen"]["needs_gpu"] is False
    assert props["prompt_from_parent"]["type"] == "boolean"
    inference_props = kinds["inference"]["input_schema"]["properties"]
    assert inference_props["duration_minutes"]["type"] == "integer"
    assert inference_props["tunnel"]["type"] == "boolean"


def test_submit_job_merges_prompt_skill_and_chain(ws):
    result = submit_job(ws, "codegen", prompt="Write five story lines.", title="Story",
                        on_success=[{"kind": "video_render",
                                     "params": {"skill": "roblox_story_video", "prompt_from_parent": True}}])
    assert result["state"] == "pending" and result["queue_path"].startswith("queue/pending/")
    job = ws.get_job_record(result["job_id"])
    assert job["params"]["prompt"] == "Write five story lines."
    assert job["on_success"][0]["kind"] == "video_render"
    assert job["title"] == "Story"

    rendered = submit_job(ws, "video_render", prompt="One. Two.", skill="story_cards")
    rjob = ws.get_job_record(rendered["job_id"])
    assert rjob["params"] == {"prompt": "One. Two.", "skill": "story_cards"}

    with pytest.raises(ValueError):
        submit_job(ws, "no_such_kind", prompt="x")
    with pytest.raises(ValueError):
        submit_job(ws, "video_render", params=["not", "a", "dict"])
    with pytest.raises(ValueError):
        submit_job(ws, "video_render", prompt="x", on_failure=[{"kind": "nope"}])


def test_job_status_reports_progress_log_checkpoint_and_outputs(ws):
    ws.enqueue("video_render", {"prompt": "x"}, title="clip", job_id="job-s")
    claimed = ws.claim("colab-1")
    ws.save_status("job-s", {"job_id": "job-s", "kind": "video_render", "title": "clip",
                             "account": "colab-1", "state": "running", "progress": 55.0,
                             "stage": "scene 2", "updated_at": "2026-01-01T00:00:00Z"})
    ws.append_log("job-s", "line one\nline two\n")
    ws.save_checkpoint("job-s", {"scenes_done": 2, "updated_at": "2026-01-01T00:00:00Z"})
    ws.save_output("job-s", "clip.mp4", b"video-bytes")
    ws.complete_job(claimed, {"result_text": "Rendered clip.mp4"})

    status = job_status(ws, "job-s")
    assert status["state"] == "done" and status["progress"] == 100
    assert status["account"] == "colab-1"
    assert status["result_text"] == "Rendered clip.mp4"
    assert "line two" in status["log_tail"]
    assert status["checkpoint"] == {"saved": True, "updated_at": "2026-01-01T00:00:00Z", "keys": ["scenes_done"]}
    assert status["outputs"][0]["name"] == "clip.mp4" and status["outputs"][0]["backend"] == "repo"
    assert "contents/outputs/job-s/clip.mp4" in status["outputs"][0]["url"]

    with pytest.raises(ValueError):
        job_status(ws, "job-missing")


def test_wait_for_job_returns_done_result_and_times_out_when_pending(ws):
    ws.enqueue("video_render", {"prompt": "x"}, title="clip", job_id="job-done")
    claimed = ws.claim("colab-1")
    ws.complete_job(claimed, {"result_text": "Rendered clip.mp4"})
    done = wait_for_job(ws, "job-done", timeout_seconds=0)
    assert done["state"] == "done" and done["timed_out"] is False
    assert done["result_text"] == "Rendered clip.mp4"

    ws.enqueue("codegen", {"prompt": "hi"}, title="waiting", job_id="job-pending")
    seen = []
    pending = wait_for_job(ws, "job-pending", timeout_seconds=0, on_update=seen.append)
    assert pending["state"] == "pending" and pending["timed_out"] is True
    assert seen and seen[0]["job_id"] == "job-pending"


def test_fetch_output_lists_links_and_saves_files(ws, tmp_path):
    ws.artifacts.small_limit = 10
    ws.save_output("job-big", "video.mp4", b"x" * 64)
    ws.save_output("job-big", "note.txt", b"hi")

    listing = fetch_output(ws, "job-big")
    outputs = {o["name"]: o for o in listing["outputs"]}
    assert outputs["video.mp4"]["backend"] == "release"
    assert outputs["video.mp4"]["url"].startswith("https://example.test/")
    assert outputs["note.txt"]["backend"] == "repo"
    assert outputs["note.txt"]["repo_path"] == "outputs/job-big/note.txt"
    assert "--job job-big --name video.mp4" in outputs["video.mp4"]["cli_download"]

    only = fetch_output(ws, "job-big", name="note.txt")
    assert [o["name"] for o in only["outputs"]] == ["note.txt"]

    saved = fetch_output(ws, "job-big", name="video.mp4", save_to=str(tmp_path / "out"))
    assert saved["saved"][0]["bytes"] == 64
    assert (tmp_path / "out" / "video.mp4").read_bytes() == b"x" * 64

    assert fetch_output(ws, "job-none")["outputs"] == []
    with pytest.raises(ValueError):
        fetch_output(ws, "job-big", name="missing.mp4")


def test_upload_file_and_list_skills(ws, tmp_path):
    small = upload_file(ws, "brief.md", content="# Brief")
    assert small["backend"] == "repo" and small["path"] == "files/brief.md"
    assert ws.download_file("brief.md") == b"# Brief"

    local = tmp_path / "clip.txt"
    local.write_bytes(b"from disk")
    from_disk = upload_file(ws, "clip.txt", path=str(local))
    assert from_disk["backend"] == "repo" and ws.download_file("clip.txt") == b"from disk"

    skill = upload_file(ws, "SKILL.md", skill="my_skill",
                        content="---\nname: my_skill\ndescription: Does things\n---\n\nBody\n")
    assert skill["path"] == "skills/my_skill/SKILL.md" and skill["backend"] == "repo"
    skills = {s["name"]: s for s in list_skills(ws)["skills"]}
    assert skills["my_skill"]["description"] == "Does things"
    assert "SKILL.md" in skills["my_skill"]["files"]

    with pytest.raises(ValueError):
        upload_file(ws, "empty.md")
    with pytest.raises(ValueError):
        upload_file(ws, "missing.md", path=str(tmp_path / "missing.md"))

    ws.artifacts.small_limit = 10
    big = upload_file(ws, "big.md", content="x" * 100)
    assert big["backend"] == "release" and "big.md" in [f["name"] for f in ws.list_files()]
    with pytest.raises(ValueError):
        upload_file(ws, "SKILL.md", skill="too_big", content="x" * 100)


def test_server_registers_all_tools(ws):
    pytest.importorskip("mcp")
    server = mcp_server.build_server(ws)
    tools = server.list_tools()
    if inspect.isawaitable(tools):
        tools = asyncio.run(tools)
    names = {t.name for t in tools}
    assert names == {"pool_status", "list_job_kinds", "submit_job", "job_status", "wait_for_job",
                     "fetch_output", "upload_file", "list_skills"}
