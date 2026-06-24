from fastapi.testclient import TestClient

from app.main import app


def _token(client, role="employee", sub="alice", name="Alice", external_id="E1001"):
    r = client.post("/auth/dev-login",
                    json={"sub": sub, "name": name, "role": role, "external_id": external_id})
    assert r.status_code == 200
    return r.json()["access_token"]


def test_health_and_ready():
    with TestClient(app) as client:
        assert client.get("/healthz").json()["status"] == "ok"
        assert client.get("/readyz").json()["status"] == "ready"


def test_ask_requires_auth():
    with TestClient(app) as client:
        assert client.post("/ask", json={"question": "hi"}).status_code == 401


def test_ask_flow_and_rbac():
    with TestClient(app) as client:
        emp = _token(client)
        r = client.post("/ask", headers={"Authorization": f"Bearer {emp}"},
                        json={"question": "How much annual leave do I get?"})
        assert r.status_code == 200
        assert r.json()["answer"]

        # employee cannot erase
        r = client.delete("/gdpr/subject/E1002", headers={"Authorization": f"Bearer {emp}"})
        assert r.status_code == 403

        # hr can erase
        hr = _token(client, role="hr", sub="hr1", name="HR", external_id=None)
        r = client.delete("/gdpr/subject/E1002", headers={"Authorization": f"Bearer {hr}"})
        assert r.status_code == 200
        assert r.json()["records_deleted"] >= 1


def test_metrics_exposed():
    with TestClient(app) as client:
        body = client.get("/metrics").text
        assert "shh_requests_total" in body
