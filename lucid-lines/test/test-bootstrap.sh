#!/usr/bin/env bash
# =============================================================================
# test-bootstrap.sh
# Integration test for the Lucid Lines AI bootstrap pipeline.
#
# Flow:
#   1. Register a test user (random email to avoid conflicts)
#   2. Create a project
#   3. Create a source with the Inter/Knotted S1 lore text
#   4. Trigger bootstrap pipeline
#   5. Poll job status until completed or failed (max 5 min)
#   6. Fetch entities and points from the source
#
# Usage:
#   ./test/test-bootstrap.sh
#   BASE_URL=http://localhost:3000 ./test/test-bootstrap.sh
#
# Requirements: curl, jq
# =============================================================================

set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:3000}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
TEST_CONTENT_FILE="$REPO_ROOT/archived/poc/scripts/inter-knotted-s1.txt"
if [[ ! -f "$TEST_CONTENT_FILE" ]]; then
  TEST_CONTENT_FILE="$REPO_ROOT/test-scripts/inter-knotted-s1.txt"
fi
if [[ ! -f "$TEST_CONTENT_FILE" ]]; then
  TEST_CONTENT_FILE="$REPO_ROOT/Test Scripts/scripts/inter-knotted-s1.txt"
fi

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

step() { echo -e "\n${CYAN}==>${NC} $1"; }
ok()   { echo -e "${GREEN}✓${NC} $1"; }
fail() { echo -e "${RED}✗ ERROR:${NC} $1"; exit 1; }
info() { echo -e "  ${YELLOW}$1${NC}"; }

# Extract a JSON field value using jq
jq_field() { echo "$1" | jq -r "$2"; }

# Assert HTTP success flag
assert_success() {
  local body="$1" label="$2"
  local success
  success=$(jq_field "$body" '.success')
  if [[ "$success" != "true" ]]; then
    fail "$label — response: $body"
  fi
}

# ---------------------------------------------------------------------------
# Preflight
# ---------------------------------------------------------------------------
step "Checking prerequisites"
command -v curl >/dev/null || fail "curl is required"
command -v jq   >/dev/null || fail "jq is required"
[[ -f "$TEST_CONTENT_FILE" ]] || fail "Test content not found at: $TEST_CONTENT_FILE"
ok "All prerequisites met"

# Verify server is reachable
step "Verifying server at $BASE_URL"
if ! curl -sf "$BASE_URL" >/dev/null 2>&1 && ! curl -sf "$BASE_URL/auth/me" >/dev/null 2>&1; then
  # 401 is fine — just confirms the server is up
  HTTP_CODE=$(curl -o /dev/null -s -w "%{http_code}" "$BASE_URL/auth/me" 2>/dev/null || echo "000")
  [[ "$HTTP_CODE" == "401" ]] || fail "Server not responding at $BASE_URL (got $HTTP_CODE). Is it running?"
fi
ok "Server is reachable"

# ---------------------------------------------------------------------------
# Step 1: Register a test user
# ---------------------------------------------------------------------------
step "1/6  Registering test user"
TIMESTAMP=$(date +%s)
TEST_EMAIL="test-bootstrap-${TIMESTAMP}@lucidlines.test"
TEST_PASSWORD="testpass123"
TEST_NAME="Bootstrap Test User"

REGISTER_BODY=$(curl -sf -X POST "$BASE_URL/auth/register" \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"$TEST_EMAIL\",\"password\":\"$TEST_PASSWORD\",\"name\":\"$TEST_NAME\"}")

assert_success "$REGISTER_BODY" "register"
TOKEN=$(jq_field "$REGISTER_BODY" '.data.token')
USER_ID=$(jq_field "$REGISTER_BODY" '.data.user.id')
ok "Registered user $TEST_EMAIL (id: $USER_ID)"
info "Token: ${TOKEN:0:40}..."

AUTH_HEADER="Authorization: Bearer $TOKEN"

# ---------------------------------------------------------------------------
# Step 2: Create a project
# ---------------------------------------------------------------------------
step "2/6  Creating project"
PROJECT_BODY=$(curl -sf -X POST "$BASE_URL/projects" \
  -H "Content-Type: application/json" \
  -H "$AUTH_HEADER" \
  -d '{"name":"Inter/Knotted — Test Run","description":"Bootstrap integration test project"}')

assert_success "$PROJECT_BODY" "create project"
PROJECT_ID=$(jq_field "$PROJECT_BODY" '.data.id')
ok "Created project (id: $PROJECT_ID)"

# ---------------------------------------------------------------------------
# Step 3: Create a source with text content
# ---------------------------------------------------------------------------
step "3/6  Creating source from Inter/Knotted S1 lore"
RAW_TEXT=$(cat "$TEST_CONTENT_FILE")
# Escape the text for embedding in JSON (jq handles all quoting/escaping)
SOURCE_JSON=$(jq -n \
  --arg name "Inter/Knotted — Season 1 Lore" \
  --arg format "lore" \
  --arg rawText "$RAW_TEXT" \
  '{name: $name, format: $format, rawText: $rawText}')

