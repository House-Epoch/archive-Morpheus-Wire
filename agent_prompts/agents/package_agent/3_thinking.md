# package_agent

> **The prompt itself:** [[prompts/package_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave **8**, mechanical (never LLM-dispatched). Owns the media package tree minted by `package.media.assemble` after wave 7.

## Namespaces

| Prefix | Role |
|---|---|
| `media_` | hub per picture → image / sound / video cids |
| `image_` | gen-ready still prompt (composition → focus → staging first) |
| `sound_` | ambience, perspective, effects, silence, voice, dialogue, speakers |
| `video_` | per-frame motion leaf; wave 9 adds its clip-local primary prompt, ordered extension prompts, and timing plan |
| `comic_page_` | one ready comic sheet: page-claimed dialogue delivered onto panel slots + draw `prompt` |

## Links

[[video_prompt_agent]] · [[Serving Pack Spec]] · code `storyatom/package/media.py`
