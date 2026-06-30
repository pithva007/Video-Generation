from fastapi.testclient import TestClient

def test_health_endpoint(client: TestClient):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ["healthy", "degraded", "unhealthy"]
    assert "checks" in data
    assert "latency_ms" in data


def test_ready_endpoint(client: TestClient):
    response = client.get("/api/v1/ready")
    # Under test databases are mock/sqlite in-memory which will be ready
    assert response.status_code in [200, 503]
    data = response.json()
    assert "status" in data


def test_metrics_endpoint(client: TestClient):
    response = client.get("/api/v1/metrics")
    assert response.status_code == 200
    data = response.json()
    assert "database_connected" in data
    assert "redis_connected" in data
    assert "celery_workers_online" in data