SOURCE_BODY=$(curl -sf -X POST "$BASE_URL/projects/$PROJECT_ID/sources" \
  -H "Content-Type: application/json" \
  -H "$AUTH_HEADER" \
  -d "$SOURCE_JSON")

assert_success "$SOURCE_BODY" "create source"
SOURCE_ID=$(jq_field "$SOURCE_BODY" '.data.id')
TOKEN_COUNT=$(jq_field "$SOURCE_BODY" '.data.tokenCount')
ok "Created source (id: $SOURCE_ID, ~${TOKEN_COUNT} tokens)"

# ---------------------------------------------------------------------------
# Step 4: Trigger bootstrap pipeline
# ---------------------------------------------------------------------------
step "4/6  Triggering bootstrap pipeline"
BOOTSTRAP_BODY=$(curl -sf -X POST "$BASE_URL/sources/$SOURCE_ID/bootstrap" \
  -H "Content-Type: application/json" \
  -H "$AUTH_HEADER")

assert_success "$BOOTSTRAP_BODY" "trigger bootstrap"
JOB_ID=$(jq_field "$BOOTSTRAP_BODY" '.data.id')
JOB_STATUS=$(jq_field "$BOOTSTRAP_BODY" '.data.status')
ok "Job enqueued (id: $JOB_ID, initial status: $JOB_STATUS)"

# ---------------------------------------------------------------------------
# Step 5: Poll job status until complete or failed
# ---------------------------------------------------------------------------
step "5/6  Polling job status"
MAX_POLLS=60         # 60 × 5s = 5 minutes max
POLL_INTERVAL=5      # seconds between polls
POLL_COUNT=0

while true; do
  JOB_BODY=$(curl -sf "$BASE_URL/jobs/$JOB_ID" \
    -H "$AUTH_HEADER")

  assert_success "$JOB_BODY" "poll job"
  JOB_STATUS=$(jq_field "$JOB_BODY" '.data.status')
  info "[$((POLL_COUNT + 1))/$MAX_POLLS] Job status: $JOB_STATUS"

  if [[ "$JOB_STATUS" == "completed" ]]; then
    ok "Job completed successfully"
    break
  elif [[ "$JOB_STATUS" == "failed" ]]; then
    ERROR_MSG=$(jq_field "$JOB_BODY" '.data.errorMessage // "unknown error"')
    fail "Job failed: $ERROR_MSG"
  fi

  POLL_COUNT=$((POLL_COUNT + 1))
  if [[ $POLL_COUNT -ge $MAX_POLLS ]]; then
    fail "Job did not complete within $((MAX_POLLS * POLL_INTERVAL))s (last status: $JOB_STATUS)"
  fi

  sleep $POLL_INTERVAL
done

# ---------------------------------------------------------------------------
# Step 6: Fetch entities and points
# ---------------------------------------------------------------------------
step "6/6  Fetching entities and points"

ENTITIES_BODY=$(curl -sf "$BASE_URL/sources/$SOURCE_ID/entities" \
  -H "$AUTH_HEADER")
assert_success "$ENTITIES_BODY" "fetch entities"
ENTITY_COUNT=$(jq_field "$ENTITIES_BODY" '.data | length')
ok "Entities: $ENTITY_COUNT found"

if [[ "$ENTITY_COUNT" -gt 0 ]]; then
  echo ""
  echo "  Sample entities:"
  echo "$ENTITIES_BODY" | jq -r '.data[:5][] | "    • \(.name) [\(.type)]"' 2>/dev/null || true
fi

POINTS_BODY=$(curl -sf "$BASE_URL/sources/$SOURCE_ID/points" \
  -H "$AUTH_HEADER")
assert_success "$POINTS_BODY" "fetch points"
POINT_COUNT=$(jq_field "$POINTS_BODY" '.data | length')
ok "Points: $POINT_COUNT found"

if [[ "$POINT_COUNT" -gt 0 ]]; then
  echo ""
  echo "  Sample points:"
  echo "$POINTS_BODY" | jq -r '.data[:5][] | "    • [\(.ordinal // "?")] \(.title // .label // "(untitled)")"' 2>/dev/null || true
fi

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
echo ""
echo -e "${GREEN}==================================================${NC}"
echo -e "${GREEN}  Bootstrap pipeline integration test PASSED${NC}"
echo -e "${GREEN}==================================================${NC}"
echo ""
echo "  User ID   : $USER_ID"
echo "  Project   : $PROJECT_ID"
echo "  Source    : $SOURCE_ID"
echo "  Job       : $JOB_ID"
echo "  Entities  : $ENTITY_COUNT"
echo "  Points    : $POINT_COUNT"
echo ""
