#!/bin/bash
# =============================================================================
# XYZ APP — MANAGER PITCH VIDEO GENERATOR (self-healing + retry loop)
# Run this from the project root: bash generate_pitch_video.sh
#
# What this does differently from video_generate.sh:
#   1. Detects the "relation users does not exist" DB error and auto-runs
#      migrations inside the backend container before retrying.
#   2. Submits YOUR script (app that improves spoken English for
#      presentations/interviews) instead of the Dream11 sample.
#   3. Wraps the whole submit->poll flow in a retry loop that keeps trying
#      (with backoff) until the video completes or MAX_ATTEMPTS is hit.
#   4. Saves the final video to /Users/khushpithva/Documents instead of
#      the project root.
# =============================================================================

set -u  # (not -e — we want to catch failures ourselves, not exit blindly)

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m'

log()  { echo -e "${GREEN}[✓]${NC} $1" >&2; }
warn() { echo -e "${YELLOW}[!]${NC} $1" >&2; }
err()  { echo -e "${RED}[✗]${NC} $1" >&2; }
info() { echo -e "${BLUE}[→]${NC} $1" >&2; }

BASE_URL="http://localhost:8000"
EMAIL="test@example.com"
PASSWORD="TestPassword123!"

# >>> EDIT THIS PATH IF YOUR PROJECT ROOT ISN'T THE CURRENT DIRECTORY <<<
OUTPUT_DIR="/Users/khushpithva/Documents"
OUTPUT_FILE="$OUTPUT_DIR/xyz_speak_confidence_demo.mp4"

MAX_ATTEMPTS=5
ATTEMPT=0

# =============================================================================
# STEP 0 — START THE STACK
# =============================================================================

info "Starting Docker stack..."
open -a Docker 2>/dev/null || true
sleep 3

docker compose up -d postgres redis minio || { err "Docker failed. Is Docker Desktop running?"; exit 1; }
sleep 5
docker compose up -d backend worker frontend
sleep 8
log "Stack is up"

info "Checking backend health..."
for i in {1..15}; do
  STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$BASE_URL/health" 2>/dev/null || echo "000")
  if [ "$STATUS" = "200" ]; then
    log "Backend healthy"
    break
  fi
  if [ $i -eq 15 ]; then
    err "Backend not responding after 30s. Check: docker compose logs backend"
    exit 1
  fi
  sleep 2
done

# =============================================================================
# STEP 0.5 — SELF-HEAL: FIX MISSING TABLES (the error you hit)
# =============================================================================

