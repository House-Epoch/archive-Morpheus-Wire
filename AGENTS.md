---
permalink: luna-portal/repos/cloud-studio/agents
title: AGENTS
type: note
---

# cloud-studio: rules for agents

This repo is **Story House Studio** (cloud). Read the two mandatory rules at the top of `README.md` first; they rank above
anything else here. Full text: business-vault `Projects/MorpheusWire/Rule-Clear-Authority.md` and `Rule-No-Code-Checks.md`.

## What this repo owns
- The chat turn: the Studio agent's prompt (`studio/chat.mjs` SYSTEM), its tool registry (`studio/tools.mjs`,
  `studio/chat-tools/`), its chat skills (`studio/chat-skills/`, `studio/skills/*/`), the conversation store.
- Every external surface: the site and Studio page (`src/`), accounts, terms, the OAuth session exchange
  (`oauth-gateway.mjs`), the `/studio-api` routes, the ChatGPT and Claude app settings (`chatgpt-config.mjs`).
- Exploration images and their pricing: sketches the chat shows the person, on Replicate (Z-Image Turbo with no input image, Nano Banana 2.1 1K with one; `studio/explore-images.mjs`).
- The cover operation: the chat proposes and the person picks the project cover.
- The Morpheus wallet cost ledger (`studio/money.mjs`): what the Studio's own API key spends.

## What this repo never holds
- Story engine code: the graph, the source cut, the Time Graph, binding, graph notes, graph prompts. Those belong to
  **Story Atom** (`House-Epoch/story-atom`).
- Media code: media routing, the workflow executor, director boards, style sheet compositing, provider jobs. Those belong
  to **Morpheus Wire media** (`House-Epoch/morpheus-media`).
- Any import, copy or file read of another repo (no sibling checkouts, no shared definitions folders).
- Any code that checks, filters, corrects or overrides what the model returned, or what it does to the graph. A wrong
  answer is fixed in the prompt.
- The director board is never shown, linked or named to a person.

## Which tools it calls
| Service | Setting | Called for |
|---|---|---|
| Story Atom MCP | `STORY_ATOM_ORIGIN` | projects, sources, the graph (`story_atom_find`, `_node`, `_window`, `_flags`, `_change`), workspaces, states, the build (`story_atom_pregraph_start`, `story_atom_run`, from House-Epoch/story-atom#43), graph enrichment (`story_atom_enrich_start`, followed with `story_atom_run`), its guide (`story_atom_skill`) |
| Story Atom SDK | `STORY_ATOM_SDK_ORIGIN` | the Graph Navigator's live data (`open_workspace`) and the inline ChatGPT / Claude app |
| Morpheus Wire media MCP | `MORPHEUS_CLOUD_ORIGIN` | media lists and links, waves (`request_wave_approval`, `read_wave`), review (`review_results`, `submit_review`), its guides (`get_skill`, `get_agent_policy`) |
| OpenAI | `OPENAI_API_KEY` | the chat model |
| Replicate | `REPLICATE_API_TOKEN` | the exploration sketches (prunaai/z-image-turbo; google/nano-banana-2.1 1K with an input image) |

## Working here
- Tests: `npm run test:studio`, `node --test "studio/chat-tools/*.test.mjs"`, `npm run typecheck`, `npm run build`.
- Local stack: the umbrella's `scripts/dev-stack.ps1`, or `handoff/scripts/start-studio.ps1 -Dev` once Story Atom (3216) and
  Morpheus Wire media (3217) are up. Dev mode needs no sign-in. Verify changes as a person in the Studio page (5911).
- Every merge to `main` deploys production. Open a PR; EJ merges.