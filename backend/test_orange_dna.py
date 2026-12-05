"""Orange DNA: usernames, anonymous profiles and the paid identity reveal."""
import hashlib
import hmac
import json
import os

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "orange_test")
os.environ.setdefault("JWT_SECRET", "ci-test-secret")

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import server
from orange.dna import naming, reveal
from orange.payments.razorpay import RazorpayProvider

REAL_NAME, IG, EMAIL = "Asha Kulkarni", "asha.eats", "asha@x.com"
CHOICES = {"interests": ["food", "travel"], "personality": ["playful"]}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["orange_dna"])
    for key in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "PAYMENT_PROVIDER", "APP_ENV", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    with TestClient(server.app) as c:
        yield c


def auth(t):
    return {"Authorization": f"Bearer {t}"}


def signup(client, email, role):
    r = client.post("/api/auth/signup", json={"email": email, "password": "secret12", "role": role})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def db_call(client, fn, *a):
    return client.portal.call(fn, *a)


def creator(client, email=EMAIL, name=REAL_NAME, ig=IG, orange="Zestella"):
    t = signup(client, email, "creator")
    p = client.post("/api/creator/profile", headers=auth(t), json={"name": name, "niches": ["Food"], "location": "Baner, Pune",
                                                                    "followersCount": 17000, "rates": {"reelPrice": 10000}}).json()
    db_call(client, server.db.creator_profiles.update_one, {"id": p["id"]}, {"$set": {"instagramVerified": True, "instagramUsername": ig}})
    db_call(client, server.db.users.update_one, {"id": p["userId"]}, {"$set": {"instagramVerified": True, "instagramUsername": ig}})
    if orange:
        r = client.post("/api/dna/claim", headers=auth(t), json={"username": orange, **CHOICES})
        assert r.status_code == 200, r.text
    return t, p


def brand(client, email="cafe@x.com", name="Third Wave Corner"):
    t = signup(client, email, "business")
    client.post("/api/business/profile", headers=auth(t), json={"brandName": name, "industry": "Cafe", "location": "Baner"})
    return t


def request(client, bt, profile, **extra):
    body = {"receiverId": profile["id"], "receiverType": "creator", "campaignType": "paid", "deliverables": "1 reel", "budget": 10000, **extra}
    r = client.post("/api/campaigns/", headers=auth(bt), json=body)
    assert r.status_code == 201, r.text
    return r.json()


def accept(client, ct, cid, consent):
    q = "" if consent is None else f"&revealConsent={str(consent).lower()}"
    assert client.patch(f"/api/campaigns/{cid}/respond?action=accept{q}", headers=auth(ct)).status_code == 200


def pay(client, bt, cid):
    order = client.post(f"/api/payments/campaigns/{cid}/order", headers=auth(bt)).json()
    settled = client.post(f"/api/payments/simulated/{order['orderId']}/settle", headers=auth(bt)).json()
    r = client.post(f"/api/payments/campaigns/{cid}/verify", headers=auth(bt), json=settled)
    assert r.status_code == 200, r.text
    return r.json()


def state(client, token, cid):
    return client.get(f"/api/reveal/campaigns/{cid}", headers=auth(token)).json()["state"]


def assert_no_identity(text: str):
    for secret in (REAL_NAME, "Asha", IG, EMAIL, "instagram.com/"):
        assert secret not in text, f"{secret!r} leaked"


# ---------- Naming engine ----------

def test_generation_is_creative_deterministic_and_clean():
    a = naming.candidates(["fantasy", "beauty"], ["dreamy"])
    assert a == naming.candidates(["fantasy", "beauty"], ["dreamy"])
    assert a[:5] != naming.candidates(["fantasy", "beauty"], ["dreamy"], round_no=1)[:5]
    for name in a + naming.candidates(["motorsport", "football"], ["bold", "edgy"]):
        assert name.isalpha() and 5 <= len(name) <= 11  # no digits, no creator123
        assert naming.problem_with(name) is None
        assert not any(t in name.lower() for t in ("disney", "ferrari", "messi", "nike"))
    # Interests flavour the names.
    assert any(n.lower().startswith(("glow", "blush", "luma", "dewy", "lumi", "fae", "pixie")) for n in a[:10])


