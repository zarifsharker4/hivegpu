import type { WorkspaceAdapter } from "./adapter";
import { DEMO_ACCOUNTS, DEMO_FILES, DEMO_OUTPUTS, DEMO_SKILLS } from "./demoCore";
import { DEMO_JOBS, DEMO_LOGS } from "./demoJobs";

const BLOCKED = "Demo mode is read-only. Connect your workspace repo to make changes.";

export function createDemoAdapter(): WorkspaceAdapter {
  const fail = () => Promise.reject(new Error(BLOCKED));
  return {
    mode: "demo",
    repoLabel: "demo-video-team/hivegpu-workspace (demo)",
    listAccounts: async () => DEMO_ACCOUNTS.map((a) => ({ ...a })),
    listJobs: async () => DEMO_JOBS.map((j) => ({ ...j })),
    createJob: fail,
    poll: async () => ({
      accounts: DEMO_ACCOUNTS.map((a) => ({ ...a })),
      active: DEMO_JOBS.filter((j) => j.status === "running" || j.status === "pending").map((j) => ({ ...j })),
    }),
    getLog: async (jobId: string) => DEMO_LOGS[jobId] || "No log lines yet.",
    rerun: fail,
    listFiles: async () => DEMO_FILES.map((f) => ({ ...f })),
    uploadFile: fail,
    deleteFile: fail,
    saveTextFile: fail,
    listSkills: async () => DEMO_SKILLS.map((s) => ({ ...s })),
    saveSkill: fail,
    listOutputs: async () => DEMO_OUTPUTS.map((o) => ({ ...o })),
    download: fail,
    addAccount: fail,
  };
}
