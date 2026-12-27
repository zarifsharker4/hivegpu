import type { ArtifactEntry, FileView, Heartbeat, SkillInfo } from "./types";

const ago = (minutes: number) => new Date(Date.now() - minutes * 60000).toISOString().replace(/\.\d+Z$/, "Z");

// Read-only sample data for demo mode. No network, no token. Nothing here is real.
export const DEMO_ACCOUNTS: Heartbeat[] = [
  {
    account: "colab-aya",
    provider: "colab",
    label: "Aya - Colab T4",
    status: "busy",
    job_id: "job-20261227-101500-a1b2c3",
    progress: 0.62,
    stage: "scene 5 of 7",
    gpu: "Tesla T4 16 GB",
    updated_at: ago(0.2),
    created_at: ago(2880),
  },
  {
    account: "kaggle-mira",
    provider: "kaggle",
    label: "Mira - Kaggle T4 x2",
    status: "busy",
    job_id: "job-20261227-101800-d4e5f6",
    progress: 0.25,
    stage: "running commands",
    gpu: "2x Tesla T4",
    updated_at: ago(0.3),
    created_at: ago(1440),
  },
  {
    account: "colab-omar",
    provider: "colab",
    label: "Omar - Colab T4",
    status: "idle",
    job_id: null,
    gpu: "Tesla T4 16 GB",
    updated_at: ago(0.5),
    created_at: ago(720),
  },
  {
    account: "kaggle-zed",
    provider: "kaggle",
    label: "Zed - Kaggle T4 x2",
    status: "offline",
    job_id: null,
    updated_at: ago(190),
    created_at: ago(4320),
  },
];

export const DEMO_FILES: FileView[] = [
  { name: "brief-sky-whale.md", size: 2140, backend: "repo", path: "files/brief-sky-whale.md" },
  { name: "style-guide.md", size: 1380, backend: "repo", path: "files/style-guide.md" },
  { name: "narrator-voice-notes.txt", size: 620, backend: "repo", path: "files/narrator-voice-notes.txt" },
  { name: "render-settings.json", size: 480, backend: "repo", path: "files/render-settings.json" },
  {
    name: "reference-clip.mp4",
    size: 29360128,
    backend: "release",
    entry: {
      name: "reference-clip.mp4",
      backend: "release",
      release_tag: "artifacts",
      asset: "files--reference-clip.mp4",
      url: "https://github.com/zarifsharker4/hivegpu-workspace/releases/download/artifacts/files--reference-clip.mp4",
      size: 29360128,
      note: "Big file: stored as a GitHub Release asset instead of a repo blob.",
    },
  },
];

export const DEMO_SKILLS: SkillInfo[] = [
  {
    name: "luxen_yt_studio",
    description: "Faceless 9:16 shorts workflow (LUXEN style) - story script, narrator voice, blocky scenes, captions and music.",
    meta: { renderer: "story_cards", width: 720, height: 1280, fps: 30, per_scene_seconds: 4, folder: "luxen_yt_studio" },
    files: ["SKILL.md"],
    readme:
      "---\nname: luxen_yt_studio\ndescription: Faceless 9:16 shorts workflow (LUXEN style)\nrenderer: story_cards\n---\n\n# LUXEN YT studio skill\n\nOne scene = one chunk. Save the checkpoint after every scene.\n",
  },
  {
    name: "roblox_story_video",
    description: "Roblox-style short video with a hook, a build and a twist. Uses the built-in story card renderer.",
    meta: { renderer: "story_cards", width: 1280, height: 720, fps: 24, per_scene_seconds: 5, folder: "roblox_story_video" },
    files: ["SKILL.md"],
    readme:
      "---\nname: roblox_story_video\ndescription: Roblox-style short video with a hook, a build and a twist\nrenderer: story_cards\n---\n\n# Roblox story video\n\nScene 1 is the hook. The last scene is the twist.\n",
  },
  {
    name: "story_cards",
    description: "Built-in renderer. Turns a prompt into story cards and renders each scene as an .mp4 chunk (Pillow + ffmpeg).",
    meta: { fps: 24, width: 1280, height: 720, per_scene_seconds: 4.5, max_scenes: 6, folder: "story_cards" },
    files: ["SKILL.md"],
    readme:
      "---\nname: story_cards\ndescription: Built-in renderer for story cards\nfps: 24\n---\n\n# Story cards skill\n\nEach scene is a chunk and is checkpointed right after it is encoded.\n",
  },
];

export const DEMO_OUTPUTS: ArtifactEntry[] = [
  {
    job_id: "job-20261227-093000-m1n2o3",
    name: "sky-whale-v1.mp4",
    backend: "repo",
    path: "outputs/job-20261227-093000-m1n2o3/sky-whale-v1.mp4",
    size: 8812851,
    created_at: ago(52),
    note: "H.264 720x1280, 24.0 s",
  },
  {
    job_id: "job-20261227-093000-m1n2o3",
    name: "storyboard.md",
    backend: "repo",
    path: "outputs/job-20261227-093000-m1n2o3/storyboard.md",
    size: 2120,
    created_at: ago(52),
  },
  {
    job_id: "job-20261226-200000-w1w2w3",
    name: "model-weights.pt",
    backend: "release",
    release_tag: "artifacts",
    asset: "outputs--job-20261226-200000-w1w2w3--model-weights.pt",
    url: "https://github.com/zarifsharker4/hivegpu-workspace/releases/download/artifacts/outputs--job-20261226-200000-w1w2w3--model-weights.pt",
    size: 50331648,
    created_at: ago(60 * 17),
    note: "Too big for the repo: stored as a GitHub Release asset.",
  },
  {
    job_id: "job-20261227-093000-m1n2o3",
    name: "sky-whale-1080p.mp4",
    backend: "release",
    release_tag: "artifacts",
    asset: "outputs--job-20261227-093000-m1n2o3--sky-whale-1080p.mp4",
    url: "https://github.com/zarifsharker4/hivegpu-workspace/releases/download/artifacts/outputs--job-20261227-093000-m1n2o3--sky-whale-1080p.mp4",
    size: 96468992,
    created_at: ago(50),
    note: "GitHub Release asset (big output)",
  },
  {
    job_id: "job-20261227-071500-x9y8z7",
    name: "server.log",
    backend: "repo",
    path: "outputs/job-20261227-071500-x9y8z7/server.log",
    size: 1140,
    created_at: ago(60 * 5),
  },
];
