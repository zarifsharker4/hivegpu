export type Backend = "repo" | "release" | "huggingface";

export interface Conn {
  owner: string;
  repo: string;
  token: string;
  hfToken?: string;
}

export interface ArtifactEntry {
  job_id?: string;
  name: string;
  backend: Backend;
  path?: string;
  asset?: string;
  asset_id?: number;
  release_tag?: string;
  url?: string;
  hf_repo?: string;
  size?: number;
  created_at?: string;
  note?: string;
  sha256?: string;
}

export interface JobTemplate {
  kind: string;
  title?: string;
  params?: Record<string, any>;
  on_success?: JobTemplate[];
  on_failure?: JobTemplate[];
}

export interface JobDoc {
  id: string;
  kind: string;
  title?: string;
  params: Record<string, any>;
  created_at: string;
  created_by?: string;
  parent?: string | null;
  depth?: number;
  attempts?: number;
  on_success?: JobTemplate[];
  on_failure?: JobTemplate[];
  claim?: { account: string; claimed_at: string; heartbeat_at: string };
  finished_at?: string;
  state?: string;
  result?: any;
  error?: string;
  last_reason?: string;
}

export interface JobStatus {
  job_id: string;
  kind?: string;
  title?: string;
  account?: string;
  state?: string;
  progress?: number;
  stage?: string;
  updated_at?: string;
  finished_at?: string;
  error?: string;
  log_tail?: string;
}

export type JobState = "pending" | "running" | "done" | "failed";

export interface JobView extends JobDoc {
  status: JobState;
  progress: number;
  stage?: string;
  account?: string;
  error?: string;
  finished_at?: string;
  statusInfo?: JobStatus;
}

export interface Heartbeat {
  account: string;
  provider: string;
  status: string;
  job_id?: string | null;
  progress?: number;
  stage?: string;
  updated_at: string;
  gpu?: string;
  note?: string;
  label?: string;
  created_at?: string;
}

export interface SkillInfo {
  name: string;
  description: string;
  meta: Record<string, any>;
  files: string[];
  readme: string;
}

export interface FileView {
  name: string;
  size: number;
  backend: Backend;
  path?: string;
  entry?: ArtifactEntry;
}

export interface JobSpec {
  kind: string;
  title?: string;
  params: Record<string, any>;
  on_success?: JobTemplate[];
  on_failure?: JobTemplate[];
}
