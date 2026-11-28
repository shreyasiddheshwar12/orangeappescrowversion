"""Pay per redeemed offer: the pool is held in escrow, counter redemptions earn the creator a fixed amount, the rest goes back."""
import os
import time

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "orange_test")
os.environ.setdefault("JWT_SECRET", "ci-test-secret")

from datetime import datetime, timedelta, timezone

import pytest

import server
from test_deal_terms import auth, client, pay, people, request  # noqa: F401  (client is a fixture)


def deliver(client, ct, bt, camp_id):
    client.post(f"/api/campaigns/{camp_id}/submit-link?contentLink=https://instagram.com/reel/y", headers=auth(ct))
    assert client.post(f"/api/campaigns/{camp_id}/verify-link", headers=auth(bt)).status_code == 200


def redeem(client, bt, camp_id, times):
    code = client.get(f"/api/campaigns/{camp_id}/tracking", headers=auth(bt)).json()["couponCode"]
    for _ in range(times):
        assert client.post("/api/tracking/redeem", headers=auth(bt), json={"code": code, "amount": 300}).status_code == 200


def ledger(client, token):
    return [(e["type"], e["amount"], e["direction"]) for e in client.get("/api/payments/ledger", headers=auth(token)).json()]


def test_pool_is_held_and_settled_against_redemptions(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator, budget=3000, perRedemption=50, redemptionCap=40).json()
    assert c["bonusPool"] == 2000 and c["escrowAmount"] == 5000
    # Commission and the creator's flat payout are on the fee only; the bonus is settled later.
    assert c["platformCommission"] == 300 and c["creatorPayout"] == 2700
    order = pay(client, ct, bt, c["id"])
    assert order["amount"] == 500000

    deliver(client, ct, bt, c["id"])
    redeem(client, bt, c["id"], 12)
    # Nothing to settle before completion.
    assert client.post(f"/api/campaigns/{c['id']}/bonus/settle", headers=auth(bt)).status_code == 400
    done = client.post(f"/api/campaigns/{c['id']}/complete", headers=auth(bt)).json()
    assert done["payoutAmount"] == 2700

    live = client.get(f"/api/campaigns/{c['id']}/bonus", headers=auth(ct)).json()
    assert live["status"] == "counting" and live["redemptions"] == 12 and live["earned"] == 600 and live["windowOver"] is False
    # The creator waits for the window; the business can settle sooner.
    assert client.post(f"/api/campaigns/{c['id']}/bonus/settle", headers=auth(ct)).status_code == 400
    s = client.post(f"/api/campaigns/{c['id']}/bonus/settle", headers=auth(bt)).json()
    assert s["counted"] == 12 and s["earned"] == 600 and s["commission"] == 60 and s["creatorAmount"] == 540 and s["refund"] == 1400 and s["payoutReleased"]
    assert client.post(f"/api/campaigns/{c['id']}/bonus/settle", headers=auth(bt)).status_code == 400

    seen = client.get(f"/api/campaigns/{c['id']}", headers=auth(ct)).json()
    assert seen["bonusStatus"] == "settled" and seen["bonusRedemptions"] == 12 and seen["bonusCreatorAmount"] == 540 and seen["bonusRefund"] == 1400
    # Later redemptions don't change a settled bonus.
    redeem(client, bt, c["id"], 3)
    assert client.get(f"/api/campaigns/{c['id']}/bonus", headers=auth(bt)).json()["counted"] == 12

    creator_ledger = ledger(client, ct)
    assert ("payout_released", 540, "in") in creator_ledger and ("commission", 60, "out") in creator_ledger and ("payout_released", 2700, "in") in creator_ledger
    assert ("refund", 1400, "in") in ledger(client, bt)


def test_cap_limits_the_bonus(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator, budget=1000, perRedemption=100, redemptionCap=5).json()
    pay(client, ct, bt, c["id"])
    deliver(client, ct, bt, c["id"])
    redeem(client, bt, c["id"], 8)
    client.post(f"/api/campaigns/{c['id']}/complete", headers=auth(bt))
    s = client.post(f"/api/campaigns/{c['id']}/bonus/settle", headers=auth(bt)).json()
    assert s["redemptions"] == 8 and s["counted"] == 5 and s["earned"] == 500 and s["refund"] == 0


