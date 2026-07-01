#!/bin/bash
# =============================================================================
# AI VIDEO PLATFORM — STARTUP & GENERATE YOUR FIRST VIDEO
# Run this from the project root: bash generate_video.sh
# =============================================================================

set -e

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m'

log()  { echo -e "${GREEN}[✓]${NC} $1"; }
warn() { echo -e "${YELLOW}[!]${NC} $1"; }
err()  { echo -e "${RED}[✗]${NC} $1"; exit 1; }
info() { echo -e "${BLUE}[→]${NC} $1"; }

BASE_URL="http://localhost:8000"
EMAIL="test@example.com"
PASSWORD="TestPassword123!"

# =============================================================================
# STEP 1 — START THE STACK
# =============================================================================

info "Starting Docker stack..."
open -a Docker 2>/dev/null || true
sleep 3

docker compose up -d postgres redis minio || err "Docker failed. Is Docker Desktop running?"
sleep 5
docker compose up -d backend worker frontend
sleep 8

log "Stack is up"

# =============================================================================
# STEP 2 — HEALTH CHECK
# =============================================================================

info "Checking backend health..."
for i in {1..15}; do
  STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE_URL/health" 2>/dev/null || echo "000")
  if [ "$STATUS" = "200" ]; then
    log "Backend healthy"
    break
  fi
  if [ $i -eq 15 ]; then
    err "Backend not responding after 30s. Check: docker compose logs backend"
  fi
  sleep 2
done

# =============================================================================
# STEP 3 — REGISTER & LOGIN
# =============================================================================

info "Registering user..."
REG=$(curl -s -X POST "$BASE_URL/api/v1/auth/register" \
  -H "Content-Type: application/json" \
  -d "{\"email\": \"$EMAIL\", \"password\": \"$PASSWORD\", \"full_name\": \"Test User\"}")

echo "$REG" | python3 -c "import sys,json; d=json.load(sys.stdin); exit(0) if 'id' in d or 'detail' in d else exit(1)" 2>/dev/null || true

info "Logging in..."
LOGIN=$(curl -s -X POST "$BASE_URL/api/v1/auth/login" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=$EMAIL&password=$PASSWORD")

TOKEN=$(echo "$LOGIN" | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])" 2>/dev/null)
[ -z "$TOKEN" ] && err "Login failed. Response: $LOGIN"
log "Logged in — token acquired"

AUTH="Authorization: Bearer $TOKEN"

# =============================================================================
# STEP 4 — CREATE WORKSPACE & PROJECT
# =============================================================================

info "Creating workspace..."
WS=$(curl -s -X POST "$BASE_URL/api/v1/workspaces" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"name": "My Studio"}')

WS_ID=$(echo "$WS" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])" 2>/dev/null)
[ -z "$WS_ID" ] && err "Workspace creation failed. Response: $WS"
log "Workspace created: $WS_ID"

info "Creating project..."
PROJECT=$(curl -s -X POST "$BASE_URL/api/v1/projects" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -H "x-workspace-id: $WS_ID" \
  -d '{
    "title": "Dream11 Cricket Ad",
    "description": "Short promotional video for IPL 2026 fantasy cricket"
  }')

PROJECT_ID=$(echo "$PROJECT" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])" 2>/dev/null)
[ -z "$PROJECT_ID" ] && err "Project creation failed. Response: $PROJECT"
log "Project created: $PROJECT_ID"

# =============================================================================
# STEP 5 — SUBMIT THE VIDEO GENERATION JOB
# =============================================================================

info "Submitting video generation job..."

JOB=$(curl -s -X POST "$BASE_URL/api/v1/jobs" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -H "x-workspace-id: $WS_ID" \
  -d "{
    \"project_id\": \"$PROJECT_ID\",
    \"title\": \"Dream11 IPL 2026 — Play Like a Pro\",
    \"script\": \"The IPL is back and bigger than ever. Millions of fans. One fantasy platform that changes the game. With Dream11, you are not just watching cricket — you are playing it. Pick your team. Trust your instincts. Win like a champion. Dream11. Game khelega India.\",
    \"duration\": 30,
    \"aspect_ratio\": \"9:16\",
    \"style\": \"Commercial\"
  }")