def test_problem_with_rejects_numbers_brands_business_names_and_own_instagram():
    assert naming.problem_with("creator123")
    assert naming.problem_with("Disneyzest")
    assert naming.problem_with("Zestcafe")
    assert naming.problem_with("Zestella", instagram_handle="@zest.ella_") is not None
    assert naming.problem_with("Zestella", instagram_handle="asha.eats") is None


def test_suggestions_endpoint_gives_five_available_names_and_regenerates(client):
    ct, _ = creator(client, orange=None)
    first = client.post("/api/dna/suggestions", headers=auth(ct), json={**CHOICES, "round": 0}).json()["suggestions"]
    second = client.post("/api/dna/suggestions", headers=auth(ct), json={**CHOICES, "round": 1}).json()["suggestions"]
    assert len(first) == 5 and len(set(first)) == 5 and first != second
    # Too many choices are refused.
    bad = client.post("/api/dna/suggestions", headers=auth(ct), json={"interests": ["food", "travel", "music", "art"], "personality": ["bold"]})
    assert bad.status_code == 422 or bad.status_code == 400


def test_taken_names_are_skipped_in_suggestions(client):
    ct, _ = creator(client, orange=None)
    first = client.post("/api/dna/suggestions", headers=auth(ct), json=CHOICES).json()["suggestions"]
    other, _ = creator(client, email="b@x.com", name="Bina Rao", ig="bina.r", orange=first[0])
    again = client.post("/api/dna/suggestions", headers=auth(ct), json=CHOICES).json()["suggestions"]
    assert first[0] not in again and len(again) == 5


# ---------- Uniqueness ----------

def test_usernames_are_unique_case_insensitively_across_creators_and_brands(client):
    creator(client)
    t2, _ = creator(client, email="b@x.com", name="Bina Rao", ig="bina.r", orange=None)
    for attempt in ("Zestella", "ZESTELLA", "zestella"):
        r = client.post("/api/dna/claim", headers=auth(t2), json={"username": attempt, **CHOICES})
        assert r.status_code == 409, r.text
    assert client.get("/api/dna/availability?username=zEsTeLlA", headers=auth(t2)).json()["available"] is False
    # Brands share the same namespace.
    bt = brand(client)
    assert client.post("/api/dna/claim", headers=auth(bt), json={"username": "ZestElla", **CHOICES}).status_code == 409
    assert client.post("/api/dna/claim", headers=auth(t2), json={"username": "Thirdwavecorner", **CHOICES}).status_code in (400, 409)


def test_instagram_username_can_never_be_the_orange_name(client):
    ct, _ = creator(client, ig="pulpina", orange=None)
    r = client.post("/api/dna/claim", headers=auth(ct), json={"username": "Pulpina", **CHOICES})
    assert r.status_code == 400 and "Instagram" in r.json()["detail"]
    # Nor can someone else take another creator's Instagram username.
    t2, _ = creator(client, email="b@x.com", name="Bina Rao", ig="bina.r", orange=None)
    assert client.post("/api/dna/claim", headers=auth(t2), json={"username": "Pulpina", **CHOICES}).status_code == 409
    # And suggestions never contain the handle.
    names = client.post("/api/dna/suggestions", headers=auth(ct), json=CHOICES).json()["suggestions"]
    assert all(n.lower() != "pulpina" for n in names)