def test_window_closes_and_creator_can_claim(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator, budget=1000, perRedemption=40, redemptionCap=10).json()
    pay(client, ct, bt, c["id"])
    deliver(client, ct, bt, c["id"])
    ends = datetime.fromisoformat(client.get(f"/api/campaigns/{c['id']}", headers=auth(bt)).json()["bonusWindowEndsAt"])
    assert abs(ends - (datetime.now(timezone.utc) + timedelta(days=30))) < timedelta(minutes=1)
    redeem(client, bt, c["id"], 4)
    client.post(f"/api/campaigns/{c['id']}/complete", headers=auth(bt))
    # Move the window into the past, then add a late redemption that must not count.
    time.sleep(0.01)
    past = datetime.now(timezone.utc).isoformat()
    client.portal.call(server.db.campaigns.update_one, {"id": c["id"]}, {"$set": {"bonusWindowEndsAt": past}})
    time.sleep(0.01)
    redeem(client, bt, c["id"], 2)
    s = client.post(f"/api/campaigns/{c['id']}/bonus/settle", headers=auth(ct))
    assert s.status_code == 200 and s.json()["counted"] == 4 and s.json()["creatorAmount"] == 144 and s.json()["refund"] == 240


def test_no_redemptions_refunds_the_whole_pool(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator, budget=1000, perRedemption=40, redemptionCap=10).json()
    pay(client, ct, bt, c["id"])
    deliver(client, ct, bt, c["id"])
    client.post(f"/api/campaigns/{c['id']}/complete", headers=auth(bt))
    s = client.post(f"/api/campaigns/{c['id']}/bonus/settle", headers=auth(bt)).json()
    assert s["creatorAmount"] == 0 and s["refund"] == 400
    assert not [e for e in ledger(client, ct) if e[1] == 0]


def test_barter_plus_bonus(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator, campaignType="barter_product", productValue=2000, budget=0, perRedemption=30, redemptionCap=20).json()
    assert c["barterFee"] == 200 and c["bonusPool"] == 600 and c["escrowAmount"] == 600
    order = pay(client, ct, bt, c["id"])
    assert order["amount"] == 80000  # barter fee plus the bonus pool
    brand = ledger(client, bt)
    assert ("barter_fee", 200, "out") in brand and ("funded", 600, "out") in brand
    client.post(f"/api/campaigns/{c['id']}/shipping?shippingDetails=Pickup", headers=auth(bt))
    deliver(client, ct, bt, c["id"])
    redeem(client, bt, c["id"], 7)
    client.post(f"/api/campaigns/{c['id']}/complete", headers=auth(bt))
    s = client.post(f"/api/campaigns/{c['id']}/bonus/settle", headers=auth(bt)).json()
    assert s["earned"] == 210 and s["creatorAmount"] == 189 and s["refund"] == 390


@pytest.mark.parametrize("extra,message", [
    ({"perRedemption": 50}, "most redemptions"),
    ({"redemptionCap": 10}, "each redeemed offer"),
    ({"perRedemption": 50, "redemptionCap": 501}, "most redemptions"),
    ({"perRedemption": 50, "redemptionCap": 10, "deliverableFormat": "ugc_only"}, "video only"),
])
def test_bad_redemption_terms_are_refused(client, extra, message):
    ct, bt, creator = people(client)
    r = request(client, bt, creator, **extra)
    assert r.status_code == 400 and message in r.json()["detail"]


def test_only_the_two_sides_see_the_bonus(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator, perRedemption=50, redemptionCap=5).json()
    other = client.post("/api/auth/signup", json={"email": "z@x.com", "password": "secret12", "role": "business"}).json()["access_token"]
    assert client.get(f"/api/campaigns/{c['id']}/bonus", headers=auth(other)).status_code == 403
    plain = request(client, bt, creator).json()
    assert client.get(f"/api/campaigns/{plain['id']}/bonus", headers=auth(bt)).status_code == 400
