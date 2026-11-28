"""Production safety: config checks, rate limits, security headers, health check and click de-duplication."""
import os

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "orange_test")
os.environ.setdefault("JWT_SECRET", "ci-test-secret")

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import server
from orange import hardening
from test_stage5 import auth, setup_completed

GOOD = {
    "APP_ENV": "production", "JWT_SECRET": "x" * 48, "SEED_ENABLED": "false", "PAYMENT_PROVIDER": "razorpay",
    "FRONTEND_URL": "https://orange.example", "BACKEND_PUBLIC_URL": "https://api.orange.example",
    "CORS_ORIGINS": "https://orange.example", "MONGO_URL": "mongodb+srv://u:p@cluster.mongodb.net",
}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["orange_prod"])
    for key in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "PAYMENT_PROVIDER", "APP_ENV", "ANTHROPIC_API_KEY", "RATE_LIMITS"):
        monkeypatch.delenv(key, raising=False)
    with TestClient(server.app) as c:
        yield c


def test_config_check_accepts_a_real_setup_and_lists_every_problem():
    assert hardening.config_problems(GOOD) == []
    bad = {**GOOD, "JWT_SECRET": "change-me-in-production", "SEED_ENABLED": "true", "PAYMENT_PROVIDER": "simulated",
           "FRONTEND_URL": "http://localhost:3000", "CORS_ORIGINS": "*", "MONGO_URL": "mongodb://localhost:27017"}
    problems = hardening.config_problems(bad)
    assert len(problems) == 6
    assert any("JWT_SECRET" in p for p in problems) and any("SEED_ENABLED" in p for p in problems)


def test_production_refuses_to_start_with_unsafe_config(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        hardening.assert_production_config()
    monkeypatch.setenv("APP_ENV", "development")
    hardening.assert_production_config()  # development never blocks


def test_login_is_rate_limited(client):
    client.post("/api/auth/signup", json={"email": "a@x.com", "password": "secret12", "role": "creator"})
    codes = [client.post("/api/auth/login", json={"email": "a@x.com", "password": "wrong"}).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429


def test_security_headers_and_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Frame-Options"] == "DENY"


def test_seed_is_off_by_default(client, monkeypatch):
    monkeypatch.delenv("SEED_ENABLED", raising=False)
    assert client.post("/api/seed").status_code in (401, 403)


def test_repeat_visits_from_one_person_count_once(client):
    ct, bt, creator, camp = setup_completed(client)
    slug = client.get(f"/api/campaigns/{camp['id']}/tracking", headers=auth(bt)).json()["slug"]
    for _ in range(3):
        assert client.get(f"/api/r/{slug}", follow_redirects=False).status_code == 302
    client.get(f"/api/r/{slug}", headers={"User-Agent": "another-phone"}, follow_redirects=False)
    assert client.get(f"/api/campaigns/{camp['id']}/tracking", headers=auth(bt)).json()["clicks"] == 2