def test_username_change_policy_keeps_internal_id_and_reserves_old_name(client):
    ct, p = creator(client)
    me = client.get("/api/auth/me", headers=auth(ct)).json()
    first = client.post("/api/dna/claim", headers=auth(ct), json={"username": "Peelbie", **CHOICES})
    assert first.status_code == 200 and first.json()["identity"]["username"] == "Peelbie"
    second = client.post("/api/dna/claim", headers=auth(ct), json={"username": "Tangsy", **CHOICES})
    assert second.status_code == 429  # one change per 30 days
    assert client.get("/api/auth/me", headers=auth(ct)).json()["id"] == me["id"]  # immutable internal id
    t2, _ = creator(client, email="b@x.com", name="Bina Rao", ig="bina.r", orange=None)
    assert client.post("/api/dna/claim", headers=auth(t2), json={"username": "Zestella", **CHOICES}).status_code == 409


def test_traits_and_visibility_can_be_edited(client):
    ct, _ = creator(client)
    r = client.patch("/api/dna/me", headers=auth(ct), json={"interests": ["music"], "personality": ["bold", "edgy"]}).json()
    assert r["identity"]["interests"] == ["music"] and r["identity"]["username"] == "Zestella"
    v = client.put("/api/dna/visibility", headers=auth(ct), json={"showInstagram": False}).json()
    assert v["identity"]["visibility"] == {"showRealName": True, "showInstagram": False, "showProfilePhoto": True}


# ---------- Anonymous profiles ----------

def test_brand_facing_responses_never_carry_identity_before_reveal(client):
    ct, p = creator(client)
    bt = brand(client)
    listing = client.get("/api/marketplace/creators", headers=auth(bt))
    assert listing.json()[0]["orangeUsername"] == "Zestella" and listing.json()[0]["followersCount"] == 17000
    profile = client.get(f"/api/marketplace/creators/{p['id']}", headers=auth(bt))
    assert profile.json()["name"] == "Zestella" and profile.json()["instagramUsername"] is None
    kit = client.get(f"/api/marketplace/creators/{p['id']}/media-kit", headers=auth(bt))
    camp = request(client, bt, p)
    detail = client.get(f"/api/campaigns/{camp['id']}", headers=auth(bt))
    assert detail.json()["receiverName"] == "Zestella"
    for r in (listing, profile, kit, detail, client.get("/api/campaigns/outgoing", headers=auth(bt))):
        assert r.status_code == 200
        assert_no_identity(r.text)
    # Coupon codes use the Orange name too.
    accept(client, ct, camp["id"], True)
    code = client.get(f"/api/campaigns/{camp['id']}/tracking", headers=auth(bt)).json()["couponCode"]
    assert code.startswith("ZESTEL-")


def test_search_filters_by_audience_and_performance(client):
    creator(client)
    bt = brand(client)
    assert len(client.get("/api/marketplace/creators?minFollowers=10000&location=pune", headers=auth(bt)).json()) == 1
    assert client.get("/api/marketplace/creators?minFollowers=20000", headers=auth(bt)).json() == []


# ---------- Reveal workflow ----------

