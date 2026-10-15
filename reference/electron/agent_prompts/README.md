# `agent_prompts/` — historical archive (do not extend)

This directory is the retired Director-prompt release library (`ms.director-semantics-2.0.x`,
`ms.directors-1.x`, `ms.frame-director-turn-*`) plus the `agents/` role packs. Its loader
(`pipeline/directing/prompts.py`) no longer exists and **no runtime code reads anything here** —
see ADR-006 in `docs/04-decisions/README.md`.

The operative doctrine lives in the skills, where agents actually read it:

- `frame_director_agent/` → mirrored at `skills/frame_director/prompts/frame_director_agent/`
- `video_director_agent/` → mirrored at `skills/video_director/prompts/video_director_agent/`
- The Chat-Write video doctrine → `skills/video_director/chatwrite_reference.md`
- Story Atom wave prompts → inside the Story Atom engine, `skills/story_atom/engine/agent_prompts/`

The director mirrors are kept byte-exact against these sources by `tests/test_skill_prompt_packs.py`.
Edit the copies here only to preserve history; new or changed doctrine belongs in the skills.
