# Morpheus Wire (Canonical Umbrella)

Canonical umbrella repository consolidating the House-Epoch creative studio ecosystem and execution engines.

## Architecture

| Repository | Purpose | URL |
| :--- | :--- | :--- |
| **`cloud-studio`** | Site + Studio chat frontend (Next.js/React web app) | https://github.com/House-Epoch/cloud-studio |
| **`local-studio`** | Desktop Studio application (Electron) | https://github.com/House-Epoch/local-studio |
| **`story-atom`** | Story Atom engine, graph, `sa-*` skills, navigator SDK | https://github.com/House-Epoch/story-atom |
| **`morpheus-media`** | Media routing, Higgsfield/director board pipelines | https://github.com/House-Epoch/morpheus-media |
| **`morpheus-media-sdk`** | Media client SDK & adapters | https://github.com/House-Epoch/morpheus-media-sdk |

---

## Quick Start

### Clone Everything
```bash
git clone --recurse-submodules https://github.com/House-Epoch/morpheuswire.git
```

### Update All Repos to Latest
```bash
git submodule update --remote --merge
```

### Local Dev Stack
Starts each repo with its own start command, in order, from its submodule folder (local only, no sign-in):
```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev-stack.ps1            # start what is not running
powershell -ExecutionPolicy Bypass -File scripts\dev-stack.ps1 -Restart   # restart all four
powershell -ExecutionPolicy Bypass -File scripts\dev-stack.ps1 -Stop      # stop all four
```
| Order | Repo | Started with | Port |
| :--- | :--- | :--- | :--- |
| 1 | `morpheus-media` | `node scripts/dev-local.mjs` (keys from `morpheus-media/.env`) | 3217 |
| 2 | `story-atom` | `node service/server.mjs` (dev user, `story-atom-data/dev-store.jsonl`) | 3216 |
| 3 | `cloud-studio` | `handoff/scripts/start-studio.ps1 -Dev` (API + page; keys from `cloud-studio/.env`) | 3911, 5911 |

Each repo keeps its own `.env` (gitignored). The Studio page is at http://localhost:5911.

### Working with Sub-Repositories
1. Make, test, and commit changes inside the specific sub-repo (`cloud-studio/`, `story-atom/`, etc.).
2. Push from within that sub-repo to its origin.
3. In this umbrella repo, commit the updated submodule commit pointer:
```bash
git add <subfolder>
git commit -m "bump <subfolder>: <description>"
git push origin main
```
