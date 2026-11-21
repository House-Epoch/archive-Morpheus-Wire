#!/bin/bash
# Usage: ./tools/post-news.sh --title 'Title' --body 'Body text' [--version v0.4] [--category update] [--tags 'pipeline,frontend'] [--pinned]
# Requires SYSTEM_API_KEY env var or reads from .env

API_URL=${LUCID_API_URL:-http://localhost:3001/api}

# Parse args
TITLE=''
BODY=''
VERSION=''
CATEGORY='update'
TAGS=''
PINNED=false

while [[ $# -gt 0 ]]; do
  case $1 in
    --title) TITLE="$2"; shift 2;;
    --body) BODY="$2"; shift 2;;
    --version) VERSION="$2"; shift 2;;
    --category) CATEGORY="$2"; shift 2;;
    --tags) TAGS="$2"; shift 2;;
    --pinned) PINNED=true; shift;;
    *) shift;;
  esac
done

# Load SYSTEM_API_KEY from .env if not set
if [ -z "$SYSTEM_API_KEY" ]; then
  if [ -f .env ]; then
    SYSTEM_API_KEY=$(grep SYSTEM_API_KEY .env | cut -d= -f2-)
  fi
fi

if [ -z "$TITLE" ] || [ -z "$BODY" ]; then
  echo 'Error: --title and --body are required'
  exit 1
fi

# Build JSON payload
JSON=$(jq -n \
  --arg title "$TITLE" \
  --arg body "$BODY" \
  --arg version "$VERSION" \
  --arg category "$CATEGORY" \
  --arg tags "$TAGS" \
  --argjson pinned $PINNED \
  '{title: $title, body: $body, category: $category, pinned: $pinned} + (if $version != "" then {version: $version} else {} end) + (if $tags != "" then {tags: $tags} else {} end)')

curl -s -X POST "$API_URL/news" \
  -H 'Content-Type: application/json' \
  -H "x-system-key: $SYSTEM_API_KEY" \
  -d "$JSON" | jq .
