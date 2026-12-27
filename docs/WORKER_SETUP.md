# Connect your first Colab and Kaggle account

You need three things:

1. A **private workspace repo** (the shared memory of the pool). Create one on GitHub, for example `your-name/hivegpu-workspace`, and run `hivegpu init` in it once, or just use the dashboard: it reads and writes the same files.
2. A **fine-grained GitHub token** for that one repo: go to [github.com/settings/personal-access-tokens/new](https://github.com/settings/personal-access-tokens/new), Repository access = only `your-name/hivegpu-workspace`, Permissions = **Contents: Read and write**. Nothing else is needed.
3. One or more **Google Colab** and **Kaggle** accounts that you own.

Never type a Google or Kaggle password into HiveGPU or into the notebook. The worker runs inside your own signed-in browser session; the only secret it gets is the GitHub token.

## Google Colab account (T4)

1. Open the notebook with your Colab account signed in: [colab_worker.ipynb](https://colab.research.google.com/github/zarifsharker4/hivegpu/blob/main/worker/colab_worker.ipynb). For a second Google account, open the same link in that account's browser profile and pick **File > Save a copy in Drive** so each account has its own copy.
2. **Runtime > Change runtime type > T4 GPU**, then Save.
3. Click the **key icon** (Secrets) in the left sidebar. Add a secret named `HIVE_REPO_TOKEN` and paste your fine-grained GitHub token. Turn on the notebook access switch.
4. In the config cell set:
   - `HIVE_REPO = "your-name/hivegpu-workspace"`
   - `HIVE_ACCOUNT = "colab-yourname"` (any unique id; one per Google account)
5. **Runtime > Run all**. The first cell installs HiveGPU from GitHub, the last cell starts the worker. Keep the tab open.

When it works you see `[hivegpu colab-yourname] connected to ...` and then `idle` until a job is queued.

## Kaggle account (T4 x2)

1. Open the notebook with your Kaggle account signed in: [kaggle_worker.ipynb](https://www.kaggle.com/kernels/welcome?src=https://raw.githubusercontent.com/zarifsharker4/hivegpu/main/worker/kaggle_worker.ipynb). Kaggle asks you to sign in and then opens a draft copy in your account. Use **File > New Notebook > File > Import Notebook** with the same link for extra Kaggle accounts.
2. Right sidebar: **Settings > Accelerator: GPU T4 x2**, and **Internet: on**.
3. **Add-ons > Secrets > Add a new secret**: name `HIVE_REPO_TOKEN`, value = your fine-grained GitHub token. Attach it to the notebook.
4. In the config cell set `HIVE_REPO` and `HIVE_ACCOUNT = "kaggle-yourname"`.
5. **Run all**. Keep the session open.

## Add as many accounts as your team wants

The pool has no limit on accounts. The only rule is that every account has a **different** `HIVE_ACCOUNT` id. Whichever account is idle picks up the next queued job, one job per account at a time.

You can also add the account row in the dashboard (Workers tab) first: it writes `state/accounts.json` and shows the account as Offline until the notebook runs with that id.

## What happens when a session ends

- Colab shows a warning when it is about to disconnect. With `--colab-hook` (on by default in the notebook) the worker saves the checkpoint, pushes it, and puts the job back in the queue within seconds.
- Kaggle does not warn, and neither platform tells the worker how many minutes are left. The worker counts a 660-minute safety budget and stops cleanly before it, returning the job to the queue.
- If a session dies without any warning, another worker takes the job over after 15 minutes of silence (`--stale-after`) and resumes from the last pushed checkpoint. Checkpoints are pushed every 45 s and after every chunk, so at most a couple of minutes of work is lost.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `No token. Set HIVE_REPO_TOKEN or pass --token.` | Add the secret `HIVE_REPO_TOKEN` to the notebook and attach it, then re-run the config cell. |
| `GitHub 401` | The token is wrong or expired. Make a new fine-grained token for the workspace repo. |
| `GitHub 404` | `HIVE_REPO` is misspelled or the token has no access to that repo. Set Repository access to the workspace repo. |
| Dashboard shows the account Offline | The worker pushes a heartbeat only while the notebook cell is running. Run all cells and keep the tab open. |
| A job looks stuck on a dead account | Wait 15 minutes (stale takeover), or run `hivegpu requeue --job <job-id>` to put it back at once. |
| Video render fails with `ffmpeg not found` | On Colab and Kaggle ffmpeg is preinstalled. Locally: install ffmpeg and Pillow. |
