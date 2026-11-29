"""Smoke tests for the Housing Ecosystem API (hit deployed endpoints)."""
import json
import pytest
import urllib.request

API = "https://fli4fyxbc7.execute-api.ap-southeast-2.amazonaws.com"


def _get(path):
    req = urllib.request.Request(f"{API}{path}")
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read()), resp.status


def _post(path, body):
    data = json.dumps(body).encode()
    req = urllib.request.Request(f"{API}{path}", data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read()), resp.status


def test_health():
    data, status = _get("/health")
    assert status == 200
    assert data["status"] == "ok"
    assert data["dynamodb"] == "connected"


def test_state():
    data, status = _get("/state")
    assert status == 200
    assert "journey" in data
    assert "request_id" in data


def test_profiles():
    data, status = _get("/profiles")
    assert status == 200
    assert len(data["profiles"]) >= 4
    ids = [p["id"] for p in data["profiles"]]
    assert "sarah" in ids


def test_simulate_valid():
    data, status = _post("/simulate", {"event": "reset", "session_id": "test-smoke"})
    assert status == 200
    assert data["status"] == "processed"
    assert data["event"] == "reset"


def test_simulate_invalid():
    try:
        _post("/simulate", {"event": "nonexistent"})
    except urllib.error.HTTPError:
        pass  # 200 with error body (our design returns 200 + error field)
    data, _ = _post("/simulate", {"event": "nonexistent"})
    assert "error" in data
    assert "valid_events" in data


def test_simulate_connect_open_banking():
    _post("/simulate", {"event": "reset", "session_id": "test-smoke"})
    _post("/profile", {"profile_id": "sarah", "session_id": "test-smoke"})
    data, status = _post("/simulate", {"event": "connect_open_banking", "session_id": "test-smoke"})
    assert status == 200
    assert data["status"] == "processed"
    assert "proactive_message" in data


def test_search():
    data, status = _post("/search", {"query": "2 bed keynsham", "session_id": "test-smoke"})
    assert status == 200
    assert "properties" in data
    assert "total" in data


def test_metrics():
    data, status = _get("/metrics")
    assert status == 200
    assert "readiness_score" in data
    assert "ecosystem_connections" in data


def test_switch_profile():
    data, status = _post("/profile", {"profile_id": "emma", "session_id": "test-smoke"})
    assert status == 200
    assert data["status"] == "switched"
    assert data["profile"]["id"] == "emma"
