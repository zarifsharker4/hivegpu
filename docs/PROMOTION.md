# Launch posts (drafts)

Copy, edit, post yourself. Nothing here has been posted. Keep the fair-use line in every post: it is honest and it protects the project.

## X / Twitter

> Built HiveGPU: a team GPU pool on free Colab + Kaggle T4 accounts.
>
> One private GitHub repo is the workspace: job queue, context files, skills, checkpoints, outputs.
>
> Workers checkpoint every few minutes, so when a session dies mid-render, the next account continues from the last scene.
>
> 4 job kinds (video render from a skill, fix + re-render, codegen, model hosting) and you can chain them.
>
> MIT. Dark web dashboard + Android APK + one-click worker notebooks.
>
> Fair warning: pooling free accounts to skip free-tier limits can break the ToS. Read the limits page first.
>
> https://github.com/zarifsharker4/hivegpu

## Reddit (r/opensource, r/selfhosted, r/SideProject)

**Title:** HiveGPU - I made a team GPU pool out of free Colab and Kaggle T4 accounts, with a GitHub repo as the workspace

> Hi all,
>
> I kept losing Colab sessions in the middle of renders. So I built HiveGPU: a small Python worker + a static dashboard. One private GitHub repo holds everything: the job queue, skills, context files, checkpoints and outputs.
>
> Each teammate runs the Colab or Kaggle notebook in their own signed-in session. A worker claims the next job from the repo, saves checkpoints every 45 seconds and after every chunk, and pushes the final files. If a session ends, the job goes back to the queue and any other account continues from the last checkpoint.
>
> Job kinds live in one folder (hivegpu/jobs/*.py) and you can chain them: codegen -> video_render -> render_fix (check and re-render).
>
> Big files (over 16 MB) go to GitHub Releases assets or Hugging Face automatically, and the dashboard shows where every file lives.
>
> Links: repo https://github.com/zarifsharker4/hivegpu | live dashboard (demo mode, no login needed) https://hivegpu-2epk3x.freebuff.site | APK on Releases.
>
> Honest caveat: neither Colab nor Kaggle tells a notebook how much session time is left, and pooling free accounts to get around free-tier limits can break their terms of service. HiveGPU never handles Google or Kaggle passwords. If that is a problem for you, do not use it.
>
> Feedback welcome, especially on the queue protocol and new job kinds.

## Hacker News (Show HN)

**Title:** Show HN: HiveGPU - a team GPU pool on free Colab and Kaggle accounts

> I built HiveGPU because free Colab sessions end at the worst time. The trick is boring: a private GitHub repo is the shared memory. The queue is a folder, claiming a job is creating one file (so only one worker can win), and state, logs, checkpoints and outputs are small commits the worker pushes every 45 seconds and after every chunk.
>
> A job kind is one Python class that registers itself. There are four: video_render (renders an .mp4 from a skill + prompt, chunked by scene), render_fix (diagnoses a bad render, re-renders), codegen, and inference (serves a model with a trycloudflare URL while the session lives). Jobs chain through on_success / on_failure.
>
> The dashboard is a static React app that talks to the GitHub API directly with your own fine-grained token, so there is no backend. Demo mode is read-only sample data. There is also an Android WebView APK built by GitHub Actions.
>
> Limits are real: Colab and Kaggle do not expose the remaining session time, so safety comes from frequent checkpoints and a session safety budget. Pooling free accounts to avoid free-tier limits can break their terms, and the README says so plainly.
>
> Code: https://github.com/zarifsharker4/hivegpu (MIT). Demo: https://hivegpu-2epk3x.freebuff.site
>
> Happy to answer questions about the queue protocol or the chunking.

## Product Hunt

**Tagline:** A team GPU pool on free Colab and Kaggle T4 accounts.

**Description:**

> HiveGPU turns a private GitHub repo into a shared GPU workspace. Teammates connect their own Colab and Kaggle accounts by running a worker notebook in their signed-in session; the pool adds up the GPU hours. Jobs (render a video from a skill, fix and re-render, generate or fix code, host a model) wait in a queue and the next idle account claims them. Workers push checkpoints every few minutes, so a session that ends mid-job loses almost nothing. Includes a dark static dashboard, an Android APK and a CLI. MIT licensed.

**First comment:**

> Hi PH! No ads, no analytics, no sign-up wall: the dashboard uses your own GitHub token in your own browser. The honest part: Colab and Kaggle do not tell a notebook how much time is left, so HiveGPU relies on frequent checkpoints, and pooling free accounts to get around free-tier limits can go against their terms. Read the limits page before connecting accounts. Feedback welcome!

## README badges and "star this repo"

Badges are at the top of the README. If the project is useful to you, a star helps other people find it: https://github.com/zarifsharker4/hivegpu
