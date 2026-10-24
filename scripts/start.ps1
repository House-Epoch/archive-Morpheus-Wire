# Story Atom on the Loop Lead port (3216). Starts with no launch env set: the defaults in service/server.mjs
# (SA_PORT 3216) and service/sa/store/index.mjs (SA_COMMIT_SAVE 1) apply. Only the repo .env secrets file is loaded.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
& node --env-file=.env service/server.mjs
