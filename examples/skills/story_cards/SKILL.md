---
name: story_cards
description: Built-in renderer. Turns a prompt into story cards and renders each scene as an .mp4 chunk (Pillow + ffmpeg).
fps: 24
width: 1280
height: 720
per_scene_seconds: 4.5
max_scenes: 6
palette: ["#0b1120", "#111827", "#f59e0b", "#f8fafc", "#38bdf8"]
---

# Story cards skill

This skill uses the renderer built into HiveGPU (`video_render`). It splits the prompt into up to `max_scenes` scenes and renders each scene as a card: heading, wrapped text and a footer. Each scene is a chunk and is checkpointed right after it is encoded, so a session can end after any scene and another account continues.

## Prompt tips
- Write one sentence per scene.
- Keep each sentence under 20 words for a clean card.
- Put the title in the job `title` field or in `title` in the job params.

## Options
Set `fps`, `width`, `height`, `per_scene_seconds`, `max_scenes` or `palette` in the front matter, or `duration_seconds`, `title` and `filename` in the job params.
