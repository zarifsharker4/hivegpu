import { useState } from "react";
import type { JobView } from "../types";
import type { WorkspaceAdapter } from "../adapter";
import { copyText, shortId, timeAgo } from "../helpers";

const KIND_LABEL: Record<string, string> = {
  inference: "Host model",
  codegen: "Codegen",
  video_render: "Render video",
  render_fix: "Fix + re-render",
};

const STATUS_LABEL: Record<string, string> = {
  pending: "Queued",
  running: "Running",
  done: "Done",
  failed: "Failed",
};

export function JobCard({
  job,
  adapter,
  onRerun,
}: {
  job: JobView;
  adapter: WorkspaceAdapter;
  onRerun: (job: JobView) => void;
}) {
  const [log, setLog] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [loadingLog, setLoadingLog] = useState(false);
  const [copied, setCopied] = useState(false);

  const toggleLog = async () => {
    if (open) {
      setOpen(false);
      return;
    }
    setOpen(true);
    setLoadingLog(true);
    try {
      setLog(await adapter.getLog(job.id));
    } catch (err: any) {
      setLog("Could not load the log: " + (err?.message || "unknown error"));
    } finally {
      setLoadingLog(false);
    }
  };

  const copyId = async () => {
    if (await copyText(job.id)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }
  };

  const pct = Math.max(2, Math.min(100, Math.round(job.progress * 100)));
  const next = job.on_success || [];

  return (
    <div className={`card job-card job-${job.status}`}>
      <div className="job-top">
        <div className="job-title-row">
          <span className="chip">{KIND_LABEL[job.kind] || job.kind}</span>
          <span className={`badge badge-${job.status}`}>{STATUS_LABEL[job.status] || job.status}</span>
        </div>
        <div className="job-title">{job.title || job.kind}</div>
        <div className="job-meta muted small">
          <button className="link-btn" onClick={copyId} title="Copy the job id">
            {copied ? "Copied " : ""}
            {shortId(job.id)}
          </button>
          <span>created {timeAgo(job.created_at)}</span>
          {job.account && (
            <span>
              on <strong>{job.account}</strong>
            </span>
          )}
        </div>
      </div>

      {job.status === "running" && (
        <div className="job-progress">
          <div className="bar">
            <div className="bar-fill" style={{ width: `${pct}%` }} />
          </div>
          <div className="muted small">
            {pct}%{job.stage ? ` - ${job.stage}` : ""}
          </div>
        </div>
      )}
      {job.status === "pending" && (
        <div className="muted small">Waiting for a free account. The next idle worker in the pool claims it.</div>
      )}
      {job.error && <div className="job-error small">{job.error}</div>}

      {job.params && Object.keys(job.params).length > 0 && (
        <details className="job-params">
          <summary className="muted small">Params</summary>
          <pre>{JSON.stringify(job.params, null, 2)}</pre>
        </details>
      )}

      {next.length > 0 && (
        <div className="muted small">
          Next when it succeeds: {next.map((t) => KIND_LABEL[t.kind] || t.kind).join(", ")}
        </div>
      )}

      <div className="job-actions">
        <button className="btn btn-small" onClick={toggleLog}>
          {open ? "Hide log" : "Show log"}
        </button>
        {job.status !== "running" && job.status !== "pending" && (
          <button className="btn btn-small" onClick={() => onRerun(job)}>
            Run again
          </button>
        )}
      </div>

      {open && <pre className="log">{loadingLog ? "Loading log..." : log && log.trim() ? log : "No log lines yet."}</pre>}
    </div>
  );
}