def test_reveal_needs_verified_payment_and_consent(client):
    ct, p = creator(client)
    bt = brand(client)
    camp = request(client, bt, p)
    cid = camp["id"]
    assert state(client, bt, cid) == "ANONYMOUS"
    assert client.get(f"/api/reveal/campaigns/{cid}/identity", headers=auth(bt)).status_code == 403

    accept(client, ct, cid, True)
    assert state(client, bt, cid) == "PAYMENT_PENDING"
    # An order alone, or a forged "success", unlocks nothing.
    order = client.post(f"/api/payments/campaigns/{cid}/order", headers=auth(bt)).json()
    forged = client.post(f"/api/payments/campaigns/{cid}/verify", headers=auth(bt), json={"razorpay_order_id": order["orderId"], "razorpay_payment_id": "sim_pay_x", "razorpay_signature": "nope"})
    assert forged.status_code == 400
    assert client.get(f"/api/reveal/campaigns/{cid}/identity", headers=auth(bt)).status_code == 403

    settled = client.post(f"/api/payments/simulated/{order['orderId']}/settle", headers=auth(bt)).json()
    paid = client.post(f"/api/payments/campaigns/{cid}/verify", headers=auth(bt), json=settled).json()
    assert paid["identityUnlocked"] is True and paid["revealState"] == "UNLOCKED"
    ident = client.get(f"/api/reveal/campaigns/{cid}/identity", headers=auth(bt)).json()["identity"]
    assert ident["realName"] == REAL_NAME and ident["instagramUsername"] == IG and ident["orangeUsername"] == "Zestella"
    # Even after the reveal, the public profile and media kit stay anonymous.
    assert_no_identity(client.get(f"/api/marketplace/creators/{p['id']}", headers=auth(bt)).text)
    assert_no_identity(client.get(f"/api/marketplace/creators/{p['id']}/media-kit", headers=auth(bt)).text)

    # Audit log records the unlock and the view; the creator sees who accessed their identity.
    events = db_call(client, server.db.identity_reveal_audit.find({"campaignId": cid}, {"_id": 0}).to_list, None)
    assert [e["event"] for e in events if e["event"] != "identity_access_denied"] == ["request_accepted", "payment_verified", "identity_viewed"]
    assert sum(e["event"] == "identity_access_denied" for e in events) == 2  # the blocked attempts are logged too
    log = client.get("/api/reveal/access-log", headers=auth(ct)).json()["items"]
    assert {e["brand"] for e in log} == {"Third Wave Corner"} and any(e["event"] == "identity_viewed" for e in log)


def test_consent_after_payment_then_approve(client):
    ct, p = creator(client)
    bt = brand(client)
    cid = request(client, bt, p)["id"]
    accept(client, ct, cid, None)  # accepted, reveal not agreed yet
    assert pay(client, bt, cid)["revealState"] == "CREATOR_CONSENT_PENDING"
    assert client.get(f"/api/reveal/campaigns/{cid}/identity", headers=auth(bt)).status_code == 403
    req = client.get("/api/reveal/requests", headers=auth(ct)).json()["items"][0]
    assert req["needsYourAnswer"] and req["declineRefunds"] and req["counterpart"] == "Brand"
    # Only the creator answers.
    assert client.post(f"/api/reveal/campaigns/{cid}/decision", headers=auth(bt), json={"decision": "approve"}).status_code == 403
    ok = client.post(f"/api/reveal/campaigns/{cid}/decision", headers=auth(ct), json={"decision": "approve"}).json()
    assert ok["state"] == "UNLOCKED"
    assert client.get(f"/api/reveal/campaigns/{cid}/identity", headers=auth(bt)).status_code == 200


def test_decline_after_payment_refunds_and_is_idempotent(client):
    ct, p = creator(client)
    bt = brand(client)
    cid = request(client, bt, p)["id"]
    accept(client, ct, cid, None)
    pay(client, bt, cid)
    r = client.post(f"/api/reveal/campaigns/{cid}/decision", headers=auth(ct), json={"decision": "decline"}).json()
    assert r["state"] == "REFUNDED" and r["refundAmount"] == 10000
    again = client.post(f"/api/reveal/campaigns/{cid}/decision", headers=auth(ct), json={"decision": "decline"})
    assert again.status_code == 200 and again.json()["state"] == "REFUNDED"
    assert client.post(f"/api/reveal/campaigns/{cid}/decision", headers=auth(ct), json={"decision": "approve"}).status_code == 409
    c = client.get(f"/api/campaigns/{cid}", headers=auth(bt)).json()
    assert c["status"] == "cancelled" and c["paymentStatus"] == "refunded" and c["identityUnlocked"] is False
    refunds = db_call(client, server.db.ledger_entries.find({"campaignId": cid, "type": "refund"}, {"_id": 0}).to_list, None)
    assert len(refunds) == 1 and refunds[0]["amount"] == 10000
    assert client.get(f"/api/reveal/campaigns/{cid}/identity", headers=auth(bt)).status_code == 403


