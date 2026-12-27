import pytest
from fake_github import FakeGitHub
from hivegpu.session import SessionGuard
from hivegpu.workspace import Workspace, parse_front_matter, slug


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
    ws.gh.put_file("skills/demo/SKILL.md", '---\nname: demo\ndescription: Demo skill\nfps: 12\n'
                   'palette: ["#000000", "#ffffff"]\n---\n\nBody text.\n', "add skill")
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
