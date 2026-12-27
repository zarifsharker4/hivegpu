# Terms of service, fair use and limits

HiveGPU runs jobs on free Google Colab and Kaggle accounts that **you own** and connect yourself. Please read this page before you connect accounts.

## The honest warning

- **Free tiers are for interactive use by one person.** Google Colab and Kaggle give free GPUs to people working in the browser, with limits. Using many accounts, or scripts that keep sessions busy, to get around those limits can break their terms of service. Accounts can be limited, paused or banned.
- **HiveGPU makes this easy, so you must decide if it is fair.** Use it with your own accounts, at a small scale, the way you would use the GPU yourself. Do not resell GPU time, do not run a 24/7 service on free tiers, and do not create accounts to get around limits.
- **No credential collection.** HiveGPU never asks for, stores, steals or scrapes Google or Kaggle passwords, cookies or tokens. A worker runs inside a notebook in **your own signed-in session**. The only secret it gets is a fine-grained GitHub token that you create for your workspace repo.
- **Check the current rules yourself.** The terms change. Read the official pages: Google Colab FAQ (https://research.google.com/colaboratory/faq.html), Kaggle Terms of Service (https://www.kaggle.com/terms) and Kaggle GPU docs (https://www.kaggle.com/docs/efficient-gpu-usage).
- **No warranty.** HiveGPU is MIT licensed open source. You use it at your own risk and you are responsible for how you use your accounts.

## Time limits and session endings

- Colab and Kaggle do **not** expose the exact remaining session time to a notebook. Any tool that claims to know it exactly is guessing.
- HiveGPU is safe instead because it **checkpoints often**: status, log, checkpoint JSON and partial outputs are pushed every 45 s and after every chunk (every scene for a video render).
- The worker also keeps a **safety budget** (`--session-minutes`, default 660 minutes for Colab and Kaggle). It stops cleanly before the budget ends, saves, and puts the job back in the queue.
- On Colab, the notebook turns on `--colab-hook`. It listens for the Colab "session is about to end" warning and checkpoints immediately. This is best effort: Colab can also cut a session without warning.
- If a worker dies silently, its job becomes claimable by another account after 15 minutes (`--stale-after 900`) and resumes from the last pushed checkpoint. At most a few minutes of work is lost.

## Other limits built into HiveGPU

| Limit | Value |
| --- | --- |
| Files kept in the git repo | 16 MB (`HIVE_SMALL_FILE_MB`). Bigger files go to GitHub Releases or Hugging Face. |
| GitHub release asset size | 2 GB (GitHub limit). Use Hugging Face for bigger files. |
| Job attempts before it stays failed | 25 |
| Chain depth (job to job) | 5 |
| One job at a time per account | Yes. Idle accounts pick the next queued job. |
| Heartbeat freshness on the dashboard | Online if seen in the last 90 s. |

## Secrets

- The notebook secret is `HIVE_REPO_TOKEN`: a fine-grained GitHub token with **Contents: Read and write** on your workspace repo only.
- The dashboard keeps the token in your browser (`localStorage`) and sends it only to `api.github.com`. There is no HiveGPU server, no analytics and no ads. The site is static files.
- Never paste a GitHub token, Google password or Kaggle password into a file, a job prompt, a skill or a git commit.
