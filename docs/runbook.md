# AI Video Generation Platform — Runbook

> **Audience**: On-call engineers, SREs, and senior developers.  
> **Last Updated**: Phase 10 — Production Hardening  
> **Namespace**: `video-platform`

---

## Table of Contents

1. [Deploy a New Version](#1-deploy-a-new-version)
2. [Roll Back a Deployment](#2-roll-back-a-deployment)
3. [Manually Retry a Failed Job](#3-manually-retry-a-failed-job)
4. [Drain a Queue (Stop Accepting New Jobs)](#4-drain-a-queue)
5. [Scale Workers Up/Down](#5-scale-workers-updown)
6. [Identify a Bottleneck](#6-identify-a-bottleneck)
7. [Reset a Circuit Breaker](#7-reset-a-circuit-breaker)
8. [Restore from Database Backup](#8-restore-from-database-backup)
9. [Alert Definitions](#9-alert-definitions)
10. [On-Call Escalation](#10-on-call-escalation)

---

## 1. Deploy a New Version

**Automated (CI/CD — preferred)**  
Push or merge to `main`. GitHub Actions [deploy-staging.yml](../.github/workflows/deploy-staging.yml) handles:
1. Build & push Docker image to `ghcr.io` tagged with `git-sha`
2. `kubectl set image` for backend + frontend
3. `kubectl rollout status` (120s timeout)

**Manual (emergency patch)**

```bash
# 1. Build and push manually
docker build -t ghcr.io/your-org/video-platform-backend:manual-patch .
docker push ghcr.io/your-org/video-platform-backend:manual-patch

# 2. Apply to cluster
kubectl set image deployment/backend \
  backend=ghcr.io/your-org/video-platform-backend:manual-patch \
  --namespace=video-platform

# 3. Watch rollout
kubectl rollout status deployment/backend --namespace=video-platform --timeout=120s

# 4. Verify pods are healthy
kubectl get pods --namespace=video-platform -l app=backend
curl -I https://api.your-domain.com/health
```

**Post-deploy checklist**:
- [ ] `GET /health` returns 200
- [ ] `GET /ready` returns 200
- [ ] Grafana "Active Jobs" gauge is not spiking
- [ ] No increase in error rate in Loki logs

---

## 2. Roll Back a Deployment

```bash
# View rollout history
kubectl rollout history deployment/backend --namespace=video-platform

# Roll back to previous revision
kubectl rollout undo deployment/backend --namespace=video-platform

# Or roll back to a specific revision
kubectl rollout undo deployment/backend --namespace=video-platform --to-revision=3

# Watch rollback progress
kubectl rollout status deployment/backend --namespace=video-platform --timeout=90s
```

> ⚠️ If rollback doesn't stabilize within 90 seconds, check pod logs:
> ```bash
> kubectl logs -l app=backend --namespace=video-platform --tail=50
> ```

---

## 3. Manually Retry a Failed Job

### Via SQL (reset job status)

```sql
-- Connect to the production database
-- Step 1: Find the failed job
SELECT id, status, failure_stage, failure_reason, created_at
FROM jobs
WHERE status = 'failed'
ORDER BY created_at DESC
LIMIT 10;

-- Step 2: Reset to QUEUED so Celery picks it up again
UPDATE jobs
SET status = 'queued',
    failure_stage = NULL,
    failure_reason = NULL,
    error_message = NULL
WHERE id = '<job-uuid>';

-- Step 3: Add history record
INSERT INTO job_status_history (job_id, from_status, to_status, reason, timestamp)
VALUES ('<job-uuid>', 'failed', 'queued', 'Manual retry by on-call engineer', NOW());
```

### Via API

```bash
# Note: The platform does not have a dedicated /retry endpoint.
# Cancel the job first, then have the user re-trigger from the UI.
# Alternatively, use the SQL approach above to directly reset state.
```

> **Important**: Before retrying, diagnose why the job failed (check Loki logs filtered by `job_id`). Retrying without fixing the root cause will cause the same failure.

---

## 4. Drain a Queue

**Stop accepting new jobs gracefully** (maintenance window / capacity issue):

```bash
# Option A: Scale the relevant worker to 0 replicas
# This stops consuming tasks — Celery queues in Redis will accumulate
kubectl scale deployment/worker-render --replicas=0 --namespace=video-platform

# Option B: Cancel all pending jobs via SQL
UPDATE jobs SET status = 'cancelled' WHERE status IN ('queued', 'created');
```

**Resume after maintenance:**

```bash
kubectl scale deployment/worker-render --replicas=2 --namespace=video-platform
kubectl rollout status deployment/worker-render --namespace=video-platform
```

**Monitor queue depth during drain** in Grafana:  
Dashboard → "Worker Queue Depths" panel — watch queue values drop to 0.

---

## 5. Scale Workers Up/Down

```bash
# Scale render workers up (e.g., before a large batch)
kubectl scale deployment/worker-render --replicas=4 --namespace=video-platform

# Scale image-gen workers (GPU nodes required)
kubectl scale deployment/worker-image-gen --replicas=3 --namespace=video-platform

# Scale down after load subsides
kubectl scale deployment/worker-render --replicas=2 --namespace=video-platform

# Auto-scaling: backend HPA is already configured (min 2, max 10, CPU 70%)
# Check HPA status
kubectl get hpa --namespace=video-platform
kubectl describe hpa backend-hpa --namespace=video-platform
```

> **Note**: Workers are not under HPA — scale them manually based on queue depth observed in Grafana.

---

## 6. Identify a Bottleneck

### Using Grafana

1. Open `http://localhost:3001` (or your Grafana URL)
2. Navigate to **AI Video Generation Platform** dashboard
3. Check **"Average Stage Duration"** bar chart — the tallest bar is the bottleneck
4. Cross-reference with **"Worker Queue Depths"** — a full queue means workers are saturated

### Using the Pipeline Metrics API

```bash
# Requires authentication and workspace ownership
curl -H "Authorization: Bearer <token>" \
     -H "x-workspace-id: <workspace-id>" \
     https://api.your-domain.com/api/v1/metrics/pipeline
```

This returns per-stage timing stats for recent jobs.

### Using Loki (log correlation)

```logql
# In Grafana → Explore → Loki datasource
# Find all logs for a specific job
{job="backend"} |= `"job_id": "your-job-uuid"`

# Find slow stages (execution > 10 seconds)
{job="backend"} | json | execution_time_ms > 10000
```

### Common bottlenecks and remedies

| Symptom | Likely Cause | Action |
|---------|-------------|--------|
| `rendering` queue full | Too few render workers | Scale `worker-render` up |
| `video_jobs_duration_seconds{stage="research"}` high | Tavily API slow | Check circuit breaker state; consider caching |
| High `circuit_breaker_state{provider="flux"}` | Flux adapter failing | Check Flux service health; reset breaker if recovered |
| `active_jobs_gauge` stuck high | Jobs not completing | Check for deadlocked workers via `kubectl logs` |

---

## 7. Reset a Circuit Breaker

When an AI provider recovers but the circuit breaker is stuck in `open` state:

```bash
# Connect to Redis
kubectl exec -it deployment/redis --namespace=video-platform -- redis-cli

# List all circuit breaker keys
KEYS circuit:*

# Reset a specific provider (e.g., "flux")
DEL circuit:flux:state
DEL circuit:flux:failure_count
DEL circuit:flux:last_failed_time

# Verify reset (should return nothing — circuit is now closed)
GET circuit:flux:state
```

The circuit breaker will revert to `closed` state on the next provider call.

> **Do not reset** until the underlying provider is actually healthy. Check the provider's status page or do a manual test call first.

---

## 8. Restore from Database Backup

> **Important**: This destroys all data since the last backup. Confirm with the team before proceeding.

### PostgreSQL (in-cluster)

```bash
# 1. Get a shell into the postgres pod
kubectl exec -it deployment/postgres --namespace=video-platform -- bash

# 2. Stop accepting connections (optional — prevents new writes during restore)
psql -U postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='video_generation' AND pid <> pg_backend_pid();"

# 3. Drop and recreate the database
psql -U postgres -c "DROP DATABASE IF EXISTS video_generation;"
psql -U postgres -c "CREATE DATABASE video_generation;"

# 4. Restore from dump (assumes backup is available at /backup/latest.dump)
pg_restore -U postgres -d video_generation /backup/latest.dump
```

### PostgreSQL (managed — RDS/CloudSQL)

```bash
# For AWS RDS — restore from automated backup via AWS Console or CLI
aws rds restore-db-instance-to-point-in-time \
  --source-db-instance-identifier video-platform-prod \
  --target-db-instance-identifier video-platform-restored \
  --restore-time 2026-01-01T00:00:00Z

# Then update DATABASE_URL secret to point to the restored instance
kubectl create secret generic video-platform-secrets \
  --namespace=video-platform \
  --from-literal=DATABASE_URL="postgresql://..." \
  --dry-run=client -o yaml | kubectl apply -f -

# Restart backend to pick up new secret
kubectl rollout restart deployment/backend --namespace=video-platform
```

### Run database migrations after restore

```bash
kubectl exec -it deployment/backend --namespace=video-platform -- \
  alembic -c configs/alembic.ini upgrade head
```

---

## 9. Alert Definitions

| Alert | Meaning | First Response |
|-------|---------|----------------|
| `active_jobs_gauge > 30` | Unusual volume of in-flight jobs — possible queue backup | Check worker queue depths, scale workers if needed |
| `circuit_breaker_state{provider} == 1` (open) | AI provider is failing | Check provider status page; do NOT reset until provider is healthy |
| `video_jobs_total{status="failed"} rate > 0.1` | Jobs are failing frequently | Check Loki logs by `status=failed`; look for common error patterns |
| `worker_queue_depth{queue_name} > 100` | Queue saturation | Scale relevant worker deployment |
| `video_jobs_duration_seconds{stage="rendering"} p99 > 300` | Renders taking >5 min | Check FFmpeg logs; check if temp disk is full |
| Backend `/ready` returns 503 | DB or Redis is down | Check postgres and redis pod status immediately |
| `http_requests_total{status_code="429"} rate high` | Rate limiting triggering | Expected under load; if legitimate users — consider raising thresholds |
| `cache_hits_total` near zero | Cache not working | Check Redis connectivity; check TTL config |

---

## 10. On-Call Escalation

> **Placeholder — replace with actual team contacts before going to production.**

### Escalation Path

```
Level 1 (On-call engineer):
  - Investigate using this runbook
  - Expected response time: 15 minutes
  - Tools: kubectl, Grafana, Loki, Redis CLI

Level 2 (Senior engineer / Tech lead):
  - Escalate if issue is not resolved within 30 minutes
  - Or if data loss is possible (database issues)
  - Contact: [PLACEHOLDER — engineering lead]

Level 3 (Engineering Manager + stakeholders):
  - Escalate if SLA breach is imminent (>1h outage)
  - Contact: [PLACEHOLDER — engineering manager]
```

### Incident Response Checklist

- [ ] Acknowledge the alert in PagerDuty / Slack
- [ ] Check Grafana dashboard for abnormal metrics
- [ ] Check Loki for error log patterns
- [ ] Apply a fix or mitigation (from this runbook)
- [ ] Post incident summary in #incidents Slack channel
- [ ] Schedule post-mortem if P1/P2 severity

### Useful Commands Quick Reference

```bash
# Check pod status
kubectl get pods --namespace=video-platform

# Tail backend logs
kubectl logs -l app=backend --namespace=video-platform -f --tail=100

# Check all events (errors first)
kubectl get events --namespace=video-platform --sort-by='.lastTimestamp'

# Describe a crashlooping pod
kubectl describe pod <pod-name> --namespace=video-platform

# Port-forward Grafana locally
kubectl port-forward svc/grafana 3001:3000 --namespace=video-platform

# Emergency: restart all backend pods
kubectl rollout restart deployment/backend --namespace=video-platform
```
