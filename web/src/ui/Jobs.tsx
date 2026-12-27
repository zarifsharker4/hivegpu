import { useState } from "react";
import type { JobView, SkillInfo } from "../types";
import type { WorkspaceAdapter } from "../adapter";
import { Empty, ErrorNote } from "./common";
import { JobForm } from "./JobForm";
import { JobCard } from "./JobCard";

export function Jobs({
  jobs,
  skills,
  adapter,
  onRefresh,
  onJobsChanged,
}: {
  jobs: JobView[];
  skills: SkillInfo[];
  adapter: WorkspaceAdapter;
  onRefresh: () => Promise<void>;
  onJobsChanged: () => Promise<void>;
}) {
  const [error, setError] = useState("");

  const rerun = async (job: JobView) => {
    setError("");
    try {
      await adapter.rerun(job);
      await onJobsChanged();
    } catch (err: any) {
      setError(err?.message || "Could not re-run the job.");
    }
  };

  return (
    <div className="stack">
      <div className="section-head">
        <h2>Create a job</h2>
        <button className="btn btn-small" onClick={() => onRefresh()}>
          Refresh
        </button>
      </div>
      <JobForm adapter={adapter} skills={skills} onCreated={onJobsChanged} />
      <ErrorNote message={error} onClose={() => setError("")} />
      <div className="section-head">
        <h2>Jobs</h2>
        <span className="muted small">{jobs.length} shown</span>
      </div>
      {jobs.length === 0 ? (
        <Empty>No jobs yet. Create the first one above.</Empty>
      ) : (
        <div className="stack-xs">
          {jobs.map((j) => (
            <JobCard key={j.id} job={j} adapter={adapter} onRerun={rerun} />
          ))}
        </div>
      )}
    </div>
  );
}