JOB_ID=$(echo "$JOB" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])" 2>/dev/null)
[ -z "$JOB_ID" ] && err "Job submission failed. Response: $JOB"
log "Job submitted: $JOB_ID"

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  JOB ID: $JOB_ID"
echo "  Watch progress in browser:"
echo "  http://localhost:3000/jobs/$JOB_ID"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# =============================================================================
# STEP 6 — POLL UNTIL DONE
# =============================================================================

info "Polling job status (Ctrl+C to stop watching, job continues in background)..."
echo ""

TERMINAL_STATES="completed failed cancelled"
PREV_STATUS=""

while true; do
  STATUS_RESP=$(curl -s "$BASE_URL/api/v1/jobs/$JOB_ID" \
    -H "$AUTH" -H "x-workspace-id: $WS_ID")

  STATUS=$(echo "$STATUS_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin).get('status','unknown'))" 2>/dev/null)
  STAGE=$(echo "$STATUS_RESP" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('current_stage', d.get('status','')))" 2>/dev/null)

  if [ "$STATUS" != "$PREV_STATUS" ]; then
    TIMESTAMP=$(date '+%H:%M:%S')
    case "$STATUS" in
      created)          echo "[$TIMESTAMP] 🔵  Created — waiting in queue" ;;
      queued)           echo "[$TIMESTAMP] 🟡  Queued — admission check passed" ;;
      researching)      echo "[$TIMESTAMP] 🔍  Researching — fetching facts and stock assets..." ;;
      research_complete) echo "[$TIMESTAMP] ✅  Research done" ;;
      planning)         echo "[$TIMESTAMP] 🧠  Planning — LLM breaking script into scenes..." ;;
      planning_complete) echo "[$TIMESTAMP] ✅  Scenes planned" ;;
      generating_assets) echo "[$TIMESTAMP] 🎨  Generating — images, video clips, voice, music..." ;;
      assets_complete)  echo "[$TIMESTAMP] ✅  All assets generated" ;;
      rendering)        echo "[$TIMESTAMP] 🎬  Rendering — FFmpeg compositing final video..." ;;
      completed)        echo "[$TIMESTAMP] 🎉  VIDEO COMPLETE!" ;;
      failed)
        REASON=$(echo "$STATUS_RESP" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('failure_reason','unknown'))" 2>/dev/null)
        echo "[$TIMESTAMP] ❌  FAILED at stage: $STAGE"
        echo "    Reason: $REASON"
        ;;
    esac
    PREV_STATUS="$STATUS"
  fi

  # Check for terminal state
  for ts in $TERMINAL_STATES; do
    if [ "$STATUS" = "$ts" ]; then
      echo ""
      if [ "$STATUS" = "completed" ]; then
        # Get download URL
        ASSETS=$(curl -s "$BASE_URL/api/v1/jobs/$JOB_ID/assets" \
          -H "$AUTH" -H "x-workspace-id: $WS_ID" 2>/dev/null)

        FINAL_ASSET=$(echo "$ASSETS" | python3 -c "
import sys, json
assets = json.load(sys.stdin)
for a in assets:
    if a.get('asset_type') == 'final_video' or 'final.mp4' in a.get('storage_path',''):
        print(a.get('id',''))
        break
" 2>/dev/null)

        echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
        echo "  ✅ YOUR VIDEO IS READY"
        echo ""
        echo "  Download:"
        echo "  curl -O -J \"$BASE_URL/api/v1/download/$FINAL_ASSET\" \\"
        echo "       -H \"$AUTH\" -H \"x-workspace-id: $WS_ID\""
        echo ""
        echo "  Or open in browser:"
        echo "  http://localhost:3000/jobs/$JOB_ID"
        echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

        # Auto-download
        if [ -n "$FINAL_ASSET" ]; then
          info "Auto-downloading final.mp4..."
          curl -s -L "$BASE_URL/api/v1/download/$FINAL_ASSET" \
            -H "$AUTH" -H "x-workspace-id: $WS_ID" \
            -o "./dream11_ad_final.mp4"
          log "Saved to: ./dream11_ad_final.mp4"
        fi
      fi
      exit 0
    fi
  done

  sleep 3
done