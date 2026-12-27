import { useState } from "react";
import type { Heartbeat, JobView } from "../types";
import type { WorkspaceAdapter } from "../adapter";
import { copyText, NOTEBOOK_COLAB, NOTEBOOK_KAGGLE, slug, timeAgo } from "../helpers";
import { Empty, ErrorNote, StatusBadge } from "./common";

export function Workers({
  accounts,
  jobs,
  adapter,
  onChanged,
}: {
  accounts: Heartbeat[];
  jobs: JobView[];
  adapter: WorkspaceAdapter;
  onChanged: () => Promise<void>;
}) {
  const readOnly = adapter.mode === "demo";
  const [provider, setProvider] = useState("colab");
  const [label, setLabel] = useState("");
  const [accId, setAccId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copiedId, setCopiedId] = useState("");

  const repoSlug = adapter.repoLabel.replace(" (demo)", "");

  const add = async () => {
    if (!label.trim() && !accId.trim()) {
      setError("Give the account a label (for example: Aya - Colab) or an account id.");
      return;
    }
    setError("");
    setBusy(true);
    try {
      const finalId = accId.trim() || `${provider}-${slug(label)}`;
      await adapter.addAccount(provider, label.trim() || finalId, finalId);
      setLabel("");
      setAccId("");
      await onChanged();
    } catch (err: any) {
      setError(err?.message || "Could not add the account.");
    } finally {
      setBusy(false);
    }
  };

  const copyId = async (id: string) => {
    if (await copyText(id)) {
      setCopiedId(id);
      setTimeout(() => setCopiedId(""), 1500);
    }
  };

  const jobTitle = (id?: string | null) => {
    if (!id) return "";
    const job = jobs.find((j) => j.id === id);
    return job ? job.title || job.kind : id;
  };

  return (
    <div className="stack">
      <div className="section-head">
        <div>
          <h2>Workers</h2>
          <div className="muted small">
            Every Colab and Kaggle account you connect adds its GPU hours to the pool. There is no limit on the number of
            accounts.
          </div>
        </div>
        <button className="btn btn-small" onClick={() => onChanged()}>
          Refresh
        </button>
      </div>

      <ErrorNote message={error} onClose={() => setError("")} />

      <div className="card stack">
        <h3>Accounts in the pool ({accounts.length})</h3>
        {accounts.length === 0 ? (
          <Empty>No accounts yet. Add your first one below.</Empty>
        ) : (
          <div className="stack-xs">
            {accounts.map((a) => (
              <div key={a.account} className="worker-card card" style={{ padding: 12 }}>
                <div className="worker-head">
                  <div className="worker-name">
                    <span>{a.label || a.account}</span>
                    <span className="chip">{a.provider === "kaggle" ? "Kaggle T4" : "Colab T4"}</span>
                    <StatusBadge status={a.status} />
                  </div>
                  <button className="link-btn" onClick={() => copyId(a.account)} title="Copy the account id for the notebook">
                    {copiedId === a.account ? "Copied " : ""}
                    {a.account}
                  </button>
                </div>
                {a.status === "busy" && a.job_id && (
                  <div className="job-progress">
                    <div className="bar">
                      <div
                        className="bar-fill"
                        style={{ width: `${Math.max(2, Math.min(100, Math.round((a.progress || 0) * 100)))}%` }}
                      />
                    </div>
                    <div className="muted small">
                      {Math.round((a.progress || 0) * 100)}%{a.stage ? ` - ${a.stage}` : ""} - {jobTitle(a.job_id)}
                    </div>
                  </div>
                )}
                {a.status === "idle" && <div className="muted small">Online and waiting for the next job in the queue.</div>}
                {a.status === "offline" && (
                  <div className="muted small">
                    Offline. Open the {a.provider === "kaggle" ? "Kaggle" : "Colab"} notebook in your signed-in session, set{" "}
                    <code>HIVE_ACCOUNT = "{a.account}"</code> and run all cells.
                  </div>
                )}
                <div className="muted small">
                  {a.gpu ? `${a.gpu} - ` : ""}
                  {a.updated_at ? `last heartbeat ${timeAgo(a.updated_at)}` : "no heartbeat yet"}
                  {a.created_at ? ` - added ${timeAgo(a.created_at)}` : ""}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="card stack">
        <h3>Add a worker for a new account</h3>
        <p className="muted small">
          Add one row for each Google or Kaggle account. Then run the notebook in that account's own signed-in browser
          session. The worker registers itself and starts sending heartbeats.
        </p>
        <div className="grid-2">
          <div className="field">
            <label htmlFor="prov">Where the account lives</label>
            <select id="prov" className="select" value={provider} onChange={(e) => setProvider(e.target.value)} disabled={readOnly}>
              <option value="colab">Google Colab (T4)</option>
              <option value="kaggle">Kaggle (T4 x2)</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="label">Label (who owns it)</label>
            <input id="label" className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Aya - Colab" disabled={readOnly} />
          </div>
          <div className="field connect-wide">
            <label htmlFor="accid">Account id (optional, used in the notebook as HIVE_ACCOUNT)</label>
            <input
              id="accid"
              className="input"
              value={accId}
              onChange={(e) => setAccId(e.target.value)}
              placeholder={label.trim() ? `${provider}-${slug(label)}` : "colab-aya"}
              autoCapitalize="none"
              spellCheck={false}
              disabled={readOnly}
            />
          </div>
        </div>
        <div className="row">
          <button className="btn btn-primary" disabled={readOnly || busy} onClick={add}>
            {busy ? "Adding..." : "Add account"}
          </button>
          {readOnly && <span className="muted small">Read-only in demo mode. Connect your workspace to add accounts.</span>}
        </div>
      </div>

      <div className="grid-2">
        <div className="card stack">
          <h3>Start a Colab worker</h3>
          <ol className="steps">
            <li>
              Open the notebook in Colab (use a copy per Google account):{" "}
              <a href={NOTEBOOK_COLAB} target="_blank" rel="noreferrer">
                Open Colab worker notebook
              </a>
            </li>
            <li>Runtime = Change runtime type = T4 GPU.</li>
            <li>Add the secret <code>HIVE_REPO_TOKEN</code> (key icon in the left sidebar): your fine-grained GitHub token.</li>
            <li>
              In the config cell set <code>HIVE_REPO = "{repoSlug}"</code> and <code>HIVE_ACCOUNT = "colab-..."</code>.
            </li>
            <li>Runtime = Run all. Keep the tab open. The worker claims the next job from the queue.</li>
          </ol>
          <div className="aside">
            Colab can end a session at any time. The worker saves a checkpoint and pushes it every few minutes and when the
            Colab disconnect warning fires, so the next account continues where it stopped.
          </div>
        </div>

        <div className="card stack">
          <h3>Start a Kaggle worker</h3>
          <ol className="steps">
            <li>
              Open the notebook on Kaggle:{" "}
              <a href={NOTEBOOK_KAGGLE} target="_blank" rel="noreferrer">
                Open Kaggle worker notebook
              </a>
            </li>
            <li>Settings = Accelerator: GPU T4 x2, Internet: on.</li>
            <li>Add-ons = Secrets = add <code>HIVE_REPO_TOKEN</code> with your fine-grained GitHub token.</li>
            <li>
              Set <code>HIVE_REPO = "{repoSlug}"</code> and <code>HIVE_ACCOUNT = "kaggle-..."</code> in the config
              cell.
            </li>
            <li>Run all. Kaggle sessions have a time budget; the worker stops cleanly and requeues the job before it ends.</li>
          </ol>
          <div className="aside">
            Use a separate account id per Kaggle or Colab account, for example <code>colab-aya</code> and{" "}
            <code>kaggle-mira</code>. Never paste a Google or Kaggle password anywhere: the worker runs inside your own
            signed-in session and only needs the GitHub token.
          </div>
        </div>
      </div>

      <div className="warn">
        <strong>Terms of service:</strong> free Colab and Kaggle tiers are meant for interactive use by one person. Pooling
        many accounts to get around free-tier limits or run a steady workload can get those accounts limited or banned.
        HiveGPU shows this warning on purpose and does not steal, scrape or store Google or Kaggle credentials.
      </div>
    </div>
  );
}
