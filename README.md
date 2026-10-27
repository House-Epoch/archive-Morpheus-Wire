> ## MANDATORY RULE: CLEAR AUTHORITY, one owner per job, never intertwined (EJ, 2026-10-26)
> - **Story Atom (`story-atom`) owns and runs the story engine:** the graph, the source cut, the Time Graph, the name merge pre-binding, binding, every graph prompt, the build.
> - **Morpheus Wire media (`morpheus-media`, `morpheus-media-sdk`) makes the media from that graph.** It reads Story Atom's graph and never writes the story.
> - **Story House Studio (`cloud-studio`, `local-studio`) owns the chat agent integration and every external service, SDK and app surface, nothing more.** It calls Story Atom and Morpheus Wire media through their tools; it holds no engine and no media code.
> - **Never intertwined.** No repo imports, copies or reads another repo's code or files; they meet only through the owner's tools and APIs. Work lands only in the repo that owns it. Wiring the repos into each other breaks things the same way code validators around the LLM do.
>
> Full rule: business-vault `Projects/MorpheusWire/Rule-Clear-Authority.md`.

> ## MANDATORY RULE: no code checks on LLM output (EJ, 2026-10-26)
> Applies to every agent and every change in Story Atom and Morpheus Wire. Read it before writing any code that touches an LLM call or a graph write.
> - **The graph is purely semantic.** Every merge, edge, parent and owner is a meaning the LLM decided. Code never computes, infers, adds, splits or removes a relation.
> - **Never** write code that checks, verifies, validates, gates, filters, ranks away, corrects or overrides what an LLM returned, or what it does to the graph.
> - What the LLM **leaves out stays out**. What it **merges is merged**; what it **edges is edged**. A node it creates **incomplete stays incomplete**.
> - **No deterministic checks.** The one allowed deterministic step is the **name merge PRE-BINDING**, which shrinks the blast radius for the LLM's investigation. Nothing deterministic runs after an LLM answer.
> - **Code changes only from experiments EJ explicitly approved.** A mechanical guardrail for these operations is impossible and must never be attempted. A wrong LLM result is fixed in the prompt, never by code around the answer.
>
> Full rule: business-vault `Projects/MorpheusWire/Rule-No-Code-Checks.md`.

# morpheuswire-homepage

The Morpheus Wire web app: the site people sign in to (accounts, beta terms, the OAuth session the cloud services use) and the
**Studio**, where a person chats with the Morpheus agent, builds a story graph from a script, and runs media work on it.
One repo, two Railway services in project `morpheuse-wire`:

| Service | Start | What it is |
|---|---|---|
| `web-home` | `npm start` → `server.mjs` | The page (React/Vite, `src/`), accounts and terms API, OAuth session exchange (`oauth-gateway.mjs`), and the `/studio-api` proxy to the Studio. Domains `morpheuswire.io`, `app.morpheuswire.io` |
| `morpheus-studio` | `node studio/server.mjs` | The Studio operator: chat, pregraph (Time Graph + Graph Binding), Graph Note, media skills, editor, wallet |

Deploy = merge to `main`; Railway builds and deploys both services from `main`.

## The system

```mermaid
flowchart LR
  person([Person in a browser]) --> web[web-home<br/>morpheuswire.io]
  web -->|/studio-api| studio[morpheus-studio<br/>Studio + chat]
  studio -->|Story Atom tools| sa[storyatom-cloud-mcp<br/>Story Atom graph]
  studio -->|media jobs| mw[morpheus-cloud-mcp<br/>Morpheus Wire media]
  hosts([MCP hosts: ChatGPT, Claude]) --> sa
  hosts --> mw
  sdk[morpheus-cloud-sdk<br/>SDK + graph widgets] --> sa
  mw --> sa
  sa --> db[(Supabase)]
  mw --> db
  studio --> db
  web --> db
  studio --> llm([OpenAI gpt-6-luna])
  studio --> hf([Higgsfield])
  cli[cli-route<br/>local provider CLI router]
  classDef here fill:#ffe9a8,stroke:#b8860b,stroke-width:2px;
  class web,studio here;
```

## Inside the Studio

