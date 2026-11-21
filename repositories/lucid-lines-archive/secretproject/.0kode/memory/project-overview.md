# LucidLines AI — Project Overview

## What Is It
Storytelling-to-production engine. Electron desktop app that takes you from pitch idea to watchable media (shows, feature films, short films).

## Core Tech
- **Electron** desktop app, local-first
- **Pluggable AI** — users bring their own LLM via MCP Server, API Key, Local, or CLI
- **SQLite + JSON hybrid** data storage (better-sqlite3)
- **Three-domain model picker** — LLM, Image, Video with per-task overrides

## Key Features
- **Chronograph** — interactive narrative planning surface with swimlanes and tension curves
- **Washing** — progressive refinement pipeline (Skeleton → Flesh → Texture → Polish)
- **Morpheus** — point-and-chat ambient AI partner
- **World Bible** — rich entity profiles (Characters, Locations, Factions, Props)
- **Board** — scene-level visual production with Frames
- **Audio-first production pipeline** — 11Labs voice/SFX, Suno music, timecoded video

## Current Phase
**Context Engine POC** — first build milestone. Validating the extraction pipeline before full Electron build.

## Test Model
Grok 4-1-Fast (xAI) — cheapest/fastest for rapid iteration.

## Test Scripts
- SHORT: `poc/scripts/pitch-flower-courtesan.md` (4KB)
- MEDIUM: `poc/scripts/inter-knotted-s1.txt` (154KB — user's own series)
- LARGE: `poc/scripts/batman-begins.pdf` (231KB — stress test)

## Foundation
32 locked product decisions documented in `lucidlines-product-decisions-v1.md`