fix_missing_tables() {
  warn "Detected missing tables — locating alembic.ini inside the backend container..."

  ALEMBIC_INI=$(docker compose exec -T backend sh -c "find / -maxdepth 6 -name alembic.ini 2>/dev/null | head -1" 2>/dev/null | tr -d '\r\n')

  if [ -n "$ALEMBIC_INI" ]; then
    info "Found alembic.ini at: $ALEMBIC_INI"
    INI_DIR=$(dirname "$ALEMBIC_INI")
    INI_NAME=$(basename "$ALEMBIC_INI")

    # Attempt 1: cd into the directory containing alembic.ini so any relative
    # script_location in the file resolves correctly, regardless of the
    # container's default WORKDIR — this is the likely fix for
    # "No 'script_location' key found in configuration".
    OUT=$(docker compose exec -T backend sh -c "cd '$INI_DIR' && alembic -c '$INI_NAME' upgrade head" 2>&1); RC=$?
    echo "$OUT" >&2
    if [ $RC -eq 0 ]; then
      log "Migrations applied (alembic upgrade head, run from $INI_DIR)."
      return 0
    fi

    warn "Plain upgrade failed (exit $RC) — checking for existing migration versions..."
    VERSION_COUNT=$(docker compose exec -T backend sh -c "cd '$INI_DIR' && ls -1 alembic/versions 2>/dev/null | wc -l" 2>/dev/null | tr -d '[:space:]')
    if [ -z "$VERSION_COUNT" ] || [ "$VERSION_COUNT" = "0" ]; then
      warn "No migration versions found — generating an initial migration from your models..."
      OUT=$(docker compose exec -T backend sh -c "cd '$INI_DIR' && alembic -c '$INI_NAME' revision --autogenerate -m 'init schema'" 2>&1); RC=$?
      echo "$OUT" >&2
      OUT=$(docker compose exec -T backend sh -c "cd '$INI_DIR' && alembic -c '$INI_NAME' upgrade head" 2>&1); RC=$?
      echo "$OUT" >&2
      if [ $RC -eq 0 ]; then
        log "Initial migration generated and applied."
        return 0
      fi
    fi
  else
    warn "No alembic.ini found anywhere in the container — skipping straight to the metadata.create_all() fallback."
  fi

  # Last resort — create tables directly from SQLAlchemy metadata, bypassing Alembic entirely
  warn "Alembic still isn't creating tables — falling back to Base.metadata.create_all() directly..."
  OUT=$(docker compose exec -T backend python -c "
from app.core.database import engine
from app.models import Base
Base.metadata.create_all(bind=engine)
print('create_all() executed')
" 2>&1); RC=$?
  echo "$OUT" >&2

  if echo "$OUT" | grep -q "create_all() executed"; then
    log "Tables created directly via SQLAlchemy metadata (bypassing Alembic)."
    warn "NOTE: your Alembic migration history is now out of sync with the real schema."
    warn "Root cause to fix properly later: alembic.ini's script_location is likely a relative path that only resolves when alembic is invoked from $INI_DIR (or wherever alembic.ini actually lives) — either always 'cd' there first, or set script_location to an absolute path in alembic.ini."
    return 0
  fi

  err "Could not auto-fix the missing tables. Manual checklist:"
  echo "    1. docker compose exec backend find / -maxdepth 6 -name alembic.ini   # confirm it actually exists in the image" >&2
  echo "    2. docker compose exec backend cat <path-from-step-1>   # check the script_location line specifically" >&2
  echo "    3. docker compose exec backend grep -r target_metadata <dir-from-step-1>/env.py   # confirm env.py imports your real Base" >&2
  echo "    4. docker compose exec postgres psql -U postgres -d video_platform -c '\\dt'   # list tables that actually exist (adjust db name if different)" >&2
  return 1
}

# =============================================================================
# FUNCTIONS: register/login/workspace/project/job/poll
# =============================================================================

register_and_login() {
  info "Registering user..."
  REG=$(curl -s --max-time 10 -X POST "$BASE_URL/api/v1/auth/register" \
    -H "Content-Type: application/json" \
    -d "{\"email\": \"$EMAIL\", \"password\": \"$PASSWORD\"}")

  echo "REGISTER RESPONSE: $REG" >&2

  if echo "$REG" | grep -qi "does not exist"; then
    fix_missing_tables || return 1
    info "Retrying registration after migration fix..."
    REG=$(curl -s --max-time 10 -X POST "$BASE_URL/api/v1/auth/register" \
      -H "Content-Type: application/json" \
      -d "{\"email\": \"$EMAIL\", \"password\": \"$PASSWORD\"}")
    echo "REGISTER RESPONSE (retry): $REG" >&2
  fi

  info "Logging in..."
  LOGIN=$(curl -s --max-time 10 -X POST "$BASE_URL/api/v1/auth/login" \
    -H "Content-Type: application/json" \
    -d "{\"email\": \"$EMAIL\", \"password\": \"$PASSWORD\"}")

  echo "LOGIN RESPONSE: $LOGIN" >&2

  if echo "$LOGIN" | grep -qi "does not exist"; then
    fix_missing_tables || return 1
    info "Retrying login after migration fix..."
    LOGIN=$(curl -s --max-time 10 -X POST "$BASE_URL/api/v1/auth/login" \
      -H "Content-Type: application/json" \
      -d "{\"email\": \"$EMAIL\", \"password\": \"$PASSWORD\"}")
    echo "LOGIN RESPONSE (retry): $LOGIN" >&2
  fi

  TOKEN=$(echo "$LOGIN" | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])" 2>/dev/null)
  if [ -z "$TOKEN" ]; then
    err "Login failed. Response: $LOGIN"
    return 1
  fi
  log "Logged in — token acquired"
  echo "$TOKEN"
}

