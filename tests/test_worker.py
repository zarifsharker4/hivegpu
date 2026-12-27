from fake_github import FakeGitHub
from hivegpu.jobs import register_job
from hivegpu.session import SessionGuard
from hivegpu.worker import Worker
from hivegpu.workspace import Workspace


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
        warn_after = ctx.params.get("warn_after")
        if warn_after and len(cp["done"]) == int(warn_after) and not cp.get("warned"):
            cp["warned"] = True
            ctx.checkpoint({"test": cp})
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