def test_decline_before_payment_cancels_without_money(client):
    ct, p = creator(client)
    bt = brand(client)
    cid = request(client, bt, p)["id"]
    accept(client, ct, cid, None)
    r = client.post(f"/api/reveal/campaigns/{cid}/decision", headers=auth(ct), json={"decision": "decline"}).json()
    assert r["state"] == "DECLINED"
    assert client.post(f"/api/payments/campaigns/{cid}/order", headers=auth(bt)).status_code == 400


def test_decline_after_work_started_keeps_collaboration_anonymous(client):
    ct, p = creator(client)
    bt = brand(client)
    cid = request(client, bt, p)["id"]
    accept(client, ct, cid, None)
    pay(client, bt, cid)
    client.post(f"/api/campaigns/{cid}/submit-link?contentLink=https://www.instagram.com/reel/abc", headers=auth(ct))
    r = client.post(f"/api/reveal/campaigns/{cid}/decision", headers=auth(ct), json={"decision": "decline"}).json()
    assert r["state"] == "DECLINED" and r["refundAmount"] is None
    assert client.get(f"/api/campaigns/{cid}", headers=auth(bt)).json()["status"] == "link_submitted"


def test_reveal_is_scoped_to_the_paying_brand(client):
    ct, p = creator(client)
    bt = brand(client)
    other = brand(client, email="gym@x.com", name="Iron Den")
    cid = request(client, bt, p)["id"]
    accept(client, ct, cid, True)
    pay(client, bt, cid)
    # The other brand can't read this collaboration or its reveal, and still sees the creator anonymously.
    assert client.get(f"/api/reveal/campaigns/{cid}/identity", headers=auth(other)).status_code == 404
    assert client.get(f"/api/reveal/campaigns/{cid}", headers=auth(other)).status_code == 404
    seen = client.get(f"/api/marketplace/creators/{p['id']}", headers=auth(other))
    assert_no_identity(seen.text)
    # The creator can't use the brand-only endpoint either.
    assert client.get(f"/api/reveal/campaigns/{cid}/identity", headers=auth(ct)).status_code == 403
    assert client.get(f"/api/reveal/campaigns/{cid}/identity").status_code in (401, 403)


def test_visibility_settings_limit_what_is_revealed(client):
    ct, p = creator(client)
    client.put("/api/dna/visibility", headers=auth(ct), json={"showInstagram": False})
    bt = brand(client)
    cid = request(client, bt, p)["id"]
    accept(client, ct, cid, True)
    pay(client, bt, cid)
    body = client.get(f"/api/reveal/campaigns/{cid}/identity", headers=auth(bt)).json()
    assert body["identity"]["instagramUsername"] is None and body["identity"]["realName"] == REAL_NAME
    assert "instagramUsername" in body["hidden"]
    assert client.get(f"/api/marketplace/creators/{p['id']}", headers=auth(bt)).json()["instagramUsername"] is None


def test_state_machine_rejects_invalid_transitions():
    assert reveal.can_transition("ANONYMOUS", "PAYMENT_PENDING")
    assert not reveal.can_transition("ANONYMOUS", "UNLOCKED")
    assert not reveal.can_transition("PAYMENT_PENDING", "REFUNDED")
    assert not reveal.can_transition("DECLINED", "UNLOCKED")
    assert not reveal.can_transition("REFUNDED", "UNLOCKED")
    for s in reveal.FINAL:
        assert reveal.TRANSITIONS[s] == set()
    # Older collaborations were unlocked by payment alone; without recorded consent they are not a reveal.
    assert reveal.derive_state({"identityUnlocked": True, "paymentStatus": "paid", "status": "completed"}) == "CREATOR_CONSENT_PENDING"
    assert reveal.derive_state({"identityUnlocked": True, "revealConsent": "granted"}) == "UNLOCKED"
    assert reveal.derive_state({"status": "accepted"}) == "PAYMENT_PENDING"


