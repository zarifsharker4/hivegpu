# Large files

GitHub repos are not made for big binaries. Files above 100 MB are rejected by git, and a repo full of large files becomes slow to clone and can hit repo size limits. HiveGPU handles this for you.

## What happens automatically

| Size of the file | Where it goes | How it is tracked |
| --- | --- | --- |
| Up to `HIVE_SMALL_FILE_MB` (default **16 MB**) | Straight into the git repo: `files/<name>` or `outputs/<job-id>/<name>` | Normal git file, plus `outputs/<job-id>/manifest.json` for outputs. |
| Bigger than 16 MB | GitHub **Releases** asset on tag `artifacts` | A small pointer file `files/.links/<name>.json` for workspace files, or an entry in the job manifest. |
| Bigger than 16 MB, with `HIVE_HF_REPO` + `HIVE_HF_TOKEN` set on the worker | A **Hugging Face** dataset repo | An entry in the job manifest with the download URL. |

- Release asset names: `files--<name>` for workspace files, `outputs--<job-id>--<basename>` for job outputs.
- GitHub allows up to 2 GB per release asset. For bigger files use Hugging Face.
- The dashboard **Outputs** and **Files & Skills** tabs list everything with a label: `In repo`, `GitHub Release` or `Hugging Face`, and the size. Nothing is hidden.
- The upload of a big file from the dashboard goes straight from your browser to GitHub Releases. If the browser blocks that upload, download the file and use the CLI: `hivegpu upload <file>`.

## How the worker uploads a big output

The worker uses one helper (`ws.artifacts.put(...)`): it checks the size, picks the backend, uploads, and writes the manifest entry. A job kind does not need to know about storage at all. See `hivegpu/storage.py` in the code.

## Git LFS

Git LFS is supported by GitHub, but the worker reads files through the GitHub Contents API, which returns the LFS pointer text, not the file. So do **not** put files for workers under LFS. Keep the automatic split: small files in git, big files in Releases or on Hugging Face.

## Commands

```bash
hivegpu upload big-model.pt                 # -> Releases asset files--big-model.pt + files/.links/big-model.pt.json
hivegpu download --job <job-id> --name big-video.mp4
hivegpu download --path files/brief.md
```

## Downloading a big file without the dashboard

Open the repo's Releases page and download the asset from tag `artifacts`. The manifest in `outputs/<job-id>/manifest.json` or the pointer in `files/.links/` gives you the exact asset name.