create_workspace_and_project() {
  local token="$1"
  local auth="Authorization: Bearer $token"

  info "Creating workspace..."
  WS=$(curl -s --max-time 10 -X POST "$BASE_URL/api/v1/workspaces" \
    -H "$auth" -H "Content-Type: application/json" \
    -d '{"name": "My Studio"}')
  echo "WORKSPACE RESPONSE: $WS" >&2
  WS_ID=$(echo "$WS" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])" 2>/dev/null)
  if [ -z "$WS_ID" ]; then
    err "Workspace creation failed. Response: $WS"
    return 1
  fi
  log "Workspace created: $WS_ID"

  info "Creating project..."
  # >>> SCRIPT CONTENT — find/replace XYZ_APP_NAME with your real app name <<<
  PROJECT=$(curl -s --max-time 10 -X POST "$BASE_URL/api/v1/projects" \
    -H "$auth" -H "Content-Type: application/json" \
    -H "x-workspace-id: $WS_ID" \
    -d '{
      "title": "XYZ_APP_NAME — Speak With Confidence",
      "script": "He rehearsed his presentation forty times last night. Still, standing in front of the room, the words would not come out right. Wrong tense. Wrong word. The room could tell. The interview was worse. Every um, every mistranslated thought, quietly costing him the offer. Millions face this every single day. Brilliant ideas, trapped behind broken English. That is where XYZ_APP_NAME comes in. Real-time speech coaching. Instant correction, without judgment. Interview simulations that build real confidence, not just vocabulary. Users do not just speak better. They get heard. They get promoted. They get hired. Because your ideas deserve to be heard clearly. XYZ_APP_NAME. Speak with confidence.",
      "duration": 45,
      "aspect_ratio": "9:16",
      "style": "Commercial"
    }')
  echo "PROJECT RESPONSE: $PROJECT" >&2
  PROJECT_ID=$(echo "$PROJECT" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])" 2>/dev/null)
  if [ -z "$PROJECT_ID" ]; then
    err "Project creation failed. Response: $PROJECT"
    return 1
  fi
  log "Project created: $PROJECT_ID"

  echo "$WS_ID|$PROJECT_ID"
}

