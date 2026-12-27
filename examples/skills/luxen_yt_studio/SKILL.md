---
name: luxen_yt_studio
description: Faceless 9:16 shorts workflow (LUXEN style) - story script, narrator voice, blocky scenes, captions and music.
renderer: story_cards
fps: 30
width: 720
height: 1280
per_scene_seconds: 4
max_scenes: 6
palette: ["#05070d", "#111827", "#f59e0b", "#f8fafc", "#38bdf8"]
---

# LUXEN YT studio skill

A workflow skill for faceless 9:16 story shorts.

## Steps the worker follows
1. Story script: write 5 to 6 short narration lines (one sentence each) from the job prompt.
2. Voiceover: if the session has `edge-tts`, make one audio file per line with the narrator voice.
3. Scenes: build one blocky scene per line (characters, set, camera) and render each scene as its own chunk.
4. Captions: burn the line text into the lower third of each scene.
5. Music and sound effects: add a quiet music bed and one sound effect per scene.
6. Join: join all chunks into one 1080x1920 .mp4 with -movflags +faststart and upload it as an output.

## Chunking rule
One scene = one chunk. Save the checkpoint after every scene (and after every long step inside a scene). Then a session that ends mid-video loses nothing and the next account resumes at the next scene.

## For full control (custom renderer)
Add `entrypoint: entrypoint.py` to the front matter and put `entrypoint.py` in this folder. The worker runs it with `HIVE_PROMPT`, `HIVE_OUT_DIR`, `HIVE_CHECKPOINT`, `HIVE_CONTEXT_DIR`, `HIVE_WORKDIR`, `HIVE_SKILL_DIR`, `HIVE_JOB_ID` and `HIVE_SKILL`. The worker stops the script with SIGTERM when the session ends, so save the checkpoint often.