# ---------- Webhooks ----------

def _webhook(client, secret, payload):
    body = json.dumps(payload).encode()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post("/api/payments/razorpay/webhook", content=body, headers={"X-Razorpay-Signature": sig, "Content-Type": "application/json"})


def test_duplicate_payment_webhooks_unlock_once_and_refund_webhook_completes(client, monkeypatch):
    ct, p = creator(client)
    bt = brand(client)
    cid = request(client, bt, p)["id"]
    accept(client, ct, cid, None)
    secret = "whsec_test"
    monkeypatch.setattr(server, "RAZORPAY_WEBHOOK_SECRET", secret)
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_dummy")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "dummy")

    def fake(method, path, **kw):
        if path == "/orders":
            return {"id": "order_1", "amount": kw["json"]["amount"]}
        if path == "/payments/pay_1/refund":
            return {"id": "rfnd_1", "status": "pending"}
        raise AssertionError(path)
    monkeypatch.setattr(RazorpayProvider, "_request", lambda self, method, path, **kw: fake(method, path, **kw))
    assert client.post(f"/api/payments/campaigns/{cid}/order", headers=auth(bt)).status_code == 200

    captured = {"event": "payment.captured", "payload": {"payment": {"entity": {"id": "pay_1", "order_id": "order_1", "status": "captured", "amount": 1000000}}}}
    for _ in range(3):
        assert _webhook(client, secret, captured).status_code == 200
    assert state(client, bt, cid) == "CREATOR_CONSENT_PENDING"
    events = db_call(client, server.db.identity_reveal_audit.find({"campaignId": cid, "event": "payment_verified"}, {"_id": 0}).to_list, None)
    funded = db_call(client, server.db.ledger_entries.find({"campaignId": cid, "type": "funded"}, {"_id": 0}).to_list, None)
    assert len(events) == 1 and len(funded) == 1

    # A bad signature is refused outright.
    bad = client.post("/api/payments/razorpay/webhook", content=json.dumps(captured).encode(), headers={"X-Razorpay-Signature": "x"})
    assert bad.status_code == 400

    # Declining asks Razorpay for a refund; it stays pending until the refund webhook confirms it.
    r = client.post(f"/api/reveal/campaigns/{cid}/decision", headers=auth(ct), json={"decision": "decline"}).json()
    assert r["state"] == "REFUND_PENDING"
    processed = {"event": "refund.processed", "payload": {"refund": {"entity": {"id": "rfnd_1", "payment_id": "pay_1"}}}}
    for _ in range(2):
        assert _webhook(client, secret, processed).status_code == 200
    assert state(client, bt, cid) == "REFUNDED"
    done = db_call(client, server.db.identity_reveal_audit.find({"campaignId": cid, "event": "refund_processed"}, {"_id": 0}).to_list, None)
    assert len(done) == 1


def test_refund_failure_stays_pending_for_retry(client, monkeypatch):
    ct, p = creator(client)
    bt = brand(client)
    cid = request(client, bt, p)["id"]
    accept(client, ct, cid, None)
    pay(client, bt, cid)
    from orange.payments.simulated import SimulatedProvider
    real_refund, down = SimulatedProvider.refund, {"yes": True}

    async def flaky(self, *a, **k):
        if down["yes"]:
            raise RuntimeError("provider down")
        return await real_refund(self, *a, **k)
    monkeypatch.setattr(SimulatedProvider, "refund", flaky)
    r = client.post(f"/api/reveal/campaigns/{cid}/decision", headers=auth(ct), json={"decision": "decline"}).json()
    assert r["state"] == "REFUND_PENDING"
    down["yes"] = False
    admin = signup(client, "ops@x.com", "business")
    db_call(client, server.db.users.update_one, {"email": "ops@x.com"}, {"$set": {"isAdmin": True}})
    assert client.post(f"/api/reveal/campaigns/{cid}/retry-refund", headers=auth(bt)).status_code == 403
    retry = client.post(f"/api/reveal/campaigns/{cid}/retry-refund", headers=auth(admin)).json()
    assert retry["state"] == "REFUNDED"


