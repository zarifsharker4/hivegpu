import type { ArtifactEntry, FileView, Heartbeat, JobDoc, JobSpec, JobView, SkillInfo } from "./types";

/** Everything the dashboard needs from a connected workspace. Implemented by GitHubWorkspace and the demo. */
export interface WorkspaceAdapter {
  mode: "github" | "demo";
  repoLabel: string;
  listAccounts(): Promise<Heartbeat[]>;
  listJobs(): Promise<JobView[]>;
  createJob(spec: JobSpec): Promise<JobDoc>;
  poll(): Promise<{ accounts: Heartbeat[]; active: JobView[] }>;
  getLog(jobId: string): Promise<string>;
  rerun(job: JobView): Promise<JobDoc>;
  listFiles(): Promise<FileView[]>;
  uploadFile(name: string, blob: Blob): Promise<string>;
  deleteFile(name: string): Promise<void>;
  saveTextFile(name: string, text: string): Promise<void>;
  listSkills(): Promise<SkillInfo[]>;
  saveSkill(name: string, description: string, body: string): Promise<void>;
  listOutputs(): Promise<ArtifactEntry[]>;
  download(entry: ArtifactEntry): Promise<Blob>;
  addAccount(provider: string, label: string, id: string): Promise<Heartbeat>;
}
