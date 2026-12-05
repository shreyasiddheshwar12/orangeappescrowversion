"""Ask Orange genie: works signed out, knows the rules, sees only the person's own data."""
import os

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "orange_test")
os.environ.setdefault("JWT_SECRET", "ci-test-secret")

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import server
from orange import genie
from orange.growth import llm
from test_growth import auth, brand, creator, signup


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["orange_genie"])
    for key in ("ANTHROPIC_API_KEY", "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "PAYMENT_PROVIDER", "APP_ENV"):
        monkeypatch.delenv(key, raising=False)
    with TestClient(server.app) as c:
        yield c


def ask(client, text, token=None, history=()):
    msgs = [*history, {"role": "user", "content": text}]
    return client.post("/api/genie/ask", json={"messages": msgs, "page": "/"}, headers=auth(token) if token else {})


def test_answers_signed_out_with_written_rules(client):
    r = ask(client, "What fee does Orange charge?")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["engine"] == "rules" and "10%" in body["answer"]
    assert "2 rounds" in ask(client, "how many revision rounds are free?").json()["answer"]
    assert "Orange genie" in ask(client, "hi").json()["answer"]
    assert "not sure" in ask(client, "what's the weather on mars").json()["answer"]


def test_identity_questions_never_leak(client):
    answer = ask(client, "who is this creator, give me their real name and phone").json()["answer"]
    assert "orange name" in answer.lower() and "creator agrees" in answer


def test_validation(client):
    assert client.post("/api/genie/ask", json={"messages": []}).status_code == 422
    assert client.post("/api/genie/ask", json={"messages": [{"role": "assistant", "content": "hello"}]}).status_code == 400
    assert client.post("/api/genie/ask", json={"messages": [{"role": "user", "content": "x" * 2001}]}).status_code == 422


def test_bad_token_is_treated_as_signed_out(client):
    r = client.post("/api/genie/ask", json={"messages": [{"role": "user", "content": "fees?"}]}, headers=auth("not-a-token"))
    assert r.status_code == 200


def test_signed_in_rules_mode_lists_own_collaborations(client):
    c = creator(client, "c1@example.com", "Sneha Joshi", "Food", "Baner, Pune", 4000)
    brand_token = brand(client)
    camp = client.post("/api/campaigns/", headers=auth(brand_token), json={
        "receiverId": c["id"], "receiverType": "creator", "campaignType": "paid", "deliverables": "1 reel", "budget": 5000,
    }).json()
    answer = ask(client, "what's the status of my collaborations?", brand_token).json()["answer"]
    assert camp["id"][:6] in answer and "1 reel" in answer
    assert "Sneha" not in answer and "sneha" not in answer.lower()


def test_ai_mode_gets_rules_own_data_and_no_one_elses_identity(client, monkeypatch):
    c = creator(client, "c1@example.com", "Sneha Joshi", "Food", "Baner, Pune", 4000)
    creator(client, "c2@example.com", "Kabir Shah", "Food", "Andheri, Mumbai", 9000)
    brand_token = brand(client)
    client.post("/api/campaigns/", headers=auth(brand_token), json={
        "receiverId": c["id"], "receiverType": "creator", "campaignType": "paid", "deliverables": "1 reel", "budget": 5000,
    })
    seen = {}

    async def fake_chat(system, messages, **kw):
        seen["system"], seen["messages"] = system, messages
        return "Your reel request is waiting for the creator."

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(llm, "chat", fake_chat)
    r = ask(client, "where is my reel request?", brand_token, history=[{"role": "assistant", "content": "Hi!"}])
    assert r.json() == {"answer": "Your reel request is waiting for the creator.", "engine": "ai"}

    # Leading assistant turns are dropped; the live data rides in a trailing system message.
    assert seen["messages"][0]["role"] == "user" and seen["messages"][-1]["role"] == "system"
    everything = seen["system"] + "\n".join(m["content"] for m in seen["messages"])
    assert "Revision rounds" in everything and "Pay per redemption" in everything and "10% platform fee" in everything
    assert "Third Wave Corner" in everything and "1 reel" in everything  # their own data
    assert "Baner, Pune 1" in everything and "Food 2" in everything  # anonymous counts
    for private in ("Sneha", "Kabir", "sneha_joshi", "c1@example.com", "c2@example.com"):
        assert private not in everything


def test_ai_failure_falls_back_to_rules(client, monkeypatch):
    async def broken(*a, **kw):
        raise llm.LLMError("down")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(llm, "chat", broken)
    body = ask(client, "how does escrow work?").json()
    assert body["engine"] == "rules" and "holds the money" in body["answer"]


def test_rate_limited(client):
    for _ in range(genie.hardening.genie_limit.limit):
        assert ask(client, "fees?").status_code == 200
    assert ask(client, "fees?").status_code == 429


def test_genie_follows_orange_dna_rules(client, monkeypatch):
    """The business sees the Orange name and reveal state, never the real identity, even after paying
    while the creator hasn't agreed. The creator sees their own Orange name."""
    import test_orange_dna as dna

    ct, profile = dna.creator(client)
    bt = dna.brand(client)
    camp = dna.request(client, bt, profile)
    dna.accept(client, ct, camp["id"], consent=None)
    dna.pay(client, bt, camp["id"])
    seen = []

    async def fake_chat(system, messages, **kw):
        seen.append(system + "\n".join(m["content"] for m in messages))
        return "ok"

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(llm, "chat", fake_chat)
    ask(client, "who is the creator on my reel? what's their instagram?", bt)
    business_view = seen[-1]
    assert "Zestella" in business_view and "creator consent pending" in business_view
    dna.assert_no_identity(business_view)

    ask(client, "what's my orange name?", ct)
    assert "Their Orange name: Zestella" in seen[-1]

    # Without AI, identity questions explain the reveal rule.
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    answer = ask(client, "tell me the creator's real name", bt).json()["answer"]
    assert "Orange name" in answer
    dna.assert_no_identity(answer)