def test_sensitive_endpoints_are_rate_limited(client):
    ct, _ = creator(client, orange=None)
    codes = [client.get("/api/dna/availability?username=Zestora", headers=auth(ct)).status_code for _ in range(65)]
    assert codes[0] == 200 and codes[-1] == 429


def test_profile_stays_anonymous_for_admins_and_after_an_older_paid_collaboration(client):
    """The bug Shreya saw: a creator who had a paid collaboration before Orange DNA showed their real
    name and Instagram on the profile page to that brand, before any new payment."""
    ct, p = creator(client)
    bt = brand(client)
    brand_uid = db_call(client, server.db.users.find_one, {"email": "cafe@x.com"})["id"]
    # An old collaboration from before Orange DNA: paid, completed, unlocked, no consent recorded.
    db_call(client, server.db.campaigns.insert_one, {"id": "old1", "senderUserId": brand_uid, "senderType": "business", "receiverUserId": p["userId"],
            "receiverType": "creator", "senderName": "Third Wave Corner", "receiverName": REAL_NAME, "status": "completed", "paymentStatus": "paid",
            "identityUnlocked": True, "campaignType": "paid", "createdAt": "2026-11-01T00:00:00+00:00"})
    assert_no_identity(client.get(f"/api/marketplace/creators/{p['id']}", headers=auth(bt)).text)
    assert_no_identity(client.get(f"/api/marketplace/creators/{p['id']}/media-kit", headers=auth(bt)).text)
    db_call(client, server.db.users.update_one, {"id": brand_uid}, {"$set": {"isAdmin": True}})
    assert_no_identity(client.get(f"/api/marketplace/creators/{p['id']}", headers=auth(bt)).text)
    # The owner still sees everything.
    assert client.get(f"/api/marketplace/creators/{p['id']}", headers=auth(ct)).json()["name"] == REAL_NAME


def test_startup_migration_relocks_collaborations_unlocked_without_consent(client):
    ct, p = creator(client)
    bt = brand(client)
    paid, req = request(client, bt, p)["id"], request(client, bt, p)["id"]
    # Make them look like collaborations from before Orange DNA.
    legacy = {"$unset": {"revealState": "", "revealConsent": ""}}
    db_call(client, server.db.campaigns.update_one, {"id": paid}, {**legacy, "$set": {"status": "completed", "paymentStatus": "paid", "identityUnlocked": True}})
    db_call(client, server.db.campaigns.update_one, {"id": req}, legacy)
    assert db_call(client, reveal.migrate_legacy, server.db) == 2
    assert db_call(client, reveal.migrate_legacy, server.db) == 0  # safe to run again
    old = db_call(client, server.db.campaigns.find_one, {"id": paid})
    assert old["revealState"] == "CREATOR_CONSENT_PENDING" and old["identityUnlocked"] is False and old["legacyIdentityUnlocked"] is True
    assert db_call(client, server.db.campaigns.find_one, {"id": req})["revealState"] == "ANONYMOUS"
    # The brand no longer sees the real name on that collaboration until the creator agrees.
    assert_no_identity(client.get(f"/api/campaigns/{paid}", headers=auth(bt)).text)
    assert client.get(f"/api/reveal/campaigns/{paid}/identity", headers=auth(bt)).status_code == 403
    # The creator can approve it; finished work is never refunded.
    ok = client.post(f"/api/reveal/campaigns/{paid}/decision", headers=auth(ct), json={"decision": "approve"}).json()
    assert ok["state"] == "UNLOCKED"
    assert client.get(f"/api/reveal/campaigns/{paid}/identity", headers=auth(bt)).json()["identity"]["realName"] == REAL_NAME
