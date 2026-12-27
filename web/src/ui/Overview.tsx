import type { ArtifactEntry, Heartbeat, JobView } from "../types";
import { timeAgo } from "../helpers";
import { Empty, StatusBadge } from "./common";

function jobTitle(job: JobView): string {
  return job.title || job.kind;
}

export function Overview({
  accounts,
  jobs,
  outputs,
  loading,
  lastSync,
  onRefresh,
  onGoJobs,
  onGoWorkers,
}: {
  accounts: Heartbeat[];
  jobs: JobView[];
  outputs: ArtifactEntry[];
  loading: boolean;
  lastSync: number;
  onRefresh: () => void | Promise<void>;
  onGoJobs: () => void;
  onGoWorkers: () => void;
}) {
  const online = accounts.filter((a) => a.status === "busy" || a.status === "idle" || a.status === "online").length;
  const running = jobs.filter((j) => j.status === "running");
  const pending = jobs.filter((j) => j.status === "pending");
  const done = jobs.filter((j) => j.status === "done");
  const failed = jobs.filter((j) => j.status === "failed");

  return (
    <div className="stack">
      <div className="stats">
        <div className="stat">
          <div className="stat-value">
            {online}/{accounts.length}
          </div>
          <div className="stat-label">Accounts online</div>
        </div>
        <div className="stat">
          <div className="stat-value">{running.length}</div>
          <div className="stat-label">Running now</div>
        </div>
        <div className="stat">
          <div className="stat-value">{pending.length}</div>
          <div className="stat-label">Queued jobs</div>
        </div>
        <div className="stat">
          <div className="stat-value">{outputs.length}</div>
          <div className="stat-label">Files ready to download</div>
        </div>
      </div>

      {accounts.length === 0 && !loading && (
        <div className="card">
          <h2>No accounts connected yet</h2>
          <p className="muted" style={{ marginTop: 6 }}>
            HiveGPU pools free Google Colab T4 and Kaggle T4 accounts from your team. Each account runs a small worker
            notebook in its own signed-in session. A worker claims the next job from the queue in this repo.
          </p>
          <ol className="steps" style={{ marginTop: 10 }}>
            <li>Open the <strong>Workers</strong> tab and add your first account (Colab or Kaggle).</li>
            <li>Open the notebook link shown there in your signed-in Colab or Kaggle session.</li>
            <li>Paste the repo token into the notebook secret <code>HIVE_REPO_TOKEN</code> and run all cells.</li>
            <li>Come back here and create a job in <strong>Jobs</strong>.</li>
          </ol>
          <div className="row" style={{ marginTop: 12 }}>
            <button className="btn btn-primary" onClick={onGoWorkers}>
              Add your first account
            </button>
            <button className="btn" onClick={onGoJobs}>
              Create a job
            </button>
          </div>
        </div>
      )}

      <div className="grid-2">
        <div className="card">
          <div className="spread" style={{ marginBottom: 10 }}>
            <h2>Running now</h2>
            <span className="muted small">
              <span className="poll-dot" />
              live{lastSync ? ` - updated ${timeAgo(new Date(lastSync).toISOString())}` : ""}
            </span>
          </div>
          {loading ? (
            <Empty>Loading the workspace...</Empty>
          ) : running.length === 0 && pending.length === 0 ? (
            <Empty>No jobs running or queued. Create one in the Jobs tab.</Empty>
          ) : (
            <div className="stack-xs">
              {[...running, ...pending].map((j) => (
                <div key={j.id} className="job-card card" style={{ padding: 12 }}>
                  <div className="job-title-row">
                    <span className={`badge badge-${j.status}`}>{j.status === "running" ? "Running" : "Queued"}</span>
                    <span className="job-title">{jobTitle(j)}</span>
                  </div>
                  {j.status === "running" ? (
                    <div className="job-progress">
                      <div className="bar">
                        <div
                          className="bar-fill"
                          style={{ width: `${Math.max(2, Math.min(100, Math.round(j.progress * 100)))}%` }}
                        />
                      </div>
                      <div className="muted small">
                        {Math.round(j.progress * 100)}%{j.stage ? ` - ${j.stage}` : ""}
                        {j.account ? ` - on ${j.account}` : ""}
                      </div>
                    </div>
                  ) : (
                    <div className="muted small">Waiting for a free account. The next idle worker claims it.</div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="card">
          <div className="spread" style={{ marginBottom: 10 }}>
            <h2>Accounts in the pool</h2>
            <button className="btn btn-small" onClick={onRefresh}>
              Refresh
            </button>
          </div>
          {accounts.length === 0 ? (
            <Empty>No accounts yet. Open Workers to add one.</Empty>
          ) : (
            <div className="stack-xs">
              {accounts.map((a) => (
                <div key={a.account} className="spread">
                  <div style={{ minWidth: 0 }}>
                    <div className="worker-name">
                      <span>{a.label || a.account}</span>
                      <StatusBadge status={a.status} />
                    </div>
                    <div className="muted small">
                      {a.provider === "kaggle" ? "Kaggle" : "Colab"}
                      {a.gpu ? ` - ${a.gpu}` : ""}
                      {a.updated_at ? ` - seen ${timeAgo(a.updated_at)}` : ""}
                    </div>
                  </div>
                  <span className="muted small">{a.job_id ? `runs ${a.job_id.slice(0, 12)}...` : ""}</span>
                </div>
              ))}
            </div>
          )}
          <div className="row" style={{ marginTop: 12 }}>
            <button className="btn btn-small" onClick={onGoWorkers}>
              Manage workers
            </button>
            <button className="btn btn-small" onClick={onGoJobs}>
              All jobs
            </button>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="spread">
          <div>
            <h2>Pool summary</h2>
            <div className="muted small" style={{ marginTop: 4 }}>
              {done.length} done - {running.length} running - {pending.length} queued - {failed.length} failed (recent)
            </div>
          </div>
          <span className="muted small">One job per account. Idle workers pick up the next queued job.</span>
        </div>
      </div>

      <div className="warn">
        <strong>Reminder:</strong> Colab and Kaggle do not expose the exact remaining session time. HiveGPU is safe because
        workers checkpoint and push every few minutes, not because it can see the clock. Pooling free accounts to get
        around free-tier limits can break their terms of service. Connect only accounts you own.
      </div>
    </div>
  );
}
