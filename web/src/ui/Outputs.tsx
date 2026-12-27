import { useState } from "react";
import type { ArtifactEntry, JobView } from "../types";
import type { WorkspaceAdapter } from "../adapter";
import { downloadBlob, humanSize, shortId, timeAgo } from "../helpers";
import { Empty, ErrorNote } from "./common";

const BACKEND_LABEL: Record<string, string> = {
  repo: "In repo",
  release: "GitHub Release",
  huggingface: "Hugging Face",
};

export function Outputs({
  outputs,
  jobs,
  adapter,
  onRefresh,
}: {
  outputs: ArtifactEntry[];
  jobs: JobView[];
  adapter: WorkspaceAdapter;
  onRefresh: () => Promise<void>;
}) {
  const [error, setError] = useState("");
  const [busyKey, setBusyKey] = useState("");
  const [jobFilter, setJobFilter] = useState("all");

  const jobTitle = (id?: string) => {
    const job = jobs.find((j) => j.id === id);
    return job ? job.title || job.kind : "";
  };
  const jobIds = Array.from(new Set(outputs.map((o) => o.job_id || ""))).filter(Boolean);
  const shown = outputs.filter((o) => jobFilter === "all" || (o.job_id || "") === jobFilter);

  const download = async (entry: ArtifactEntry) => {
    setError("");
    const key = `${entry.backend}:${entry.path || entry.asset || entry.url || entry.name}`;
    setBusyKey(key);
    try {
      const blob = await adapter.download(entry);
      downloadBlob(blob, entry.name);
    } catch (err: any) {
      setError(err?.message || "Download failed.");
      if (entry.url) window.open(entry.url, "_blank", "noreferrer");
    } finally {
      setBusyKey("");
    }
  };

  return (
    <div className="stack">
      <div className="section-head">
        <div>
          <h2>Outputs</h2>
          <div className="muted small">
            Finished .mp4 files, model weights and logs from every worker. Big files are listed here too, with where they live.
          </div>
        </div>
        <button className="btn btn-small" onClick={() => onRefresh()}>
          Refresh
        </button>
      </div>

      <ErrorNote message={error} onClose={() => setError("")} />

      {jobIds.length > 0 && (
        <div className="row">
          <label className="muted small" htmlFor="jobfilter">
            Show
          </label>
          <select
            id="jobfilter"
            className="select"
            style={{ width: "auto", maxWidth: "100%" }}
            value={jobFilter}
            onChange={(e) => setJobFilter(e.target.value)}
          >
            <option value="all">All jobs ({outputs.length})</option>
            {jobIds.map((id) => (
              <option key={id} value={id}>
                {shortId(id)}
                {jobTitle(id) ? ` - ${jobTitle(id)}` : ""}
              </option>
            ))}
          </select>
        </div>
      )}

      {shown.length === 0 ? (
        <Empty>No outputs yet. Finished jobs add their files here automatically.</Empty>
      ) : (
        <div className="stack-xs">
          {shown.map((o, i) => {
            const base = `${o.backend}:${o.path || o.asset || o.url || o.name}`;
            const canLink = o.backend !== "repo" && !!o.url;
            return (
              <div key={`${base}:${i}`} className="file-row">
                <div className="file-main">
                  <div className="file-name">{o.name}</div>
                  <div className="muted small">
                    <span className="chip">{BACKEND_LABEL[o.backend] || o.backend}</span> {humanSize(o.size)}
                    {o.job_id ? ` - job ${shortId(o.job_id)}` : ""}
                    {o.created_at ? ` - ${timeAgo(o.created_at)}` : ""}
                  </div>
                  {o.note && <div className="muted small">{o.note}</div>}
                </div>
                <div className="file-side">
                  {canLink && (
                    <a className="btn btn-small" href={o.url} target="_blank" rel="noreferrer">
                      Open link
                    </a>
                  )}
                  <button className="btn btn-small btn-primary" disabled={busyKey === base} onClick={() => download(o)}>
                    {busyKey === base ? "Downloading..." : "Download"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <div className="aside">
        Outputs under 16 MB live in the repo at <code>outputs/&lt;job-id&gt;/</code>. Bigger ones are stored as GitHub Release
        assets (tag <code>artifacts</code>) or on Hugging Face when the worker has <code>HIVE_HF_REPO</code>. Nothing is hidden:
        this list shows the location for every file.
      </div>
    </div>
  );
}
