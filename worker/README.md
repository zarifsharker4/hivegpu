# Worker notebooks

| Notebook | Open it here | Settings |
| --- | --- | --- |
| `colab_worker.ipynb` | [Open in Colab](https://colab.research.google.com/github/zarifsharker4/hivegpu/blob/main/worker/colab_worker.ipynb) | Runtime = T4 GPU. Secret `HIVE_REPO_TOKEN` in Colab Secrets. |
| `kaggle_worker.ipynb` | [Open in Kaggle](https://www.kaggle.com/kernels/welcome?src=https://raw.githubusercontent.com/zarifsharker4/hivegpu/main/worker/kaggle_worker.ipynb) | Accelerator = GPU T4 x2, Internet on. Secret `HIVE_REPO_TOKEN` in Add-ons > Secrets. |

Each connected account runs the notebook in its own signed-in Colab or Kaggle session. The notebook needs one secret, `HIVE_REPO_TOKEN`: a fine-grained GitHub token with **Contents: Read and write** on your workspace repo. It never needs a Google or Kaggle password.

## What the worker does

1. Registers the account in `state/accounts.json` and sends a heartbeat every few seconds to `state/heartbeats/<account>.json`.
2. Claims the oldest pending job by creating `queue/running/<id>.json` (only one worker can create that file).
3. Runs the job kind. Every 45 s, and after every chunk, it pushes `jobs/<id>/status.json`, `log.txt`, `checkpoint.json` and any partial outputs.
4. On success: moves the job to `queue/done/`, writes `outputs/<id>/manifest.json`, and queues the `on_success` children.
5. On failure: moves the job to `queue/failed/` and queues the `on_failure` children.
6. When the session ends (Colab warning, session budget, Ctrl+C): saves, pushes, and returns the job to `queue/pending/` so any other account resumes from the last checkpoint.

## Run a worker without a notebook

Any machine with Python 3.9+ and ffmpeg (optional, for video jobs):

```bash
pip install "git+https://github.com/zarifsharker4/hivegpu.git"
export HIVE_REPO=your-name/hivegpu-workspace
export HIVE_REPO_TOKEN=...   # fine-grained token, Contents: read and write
hivegpu worker --account laptop-1 --provider local
```

## Environment variables

| Variable | Meaning |
| --- | --- |
| `HIVE_REPO` | Workspace repo as `owner/name`. |
| `HIVE_REPO_TOKEN` | GitHub token for the workspace repo (Colab/Kaggle secret). |
| `HIVE_ACCOUNT` | Unique account id, for example `colab-aya`. |
| `HIVE_GPU` | Force the GPU label shown in the dashboard. |
| `HIVE_WORK_DIR` | Local scratch folder (default `~/.hivegpu/work`). |
| `HIVE_SMALL_FILE_MB` | Files up to this size go into the repo (default 16 MB). |
| `HIVE_HF_REPO` / `HIVE_HF_TOKEN` | Optional Hugging Face dataset repo + token for very big files. |

## Honest limits

- Neither Colab nor Kaggle exposes the exact remaining session time. The worker uses a 660-minute safety budget (override with `--session-minutes`) plus frequent checkpoints. On Colab, `--colab-hook` also listens for the disconnect warning.
- Kaggle may stop a session without warning. The next worker takes over a silent running job after 15 minutes (`--stale-after 900`) and resumes from the last pushed checkpoint.
- Pooling many free accounts to get around free-tier limits can break the terms of service. Read [docs/TOS_AND_LIMITS.md](../docs/TOS_AND_LIMITS.md).
