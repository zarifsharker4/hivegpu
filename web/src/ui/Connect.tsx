import { useState, type FormEvent } from "react";
import type { Conn } from "../types";
import { GitHubWorkspace } from "../workspaceFiles";
import { PUBLIC_REPO } from "../helpers";

export function Connect({
  initial,
  onConnect,
  onCancel,
  canCancel,
}: {
  initial: Conn | null;
  onConnect: (conn: Conn) => void;
  onCancel: () => void;
  canCancel: boolean;
}) {
  const [owner, setOwner] = useState(initial?.owner || "zarifsharker4");
  const [repo, setRepo] = useState(initial?.repo || "hivegpu-workspace");
  const [token, setToken] = useState(initial?.token || "");
  const [hfToken, setHfToken] = useState(initial?.hfToken || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    const o = owner.trim();
    const r = repo.trim();
    const t = token.trim();
    if (!o || !r || !t) {
      setError("Owner, repo and token are required.");
      return;
    }
    setBusy(true);
    try {
      const conn: Conn = { owner: o, repo: r, token: t, hfToken: hfToken.trim() || undefined };
      const ws = new GitHubWorkspace(conn);
      await ws.listAccounts();
      onConnect(conn);
    } catch (err: any) {
      const msg = String(err?.message || err);
      if (msg.includes("401") || msg.toLowerCase().includes("bad credentials")) {
        setError(
          `GitHub rejected the token (401). Check that it is valid and has Contents: Read and write on ${o}/${r}.`
        );
      } else if (msg.includes("404")) {
        setError(
          `Repo ${o}/${r} was not found, or the token cannot see it. Use your private workspace repo and give the token access to it.`
        );
      } else {
        setError(msg);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="connect-wrap">
      <div className="card connect-card">
        <div className="brand">
          <img src="./favicon.svg" alt="" width={36} height={36} />
          <div>
            <h1>HiveGPU</h1>
            <div className="muted small">One shared GPU pool on free Colab and Kaggle T4 accounts</div>
          </div>
        </div>

        <p className="muted" style={{ marginTop: 12 }}>
          Connect the private GitHub repo that is your team workspace. The dashboard reads the queue, files, skills and
          outputs from it. Your token is kept only in this browser (localStorage) and goes only to api.github.com.
        </p>

        <form onSubmit={submit}>
          <div className="connect-grid">
            <div className="field">
              <label htmlFor="owner">GitHub owner</label>
              <input
                id="owner"
                className="input"
                value={owner}
                onChange={(e) => setOwner(e.target.value)}
                autoCapitalize="none"
                spellCheck={false}
                placeholder="zarifsharker4"
              />
            </div>
            <div className="field">
              <label htmlFor="repo">Workspace repo</label>
              <input
                id="repo"
                className="input"
                value={repo}
                onChange={(e) => setRepo(e.target.value)}
                autoCapitalize="none"
                spellCheck={false}
                placeholder="hivegpu-workspace"
              />
            </div>
            <div className="field connect-wide">
              <label htmlFor="token">Fine-grained GitHub token (Contents: Read and write)</label>
              <input
                id="token"
                className="input"
                type="password"
                value={token}
                onChange={(e) => setToken(e.target.value)}
                autoComplete="off"
                spellCheck={false}
                placeholder="github_pat_..."
              />
              <span className="hint">
                Create one at{" "}
                <a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noreferrer">
                  github.com/settings/personal-access-tokens/new
                </a>
                : Repository access = only <code>{owner || "owner"}/{repo || "repo"}</code>, Permissions = Contents: Read and
                write. No other permission is needed.
              </span>
            </div>
            <div className="field connect-wide">
              <label htmlFor="hf">Hugging Face token (optional, only for big files over 16 MB)</label>
              <input
                id="hf"
                className="input"
                type="password"
                value={hfToken}
                onChange={(e) => setHfToken(e.target.value)}
                autoComplete="off"
                spellCheck={false}
                placeholder="hf_..."
              />
              <span className="hint">Leave it empty to keep big files as GitHub Release assets in the same repo.</span>
            </div>
          </div>

          {error && (
            <div className="error-note" style={{ marginTop: 12 }} role="alert">
              <span>{error}</span>
            </div>
          )}

          <div className="row" style={{ marginTop: 14 }}>
            <button className="btn btn-primary" type="submit" disabled={busy}>
              {busy ? "Checking the repo..." : "Connect workspace"}
            </button>
            {canCancel && (
              <button className="btn" type="button" onClick={onCancel}>
                Back to demo mode
              </button>
            )}
          </div>
        </form>

        <div className="aside" style={{ marginTop: 14 }}>
          <strong>No account connected yet?</strong> After you connect, open the Workers tab. It shows the one-click Colab
          and Kaggle notebook links for each new account you want to add.
        </div>
        <div className="warn" style={{ marginTop: 10 }}>
          <strong>Fair use:</strong> pooling many free Colab and Kaggle accounts to get around free-tier limits can break
          their terms of service. Connect only accounts you own, run each worker in your own signed-in session, and never
          share passwords. The dashboard never asks for a Google or Kaggle password.
        </div>
        <p className="muted small" style={{ marginTop: 12 }}>
          HiveGPU is open source (MIT):{" "}
          <a href={PUBLIC_REPO} target="_blank" rel="noreferrer">
            {PUBLIC_REPO.replace("https://", "")}
          </a>
        </p>
      </div>
    </div>
  );
}