```mermaid
flowchart TD
  page[src/studio<br/>Studio page] -->|/studio-api/chat, /stream| server[studio/server.mjs]
  server --> chat[studio/chat.mjs<br/>chat driver]
  chat --> tools[studio/tools.mjs + chat-tools/<br/>tool registry]
  tools --> skills[studio/skills/*<br/>skill entry points]
  skills --> pg[pre-graph<br/>studio/pregraph.mjs]
  pg --> s1[Stage 1: Time Graph<br/>one small call per batch of time points]
  pg --> s2[Stage 2: Graph Binding<br/>studio/skill/binding.mjs]
  s2 --> r1[Round 1: names first merges + check,<br/>characters, places, time of day, mentions]
  s2 --> r2[Round 2: dialogue, action, wardrobe owners]
  skills --> gn[graph-note<br/>studio/skill/graph-note.mjs]
  skills --> media[media skills<br/>cover, references, storyboard]
  s1 & r1 & r2 & gn -->|story_atom_change / submit| sa[(Story Atom)]
  media -->|Morpheus Wire press| mw[(Morpheus Wire media)]
  server --> store[(Supabase stores:<br/>chat, runs, wallet, costs)]
```

### Graph Binding v2 "Clean Gold" (Stage 2)
Proven on test five against gold (12.8 min vs 19.3, places tokens 0.54M vs 1.56M, nesting and owners equal). No switches:
1. **Names first** (`codeMerges` + `merge-rules.mjs`): name families, short forms, surnames and named place fragments merge in
   code; one merge check call per kind (characters, locations) may split a member out.
2. **One whole-list call** per kind for characters and places; places carry the code's evidence (`locationEvidence`) and read
   the source for at most 2 rounds (`read_slices`).
3. **Props are not bound**: they keep the Time Graph's nodes and links.
4. **Two full passes** R1 → R2 → R1 → R2 (`BINDING_PASSES`, default 2), one call per row or chunk. Resumable from its checkpoint.

## Where things live

| Path | What |
|---|---|
| `server.mjs` | web-home server: `/api/*` accounts, terms, download; `/healthz`; proxies `/studio-api` to the Studio |
| `oauth-gateway.mjs` | The homepage session → Story Atom token exchange (`/oauth/session`), shared by both cloud MCPs |
| `studio-guard.mjs`, `chatgpt-config.mjs` | Studio proxy guard; the ChatGPT app config |
| `src/` | The page (React): sign-in, terms, settings, connectors, the Studio UI (`src/studio`) |
| `studio/server.mjs` | Studio operator: every `/studio-api/*` route, sessions, run journal |
| `studio/chat.mjs`, `chat-text`, `chat-tools/`, `tools.mjs`, `tool-helpers.mjs` | The chat driver and its tool registry |
| `studio/chat-skills/*.md` | Short skill notes the chat loads (`read_skill`) |
| `studio/skills/<name>/` | Skill entry points (`index.mjs` + `SKILL.md`): `pre-graph`, `add-source`, `graph-note`, `graph-edit`, `create-cover`, `fill-media-fields`, `suggest-states`, `make-references`, `generate-cast/location/prop-references`, `build-storyboard` |
| `studio/pregraph.mjs` | The pregraph: Stage 1 Time Graph, then Stage 2 Graph Binding, then close-out |
| `studio/pregraph-record.mjs`, `pregraph-resume.mjs`, `run-journal.mjs` | Run events, resume, the checkpoint journal |
| `studio/time-graph-owners.mjs`, `windows.mjs` | Stage 1 presence/owner writes; text helpers |
| `studio/skill/` | Story Atom work: `binding.mjs`, `merge-rules.mjs`, `mentions.mjs`, `names.mjs`, `places.mjs`, `slice-tool.mjs`, `schema.mjs`, `graph-note*.mjs`, `investigator.mjs`, prompts in `skill/prompts/` |
| `studio/skill/{snapshot-rollback,load-snapshot-copy,run-binding-only,score-vs-gold,merge-report}.mjs` | Binding experiment harness (roll a graph back to its Time Graph, rerun Binding, score against gold) |
| `studio/editor/` | Video editor routes, model, render |
| `studio/media.mjs`, `images.mjs`, `higgsfield.mjs`, `waves.mjs`, `wallet.mjs`, `comic.mjs`, `convert.mjs`, `attachments.mjs` | Media, images, provider jobs, waves, wallet, attachments |
| `studio/store.mjs` | Studio stores (Supabase in production, files in dev) |
| `supabase/` | Migrations, auth config, email template |
| `plugin-submission/` | ChatGPT app submission material |
| `e2e/` | End-to-end checks |

## Operations index

**Chat tools** (`studio/tools.mjs`, `studio/chat-tools/`): `build_graph`, `build_graph_status`, `add_source`, `graph_note`,
`graph_find`, `graph_node`, `graph_window`, `graph_flags`, `fill_fields`, `cover`, `states`, `generate_image`, `image_status`,
`media`, `wave`, `review`, `workspace`, `projects`, `skill`, `read_skill`.

