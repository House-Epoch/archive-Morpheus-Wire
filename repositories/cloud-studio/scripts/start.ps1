# Studio operator on the Loop Lead port (3106). Starts with no launch env set: the defaults in studio/server.mjs,
# studio/pregraph.mjs and studio/sa-root.mjs apply (STUDIO_PORT 3106, STORY_ATOM_ORIGIN http://localhost:3216,
# FILE_DIR .data-loop, PREGRAPH_PROVIDER openai, PREGRAPH_STAGE1_BATCH 4, PREGRAPH_STAGE1_SAVE_MAX 1000).
# Only the repo .env secrets file is loaded.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
& node --env-file=.env studio/server.mjs