submit_and_poll() {
  local token="$1" ws_id="$2" project_id="$3"
  local auth="Authorization: Bearer $token"

  info "Submitting video generation job (attempt $ATTEMPT/$MAX_ATTEMPTS)..."
  JOB=$(curl -s --max-time 10 -X POST "$BASE_URL/api/v1/jobs" \
    -H "$auth" -H "Content-Type: application/json" \
    -H "x-workspace-id: $ws_id" \
    -d "{\"project_id\": \"$project_id\"}")
  echo "JOB RESPONSE: $JOB"
  JOB_ID=$(echo "$JOB" | python3 -c "import sys,json; print(json.load(sys.stdin)['job_id'])" 2>/dev/null)
  if [ -z "$JOB_ID" ]; then
    err "Job submission failed. Response: $JOB"
    return 1
  fi
  log "Job submitted: $JOB_ID"
  echo ""
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo "  JOB ID: $JOB_ID"
  echo "  Watch progress in browser: http://localhost:3000/jobs/$JOB_ID"
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo ""

  local prev_status=""
  while true; do
    STATUS_RESP=$(curl -s "$BASE_URL/api/v1/jobs/$JOB_ID" -H "$auth" -H "x-workspace-id: $ws_id")
    JOB_STATUS=$(echo "$STATUS_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin).get('status','unknown'))" 2>/dev/null)

    if [ "$JOB_STATUS" != "$prev_status" ]; then
      TS=$(date '+%H:%M:%S')
      case "$JOB_STATUS" in
        created)           echo "[$TS] 🔵  Created — waiting in queue" ;;
        queued)            echo "[$TS] 🟡  Queued" ;;
        researching)       echo "[$TS] 🔍  Researching — pulling reference footage/facts..." ;;
        research_complete) echo "[$TS] ✅  Research done" ;;
        planning)          echo "[$TS] 🧠  Planning — breaking script into scenes..." ;;
        planning_complete) echo "[$TS] ✅  Scenes planned" ;;
        generating_assets) echo "[$TS] 🎨  Generating — clips, voice, music..." ;;
        assets_complete)   echo "[$TS] ✅  All assets generated" ;;
        rendering)         echo "[$TS] 🎬  Rendering — compositing final video..." ;;
        completed)         echo "[$TS] 🎉  VIDEO COMPLETE!" ;;
        failed)
          REASON=$(echo "$STATUS_RESP" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('failure_reason','unknown'))" 2>/dev/null)
          echo "[$TS] ❌  FAILED — Reason: $REASON"
          ;;
      esac
      prev_status="$JOB_STATUS"
    fi

    if [ "$JOB_STATUS" = "completed" ]; then
      ASSETS=$(curl -s "$BASE_URL/api/v1/jobs/$JOB_ID/assets" -H "$auth" -H "x-workspace-id: $ws_id")
      FINAL_ASSET=$(echo "$ASSETS" | python3 -c "
import sys, json
assets = json.load(sys.stdin)
for a in assets:
    if a.get('asset_type') == 'final_video' or 'final.mp4' in a.get('storage_path',''):
        print(a.get('id',''))
        break
" 2>/dev/null)

      mkdir -p "$OUTPUT_DIR"
      if [ -n "$FINAL_ASSET" ]; then
        info "Downloading to $OUTPUT_FILE ..."
        curl -s -L "$BASE_URL/api/v1/download/$FINAL_ASSET" \
          -H "$auth" -H "x-workspace-id: $ws_id" \
          -o "$OUTPUT_FILE"
        log "Saved: $OUTPUT_FILE"
      else
        warn "Job completed but no final_video asset found — check /api/v1/jobs/$JOB_ID/assets manually."
      fi
      return 0
    fi

    if [ "$JOB_STATUS" = "failed" ] || [ "$JOB_STATUS" = "cancelled" ]; then
      return 1
    fi

    sleep 3
  done
}

# =============================================================================
# MAIN RETRY LOOP
# =============================================================================

TOKEN=$(register_and_login) || { err "Could not authenticate — aborting."; exit 1; }
WS_PROJECT=$(create_workspace_and_project "$TOKEN") || { err "Could not create project — aborting."; exit 1; }
WS_ID="${WS_PROJECT%%|*}"
PROJECT_ID="${WS_PROJECT##*|}"

SUCCESS=0
while [ $ATTEMPT -lt $MAX_ATTEMPTS ]; do
  ATTEMPT=$((ATTEMPT + 1))
  if submit_and_poll "$TOKEN" "$WS_ID" "$PROJECT_ID"; then
    SUCCESS=1
    break
  fi
  BACKOFF=$((ATTEMPT * 10))
  warn "Attempt $ATTEMPT/$MAX_ATTEMPTS failed. Checking worker logs, then retrying in ${BACKOFF}s..."
  docker compose logs worker --tail 30
  sleep "$BACKOFF"
done

if [ "$SUCCESS" = "1" ]; then
  echo ""
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo "  ✅ DONE — video saved to: $OUTPUT_FILE"
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  exit 0
else
  err "Gave up after $MAX_ATTEMPTS attempts. Run 'docker compose logs worker' and 'docker compose logs backend' for the real failure reason — paste it back to me and I'll diagnose it."
  exit 1
fi