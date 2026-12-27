# Skills

A skill is a folder under `skills/<name>/` with a `SKILL.md` file. Jobs that render media (and agents that read skills) use them. A skill has two parts:

```markdown
---
name: luxen_yt_studio
description: Faceless 9:16 shorts workflow (LUXEN style).
renderer: story_cards
fps: 30
width: 720
height: 1280
per_scene_seconds: 4
max_scenes: 6
palette: ["#05070d", "#111827", "#f59e0b", "#f8fafc", "#38bdf8"]
---

# LUXEN YT studio skill

Steps the worker follows, scene rules, prompt tips ...
```

- The **front matter** (between the `---` lines) sets options the worker reads: `name`, `description`, `renderer`, `fps`, `width`, `height`, `per_scene_seconds`, `max_scenes`, `palette`, `entrypoint`.
- The **body** tells the worker (or the LLM that plans the video) how to do the job: scene rules, chunking rules, prompt tips.
- Any other file in the skill folder (for example `entrypoint.py`, music, fonts) belongs to the skill too.

## Built-in renderer: `story_cards`

`video_render` has a built-in renderer, so a skill works with zero extra code. It:

1. Splits the prompt into scenes (one sentence per scene, at most `max_scenes`).
2. Draws one card per scene with Pillow: title, wrapped text, footer, colors from `palette`.
3. Encodes each scene as its own `.mp4` chunk with ffmpeg and **checkpoints right after every chunk**.
4. Joins the chunks into the final `.mp4` and uploads it with `manifest.json`.

If a session ends after scene 4 of 7, the next worker loads the checkpoint and starts at scene 5. Nothing is rendered twice.

## Custom renderer: `entrypoint.py`

For full control (voice-over, captions, music, real 3D or stock footage) add `entrypoint: entrypoint.py` to the front matter and put `entrypoint.py` in the skill folder. The worker runs it with:

| Name | Meaning |
| --- | --- |
| `HIVE_PROMPT`, `HIVE_PROMPT_FILE` | The job prompt (string and file path). |
| `HIVE_OUT_DIR` | Write final output files here. |
| `HIVE_CHECKPOINT` | JSON file you can read and write to resume. Save it after every chunk. |
| `HIVE_CONTEXT_DIR` | Small files from `files/` (briefs, style guides). |
| `HIVE_WORKDIR` | Scratch folder. |
| `HIVE_SKILL_DIR` | This skill folder. |
| `HIVE_JOB_ID`, `HIVE_SKILL` | Job id and skill name. |

When the session is about to end, the worker sends SIGTERM to your script. Write the checkpoint often and exit cleanly.

## Add a skill

- From the dashboard: **Files & Skills > New skill**. It writes `skills/<name>/SKILL.md`.
- From the CLI or git: commit the folder to your workspace repo.

Shipped examples: [examples/skills/luxen_yt_studio/SKILL.md](../examples/skills/luxen_yt_studio/SKILL.md), [examples/skills/roblox_story_video/SKILL.md](../examples/skills/roblox_story_video/SKILL.md), [examples/skills/story_cards/SKILL.md](../examples/skills/story_cards/SKILL.md).
