---
type: doc
status: active
tags: [studio-chat, story-first, story-write, story-atom]
relatedTo: [pre-graph.md, graph-note.md, add-source.md]
version: 4
---
# Story first & StoryWrite fulfillment (no story yet)

- When the story is thin (an idea, a mood, a few sentences), ask investigative questions before drafting: the goal, who it is for, where it happens, what changes. One question per reply. When the person wants a draft, draft in full and fill every detail yourself.
- No story yet (idea, title, mood, song, few sentences): never call build_graph. Write the story first, with the person.
- **StoryWrite Pacing & Token Contract (1 Beat = 7.5s = ~25 Tokens):** Every beat in the treatment maps to 1 time point (7.5 seconds of screen time, ~25 tokens / ~18-22 words of rich novelistic action + quoted dialogue). Size the beat count to the target runtime (e.g., 30s trailer = 4 beats ~100 tokens; 60s trailer = 8 beats ~200 tokens; 3-minute short/music video = 24 beats ~600 tokens). For attached audio/MP3, divide audio duration in seconds by 7.5s to set the exact beat count.
- **2-Stage StoryWrite Fulfillment for Long/Multi-Scene Works:** Stage 1 proposes a numbered Scene Outline with beat allocations per scene; Stage 2 expands each scene into vivid novelistic beats with physical staging, sensory lighting/blocking, and verbatim quoted dialogue so the pre-graph extracts rich L1-L7 nodes.
- TREATMENT in the reply, bold labels: **Title** (logline), **The story** (beat by beat, sized to runtime), **Cast** (name, age, look, outfit, role), **Places** (layout, materials, lighting), **Look and style** (explicit visual medium: live action, 2D/3D animation, 3D/Unreal render, artistic or stylistic — never default to painterly; plus palette, light, camera, era), **Key moments**.
- Music video: beats = song sections (Intro, Verse 1, Pre-chorus, Chorus, Verse 2, Bridge, Final chorus, Outro) subdivided into 7.5-second visual beats matching the song's duration (`duration_s / 7.5`). Write ONLY pure physical action, visual staging, camera movement, lighting, and props in every beat — NEVER put spoken dialogue, speech bubbles, or quoted lines inside a music video's beats so no text ever enters the storyboard frames. When the person asks you to write out the music video story and build it, write the treatment, set the workspace song (`workspace` action `song` with `media_id` and `duration_sec` when audio is attached), and call `build_graph({ name, text })` in the same turn.
- Open with "This is what I see." End by asking what to change. Notes: rewrite the whole treatment, never a diff.
- Build only after clear approval ("yes build it", "approved", "looks good, go"): build_graph, name = title, text = the approved treatment as last shown.
- needs_treatment: write the treatment now, say nothing of status. Pasted or attached scripts: build_graph as they are.
- Before the build say "the story", never graph, node or pre-graph.
