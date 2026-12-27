import { GitHubClient } from "./github";
import { newJobId } from "./helpers";
import type { Conn, Heartbeat, JobDoc, JobSpec, JobState, JobStatus, JobView } from "./types";

const FRESH_MS = 90_000;

export function nowIso(): string {
  return new Date().toISOString().replace(/\.\d+Z$/, "Z");
}

function decode(bytes: Uint8Array): string {
  return new TextDecoder().decode(bytes);
}

/** Core of the GitHub workspace adapter: accounts, queue and live polling. */
export class GitHubWorkspaceCore {
  mode = "github" as const;
  repoLabel: string;
  gh: GitHubClient;

  constructor(conn: Conn) {
    this.gh = new GitHubClient(conn);
    this.repoLabel = `${conn.owner}/${conn.repo}`;
  }

  async listAccounts(): Promise<Heartbeat[]> {
    const [{ value: registered }, hbItems] = await Promise.all([
      this.gh.getJson<any[]>("state/accounts.json", []),
      this.gh.listDir("state/heartbeats"),
    ]);
    const hbs = await Promise.all(
      hbItems
        .filter((i) => i.type === "file" && i.name.endsWith(".json"))
        .map(async (i) => {
          try {
            const f = await this.gh.getFileRaw(i.path);
            return f ? (JSON.parse(decode(f.bytes)) as Heartbeat) : null;
          } catch {
            return null;
          }
        })
    );
    const map = new Map<string, Heartbeat>();
    for (const hb of hbs) if (hb && hb.account) map.set(hb.account, hb);
    const result: Heartbeat[] = [];
    const seen = new Set<string>();
    const now = Date.now();
    const push = (accId: string, provider: string, label?: string, rec?: any) => {
      if (seen.has(accId)) return;
      seen.add(accId);
      const hb = map.get(accId);
      const fresh = hb ? now - Date.parse(hb.updated_at) < FRESH_MS : false;
      result.push({
        account: accId,
        provider: hb?.provider || provider,
        label: rec?.label || label || accId,
        status: fresh ? hb!.status : "offline",
        job_id: fresh ? hb!.job_id : null,
        progress: fresh ? hb!.progress : undefined,
        stage: fresh ? hb!.stage : undefined,
        gpu: hb?.gpu,
        updated_at: hb?.updated_at || "",
        created_at: rec?.created_at,
      });
    };
    for (const rec of Array.isArray(registered) ? registered : []) {
      if (rec && rec.id) push(rec.id, rec.provider || "colab", rec.label, rec);
    }
    for (const [accId, hb] of map) push(accId, hb.provider || "colab", hb.label);
    result.sort((a, b) => a.account.localeCompare(b.account));
    return result;
  }

  protected async queueDocs(folder: string): Promise<JobDoc[]> {
    const items = (await this.gh.listDir(folder)).filter((i) => i.type === "file" && i.name.endsWith(".json"));
    const docs = await Promise.all(
      items.map(async (i) => {
        try {
          const f = await this.gh.getFileRaw(i.path);
          return f ? (JSON.parse(decode(f.bytes)) as JobDoc) : null;
        } catch {
          return null;
        }
      })
    );
    return docs.filter(Boolean) as JobDoc[];
  }

  private async toView(doc: JobDoc, state: JobState, statusInfo?: JobStatus | null): Promise<JobView> {
    let st: JobStatus | null | undefined = statusInfo;
    if (st === undefined) {
      try {
        st = (await this.gh.getJson<JobStatus | null>(`jobs/${doc.id}/status.json`, null)).value;
      } catch {
        st = null;
      }
    }
    const running = state === "running";
    return {
      ...doc,
      status: state,
      account: doc.claim?.account || st?.account,
      progress: running ? st?.progress ?? 0 : state === "done" ? 100 : 0,
      stage: running ? st?.stage : undefined,
      error: doc.error || st?.error,
      finished_at: doc.finished_at || st?.finished_at,
      statusInfo: st || undefined,
    };
  }

  async listJobs(): Promise<JobView[]> {
    const [pending, running, done, failed] = await Promise.all([
      this.queueDocs("queue/pending"),
      this.queueDocs("queue/running"),
      this.queueDocs("queue/done"),
      this.queueDocs("queue/failed"),
    ]);
    pending.sort((a, b) => a.created_at.localeCompare(b.created_at));
    running.sort((a, b) => a.created_at.localeCompare(b.created_at));
    const byFinish = (a: JobDoc, b: JobDoc) =>
      (b.finished_at || b.created_at).localeCompare(a.finished_at || a.created_at);
    done.sort(byFinish);
    failed.sort(byFinish);
    const recentDone = done.slice(0, 12);
    const recentFailed = failed.slice(0, 10);
    const all = [...running, ...pending, ...recentFailed, ...recentDone];
    const statuses = await Promise.all(
      all.map((d) =>
        this.gh
          .getJson<JobStatus | null>(`jobs/${d.id}/status.json`, null)
          .then((r) => r.value)
          .catch(() => null)
      )
    );
    let idx = 0;
    const views: JobView[] = [];
    for (const d of running) views.push(await this.toView(d, "running", statuses[idx++]));
    for (const d of pending) views.push(await this.toView(d, "pending", statuses[idx++]));
    for (const d of recentFailed) views.push(await this.toView(d, "failed", statuses[idx++]));
    for (const d of recentDone) views.push(await this.toView(d, "done", statuses[idx++]));
    return views;
  }

  async poll(): Promise<{ accounts: Heartbeat[]; active: JobView[] }> {
    const [accounts, pending, running] = await Promise.all([
      this.listAccounts(),
      this.queueDocs("queue/pending"),
      this.queueDocs("queue/running"),
    ]);
    pending.sort((a, b) => a.created_at.localeCompare(b.created_at));
    running.sort((a, b) => a.created_at.localeCompare(b.created_at));
    const activeDocs = [...running, ...pending];
    const statuses = await Promise.all(
      activeDocs.map((d) =>
        this.gh
          .getJson<JobStatus | null>(`jobs/${d.id}/status.json`, null)
          .then((r) => r.value)
          .catch(() => null)
      )
    );
    const active: JobView[] = [];
    let idx = 0;
    for (const d of running) active.push(await this.toView(d, "running", statuses[idx++]));
    for (const d of pending) active.push(await this.toView(d, "pending", statuses[idx++]));
    return { accounts, active };
  }

  async createJob(spec: JobSpec): Promise<JobDoc> {
    const doc: JobDoc = {
      id: newJobId(),
      kind: spec.kind,
      title: spec.title || spec.kind,
      params: spec.params || {},
      created_at: nowIso(),
      created_by: "dashboard",
      parent: null,
      depth: 0,
      attempts: 0,
      on_success: spec.on_success || [],
      on_failure: spec.on_failure || [],
    };
    const ok = await this.gh.createOnly(`queue/pending/${doc.id}.json`, doc, `queue: add ${doc.id} (${doc.kind}) from dashboard`);
    if (!ok) throw new Error("Job id collision. Try again.");
    return doc;
  }

  async getLog(jobId: string): Promise<string> {
    return (await this.gh.getText(`jobs/${jobId}/log.txt`)) || "";
  }

  async rerun(job: JobView): Promise<JobDoc> {
    return this.createJob({
      kind: job.kind,
      title: job.title,
      params: job.params || {},
      on_success: job.on_success,
      on_failure: job.on_failure,
    });
  }
}
