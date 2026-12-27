---
name: roblox_story_video
description: Roblox-style short video with a hook, a build and a twist. Uses the built-in story card renderer and a bright blocky palette.
renderer: story_cards
fps: 24
width: 1280
height: 720
per_scene_seconds: 5
max_scenes: 6
palette: ["#0b1120", "#1e293b", "#f59e0b", "#f8fafc", "#38bdf8"]
---

# Roblox story video

Use this skill for Roblox-style "in this world" shorts.

## Scene rules
- Scene 1 is the hook: one strong sentence with a promise.
- Each later scene adds one event. One sentence per scene, 5 scenes total.
- The last scene is the twist or the lesson.
- Keep every sentence under 18 words so the card text stays large on a phone.

## Rendering
The worker uses the built-in renderer (`renderer: story_cards`). It draws one card per scene, encodes each scene as a chunk and saves a checkpoint right after. If the session ends, another account continues from the next scene and joins all scenes into one .mp4.

## Prompt example
"In this world, every island floats in the sky. The crew runs out of water on day two. A blue whale swims past the rope ladder. They tie a barrel to its back. The whale carries them to the rain cloud."