**Studio routes** (`studio/server.mjs`, `studio/editor/routes.mjs`), all under `/studio-api/`: `chat`, `stream`, `call`, `tools`,
`projects`, `source`, `samples`, `pregraph` (+ `/resume`, `/sample`, `/<id>`), `add-source/`, `graph-note/`, `investigator/`,
`attachments`, `images/`, `explore/`, `editor/` (+ `file/`, `jobs/`), `higgsfield` (+ `connect`, `preference`), `providers`
(+ `payer`), `wallet` (+ `request`), `waves/preview`, `waves/approve`, `health`.

**web-home routes** (`server.mjs`): `GET /api/config`, `POST /api/auth/check`, `POST /api/auth/recover`, `POST /api/auth/recover/verify`,
`GET /api/me`, `GET /api/terms`, `POST /api/terms/accept`, `GET /api/download`, `GET /api/file`, `POST /api/admin/upload`,
`GET /api/team/stats`, `GET /healthz`.

## Environment variables (names only)

- **web-home:** `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `RESEND_API_KEY`, `OAUTH_ISSUER`, `SERVICE_TOKEN`,
  `STORY_ATOM_ORIGIN`, `STORY_ATOM_INTERNAL_URL`, `MORPHEUS_CLOUD_ORIGIN`, `STORY_ATOM_SDK_ORIGIN`, `STUDIO_INTERNAL_URL`,
  `CHATGPT_PLUGIN_ORIGIN`, `TERMS_VERSION`, `FILE_DIR`, `RELEASE_FILE_NAME`, `RELEASE_VERSION`, `DOWNLOAD_LINK_SECRET`,
  `ADMIN_UPLOAD_TOKEN`, `NODE_ENV`.
- **morpheus-studio:** `OPENAI_API_KEY`, `CHAT_MODEL` (default `gpt-6-luna`), `CHAT_EFFORT` (default `medium`), `HIGGSFIELD_API_KEY`, `PREGRAPH_PROVIDER`,
  `PREGRAPH_STAGE1_MODEL`, `PREGRAPH_STAGE1_EFFORT`, `PREGRAPH_STAGE1_BATCH`, `PREGRAPH_STAGE1_SAVE_MAX`, `PREGRAPH_REPAIR_MODEL`
  (Binding model), `PREGRAPH_REPAIR_EFFORT`, `BINDING_PASSES`, `STORY_ATOM_ORIGIN`, `STORY_ATOM_INTERNAL_URL`,
  `MORPHEUS_CLOUD_ORIGIN`, `STORY_ATOM_SDK_ORIGIN`, `STUDIO_HOMEPAGE_ORIGIN`, `STUDIO_PORT`, `STUDIO_STORE`, `STUDIO_PREGRAPH_USERS`,
  `SERVICE_TOKEN`, `SUPABASE_*`. Tests read Story Atom's definitions from `STAGE2_SA_ROOT` (a storyatom-cloud-mcp checkout).

## Accounts, terms and data (web-home)

- Sign-up and sign-in are Supabase Auth in the browser (email confirmed through a Resend link, template
  `supabase/templates/confirm.html`); the page sends its access token as a Bearer token. Forgot password: an 8-digit code by
  email, 10 minutes, 5 tries; only a keyed hash is stored.
- Terms (`terms.json`) are published into `beta_terms` once per version; acceptances record version, SHA-256, time, IP and
  browser, and database triggers refuse edits and deletes. Tables have row-level security with no policies: only the server's
  secret key reads them. `scripts/supabase-auth.mjs` applies the auth settings (confirmation, password length, SMTP, redirects).
- Security: HSTS, strict CSP, no framing; rate limits on the email check and recovery; one JSON log line per request and
  event, never passwords, tokens or codes. The download routes serve a file from the `web-home-volume` (`/data`) through a
  15-minute signed link.

## Develop and test

```bash
npm install
cp .env.example .env                     # keys from the access library (never commit .env)
npm run dev:server                       # web-home API on :3000
npm run studio                           # Studio operator on :3106
npm run dev                              # page on :5180 (proxies /api and /studio-api)

npm run typecheck && npm run build
STAGE2_SA_ROOT=../storyatom-cloud-mcp npm run test:studio
STAGE2_SA_ROOT=../storyatom-cloud-mcp node --test "studio/skill/*.test.mjs"
node --test "src/**/*.test.ts"
```
