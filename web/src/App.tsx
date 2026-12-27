import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ArtifactEntry, Conn, FileView, Heartbeat, JobView, SkillInfo } from "./types";
import type { WorkspaceAdapter } from "./adapter";
import { GitHubWorkspace } from "./workspaceFiles";
import { createDemoAdapter } from "./demo";
import { Connect } from "./ui/Connect";
import { Overview } from "./ui/Overview";
import { Jobs } from "./ui/Jobs";
import { Files } from "./ui/Files";
import { Outputs } from "./ui/Outputs";
import { Workers } from "./ui/Workers";
import { ErrorNote } from "./ui/common";

const STORAGE_KEY = "hivegpu.conn.v1";

type Tab = "overview" | "jobs" | "files" | "outputs" | "workers";

const TABS: { id: Tab; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "jobs", label: "Jobs" },
  { id: "files", label: "Files & Skills" },
  { id: "outputs", label: "Outputs" },
  { id: "workers", label: "Workers" },
];

function loadConn(): Conn | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const c = JSON.parse(raw);
    if (c && c.owner && c.repo && c.token) return c as Conn;
  } catch {
    // ignore a broken saved connection
  }
  return null;
}

export default function App() {
  const [conn, setConn] = useState<Conn | null>(() => loadConn());
  const [showConnect, setShowConnect] = useState(false);
  const adapter = useMemo<WorkspaceAdapter>(() => (conn ? new GitHubWorkspace(conn) : createDemoAdapter()), [conn]);

  const [tab, setTab] = useState<Tab>("overview");
  const [accounts, setAccounts] = useState<Heartbeat[]>([]);
  const [jobs, setJobs] = useState<JobView[]>([]);
  const [files, setFiles] = useState<FileView[]>([]);
  const [skills, setSkills] = useState<SkillInfo[]>([]);
  const [outputs, setOutputs] = useState<ArtifactEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [lastSync, setLastSync] = useState(0);
  const alive = useRef(true);
  const activeKey = useRef("");

  const loadAll = useCallback(async () => {
    try {
      const [a, j, f, s, o] = await Promise.all([
        adapter.listAccounts(),
        adapter.listJobs(),
        adapter.listFiles(),
        adapter.listSkills(),
        adapter.listOutputs(),
      ]);
      if (!alive.current) return;
      setAccounts(a);
      setJobs(j);
      setFiles(f);
      setSkills(s);
      setOutputs(o);
      setError("");
      setLastSync(Date.now());
    } catch (err: any) {
      if (alive.current) setError(err?.message || "Could not load the workspace.");
    } finally {
      if (alive.current) setLoading(false);
    }
  }, [adapter]);

  useEffect(() => {
    alive.current = true;
    activeKey.current = "";
    setLoading(true);
    setError("");
    setAccounts([]);
    setJobs([]);
    setFiles([]);
    setSkills([]);
    setOutputs([]);
    loadAll();
    return () => {
      alive.current = false;
    };
  }, [loadAll]);

  // Live poll: accounts and active jobs every 6 s. When the active set changes (new job, finish, requeue) reload all.
  useEffect(() => {
    if (adapter.mode !== "github") return;
    const tick = async () => {
      try {
        const p = await adapter.poll();
        if (!alive.current) return;
        setAccounts(p.accounts);
        setLastSync(Date.now());
        const key = p.active.map((j) => `${j.id}:${j.status}`).sort().join(",");
        if (key !== activeKey.current) {
          activeKey.current = key;
          await loadAll();
          return;
        }
        setJobs((prev) => {
          const map = new Map(prev.map((j) => [j.id, j]));
          for (const j of p.active) map.set(j.id, j);
          const order: Record<string, number> = { running: 0, pending: 1, failed: 2, done: 3 };
          return Array.from(map.values()).sort(
            (x, y) => (order[x.status] ?? 9) - (order[y.status] ?? 9) || x.created_at.localeCompare(y.created_at)
          );
        });
      } catch {
        // Keep the last data. The next tick tries again.
      }
    };
    const t = setInterval(tick, 6000);
    return () => clearInterval(t);
  }, [adapter, loadAll]);

  const onJobsChanged = useCallback(async () => {
    activeKey.current = "";
    await loadAll();
  }, [loadAll]);

  const connect = (next: Conn) => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      // private mode: keep the connection for this tab only
    }
    setConn(next);
    setShowConnect(false);
    setTab("overview");
  };

  const disconnect = () => {
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {
      // ignore
    }
    setConn(null);
    setShowConnect(false);
    setTab("overview");
  };

  if (showConnect) {
    return (
      <div className="app">
        <Connect initial={conn} onConnect={connect} onCancel={() => setShowConnect(false)} canCancel={true} />
      </div>
    );
  }

  const runningCount = jobs.filter((j) => j.status === "running").length;
  const pendingCount = jobs.filter((j) => j.status === "pending").length;

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <img src="./favicon.svg" alt="" width={28} height={28} />
          <div>
            <div className="brand-name">HiveGPU</div>
            <div className="muted small">Team GPU pool</div>
          </div>
        </div>
        <div className="topbar-right">
          <span className="repo-chip" title="The private repo that is the shared workspace">
            {adapter.repoLabel}
          </span>
          {adapter.mode === "github" ? (
            <button className="btn btn-small" onClick={disconnect}>
              Disconnect
            </button>
          ) : (
            <button className="btn btn-small btn-primary" onClick={() => setShowConnect(true)}>
              Connect workspace
            </button>
          )}
        </div>
      </header>

      {adapter.mode === "demo" && (
        <div className="demo-banner">
          <strong>Demo mode.</strong> This is read-only sample data. Connect your own private workspace repo to run real jobs on
          your Colab and Kaggle accounts.{" "}
          <button className="link-btn" onClick={() => setShowConnect(true)}>
            Connect workspace
          </button>
        </div>
      )}

      {adapter.mode === "github" && (
        <nav className="tabs" aria-label="Dashboard sections">
          {TABS.map((t) => (
            <button
              key={t.id}
              className={`tab ${tab === t.id ? "tab-active" : ""}`}
              onClick={() => setTab(t.id)}
            >
              {t.label}
              {t.id === "jobs" && runningCount + pendingCount > 0 ? ` (${runningCount + pendingCount})` : ""}
            </button>
          ))}
        </nav>
      )}

      <main className="content">
        <ErrorNote message={error} onClose={() => setError("")} />
        {tab === "overview" && (
          <Overview
            accounts={accounts}
            jobs={jobs}
            outputs={outputs}
            loading={loading}
            lastSync={lastSync}
            onRefresh={loadAll}
            onGoJobs={() => setTab("jobs")}
            onGoWorkers={() => setTab("workers")}
          />
        )}
        {tab === "jobs" && (
          <Jobs jobs={jobs} skills={skills} adapter={adapter} onRefresh={loadAll} onJobsChanged={onJobsChanged} />
        )}
        {tab === "files" && <Files files={files} skills={skills} adapter={adapter} onChanged={loadAll} />}
        {tab === "outputs" && <Outputs outputs={outputs} jobs={jobs} adapter={adapter} onRefresh={loadAll} />}
        {tab === "workers" && <Workers accounts={accounts} jobs={jobs} adapter={adapter} onChanged={onJobsChanged} />}
      </main>

      <footer className="footer muted small">
        HiveGPU is open source (MIT). No ads, no analytics. Your repo token stays in this browser.
      </footer>
    </div>
  );
}
