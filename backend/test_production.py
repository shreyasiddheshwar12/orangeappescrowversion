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
    "CLOUDINARY_URL": "cloudinary://key:secret@cloud",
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
           "FRONTEND_URL": "http://localhost:3000", "CORS_ORIGINS": "*", "MONGO_URL": "mongodb://localhost:27017", "CLOUDINARY_URL": ""}
    problems = hardening.config_problems(bad)
    assert len(problems) == 7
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


def test_uploads_go_to_cloudinary_when_configured(client, monkeypatch):
    import cloudinary.uploader
    calls = []

    def fake_upload(data, **opts):
        calls.append(opts)
        return {"secure_url": f"https://res.cloudinary.com/demo/{opts['resource_type']}/upload/orange/{opts['public_id']}.mp4"}

    monkeypatch.setenv("CLOUDINARY_URL", "cloudinary://key:secret@demo")
    monkeypatch.setattr(cloudinary.uploader, "upload", fake_upload)
    token = client.post("/api/auth/signup", json={"email": "u@x.com", "password": "secret12", "role": "creator"}).json()["access_token"]
    r = client.post("/api/uploads", headers=auth(token), files={"file": ("clip.mp4", b"0" * 100, "video/mp4")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["url"].startswith("https://res.cloudinary.com/") and body["thumbnailUrl"].endswith(".jpg") and body["type"] == "video"
    assert calls[0]["resource_type"] == "video" and calls[0]["folder"] == "orange"


def test_database_problems_are_explained_without_leaking_the_link():
    from pymongo.errors import ConfigurationError, OperationFailure, ServerSelectionTimeoutError
    auth = hardening.explain_db_error(OperationFailure("bad auth : authentication failed", code=8000))
    assert "password" in auth and "Database Access" in auth
    dns = hardening.explain_db_error(ConfigurationError("The DNS query name does not exist: _mongodb._tcp.cluster0.abc.mongodb.net."))
    assert "doesn't exist" in dns and "mongodb.net" not in dns
    bad = hardening.explain_db_error(ConfigurationError("Username and password must be escaped according to RFC 3986"))
    assert "valid link" in bad
    net = hardening.explain_db_error(ServerSelectionTimeoutError("ac-1.mongodb.net:27017: connection closed, Timeout: 5s"))
    assert "Network Access" in net and "0.0.0.0/0" in net


def test_health_says_why_the_database_is_down(client, monkeypatch):
    class Down:
        async def command(self, *_):
            raise __import__("pymongo").errors.OperationFailure("bad auth : authentication failed", code=8000)
    monkeypatch.setattr(server, "db", Down())
    r = client.get("/api/health")
    assert r.status_code == 503 and "username or password" in r.json()["detail"]
    assert client.get("/api/live").json() == {"status": "ok"}


def test_common_mongo_url_paste_mistakes_are_forgiven():
    good = "mongodb+srv://u:p@cluster0.abc.mongodb.net/?retryWrites=true"
    for raw in (good, f"  {good} ", f'"{good}"', f"MONGO_URL={good}", f"MONGO_URL='{good}'\n"):
        assert hardening.clean_mongo_url(raw) == good
    from pymongo.errors import InvalidURI
    msg = hardening.explain_db_error(InvalidURI("Invalid URI scheme: URI must begin with 'mongodb://' or 'mongodb+srv://'"))
    assert "must start with mongodb+srv://" in msg
