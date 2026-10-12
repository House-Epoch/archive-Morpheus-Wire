# `agent_prompts/` — historical archive (do not extend)

This directory is the retired Director-prompt release library (`ms.director-semantics-2.0.x`,
`ms.directors-1.x`, `ms.frame-director-turn-*`) plus the `agents/` role packs. Its loader
(`pipeline/directing/prompts.py`) no longer exists and **no runtime code reads anything here** —
see ADR-006 in `docs/04-decisions/README.md`.

The operative doctrine lives in the skills, where agents actually read it:

- `frame_director_agent/` → mirrored at `skills/generate_storyboard/prompts/frame_director_agent/`
- `video_director_agent/` → mirrored at `skills/direct_video_clip/prompts/video_director_agent/`
- The Chat-Write video doctrine → `skills/direct_video_clip/chatwrite_reference.md`
- Story Atom wave prompts → `skills/story_atom_intake/prompts/` (mirrors `vendors/story_atom/agent_prompts/`)

The mirrors are kept byte-exact against these sources by `tests/test_story_atom_skill_prompts.py`.
Edit the copies here only to preserve history; new or changed doctrine belongs in the skills.
