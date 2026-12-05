"""Revision rounds: 2 free rounds, then the brand pays the creator for each extra round, and fewer rounds lift the TrustScore."""
import os

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "orange_test")
os.environ.setdefault("JWT_SECRET", "ci-test-secret")

import server
from orange import revisions
from test_deal_terms import auth, client, pay, people, request  # noqa: F401  (client is a fixture)

FEEDBACK = "Please show the cold brew in the first 3 seconds."


def submit(client, ct, camp_id, n=0):
    r = client.post(f"/api/campaigns/{camp_id}/submit-link?contentLink=https://instagram.com/reel/v{n}", headers=auth(ct))
    assert r.status_code == 200, r.text


def ask(client, bt, camp_id, feedback=FEEDBACK):
    return client.post(f"/api/campaigns/{camp_id}/request-revision", headers=auth(bt), json={"feedback": feedback})


def pay_round(client, bt, camp_id, feedback=FEEDBACK):
    order = client.post(f"/api/payments/campaigns/{camp_id}/revision-order", headers=auth(bt), json={"feedback": feedback})
    assert order.status_code == 200, order.text
    settled = client.post(f"/api/payments/simulated/{order.json()['orderId']}/settle", headers=auth(bt)).json()
    r = client.post(f"/api/payments/campaigns/{camp_id}/verify", headers=auth(bt), json=settled)
    assert r.status_code == 200, r.text
    return order.json(), r.json()


def get(client, token, camp_id):
    return client.get(f"/api/campaigns/{camp_id}", headers=auth(token)).json()


def test_fee_rule():
    assert revisions.fee_for({"campaignType": "paid", "budget": 10000}) == 1000
    assert revisions.fee_for({"campaignType": "paid", "budget": 1200}) == 250  # minimum
    assert revisions.fee_for({"campaignType": "paid", "budget": 3333}) == 350  # nearest Rs 50
    assert revisions.fee_for({"campaignType": "barter_product", "productValue": 4000}) == 400
    assert [revisions.round_score(n) for n in range(5)] == [1.0, 0.75, 0.5, 0.0, 0.0]


def test_two_free_rounds_then_paid_rounds(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator, budget=10000).json()
    assert c["revisionPolicy"]["fee"] == 1000 and c["revisionPolicy"]["freeLeft"] == 2 and c["revisions"] == []
    pay(client, ct, bt, c["id"])

    # Only while content is waiting for review.
    assert ask(client, bt, c["id"]).status_code == 400
    submit(client, ct, c["id"], 0)
    # The creator can't ask for changes; the feedback must say something.
    assert ask(client, ct, c["id"]).status_code == 403
    assert ask(client, bt, c["id"], "redo").status_code == 422

    r = ask(client, bt, c["id"])
    assert r.status_code == 200 and r.json()["round"] == 1 and "1 free round left" in r.json()["message"]
    seen = get(client, ct, c["id"])
    assert seen["status"] == "revision_requested" and seen["revisions"][0]["feedback"] == FEEDBACK
    assert seen["revisions"][0]["previousLink"].endswith("/v0")
    # The brand can't approve while the creator is reworking it.
    assert client.post(f"/api/campaigns/{c['id']}/verify-link", headers=auth(bt)).status_code == 400

    submit(client, ct, c["id"], 1)
    seen = get(client, bt, c["id"])
    assert seen["status"] == "link_submitted" and seen["revisions"][0]["resubmittedLink"].endswith("/v1")
    assert ask(client, bt, c["id"]).json()["message"] == "Sent to the creator. That was your last free round."
    submit(client, ct, c["id"], 2)

    # Round 3 must be paid for.
    r = ask(client, bt, c["id"])
    assert r.status_code == 402 and "Rs 1,000" in r.json()["detail"]
    assert get(client, bt, c["id"])["revisionPolicy"]["nextIsPaid"] is True
    order, verified = pay_round(client, bt, c["id"])
    assert order["amount"] == 100000 and order["round"] == 3
    assert verified["paid"] is True and verified["round"] == 3 and "simulated" in verified["message"]
    seen = get(client, ct, c["id"])
    rv = seen["revisions"][2]
    assert seen["status"] == "revision_requested" and rv["paid"] and rv["fee"] == 1000 and rv["creatorAmount"] == 900 and rv["commission"] == 100
    assert seen["revisionPolicy"]["paidTotal"] == 1000
    # A free round can't be taken once the free ones are gone, and paid orders can't be made for free rounds.
    submit(client, ct, c["id"], 3)

    # Approve, complete: the creator gets the fee plus 90% of the round fee.
    assert client.post(f"/api/campaigns/{c['id']}/verify-link", headers=auth(bt)).status_code == 200
    done = client.post(f"/api/campaigns/{c['id']}/complete", headers=auth(bt)).json()
    assert done["payoutAmount"] == 9000 and done["revisionPayout"] == 900
    assert get(client, ct, c["id"])["revisions"][2]["payoutStatus"] == "released"

    creator_ledger = [(e["type"], e["amount"]) for e in client.get("/api/payments/ledger", headers=auth(ct)).json()]
    assert ("payout_released", 900) in creator_ledger and ("commission", 100) in creator_ledger
    brand_ledger = [(e["type"], e["amount"], e["direction"]) for e in client.get("/api/payments/ledger", headers=auth(bt)).json()]
    assert ("funded", 1000, "out") in brand_ledger and ("funded", 10000, "out") in brand_ledger


def test_free_round_cannot_be_paid_and_rounds_are_capped(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator, budget=2000).json()
    pay(client, ct, bt, c["id"])
    submit(client, ct, c["id"])
    r = client.post(f"/api/payments/campaigns/{c['id']}/revision-order", headers=auth(bt), json={"feedback": FEEDBACK})
    assert r.status_code == 400
    for n in range(2):
        assert ask(client, bt, c["id"]).status_code == 200
        submit(client, ct, c["id"], n + 1)
    for n in range(3):
        _, v = pay_round(client, bt, c["id"])
        assert v["round"] == 3 + n
        submit(client, ct, c["id"], n + 10)
    assert get(client, bt, c["id"])["revisionPolicy"]["canRequest"] is False
    r = client.post(f"/api/payments/campaigns/{c['id']}/revision-order", headers=auth(bt), json={"feedback": FEEDBACK})
    assert r.status_code == 400 and "all 5" in r.json()["detail"]


def test_paid_round_refunded_if_content_was_approved_meanwhile(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator, budget=5000).json()
    pay(client, ct, bt, c["id"])
    submit(client, ct, c["id"])
    for n in range(2):
        ask(client, bt, c["id"])
        submit(client, ct, c["id"], n + 1)
    order = client.post(f"/api/payments/campaigns/{c['id']}/revision-order", headers=auth(bt), json={"feedback": FEEDBACK}).json()
    # Approved in another tab before the payment went through.
    assert client.post(f"/api/campaigns/{c['id']}/verify-link", headers=auth(bt)).status_code == 200
    settled = client.post(f"/api/payments/simulated/{order['orderId']}/settle", headers=auth(bt)).json()
    v = client.post(f"/api/payments/campaigns/{c['id']}/verify", headers=auth(bt), json=settled).json()
    assert v["refunded"] is True
    seen = get(client, bt, c["id"])
    assert seen["status"] == "link_verified" and len(seen["revisions"]) == 2


def test_barter_rounds(client):
    ct, bt, creator = people(client)
    c = client.post("/api/campaigns/", headers=auth(bt), json={"receiverId": creator["id"], "receiverType": "creator", "campaignType": "barter_service",
                                                              "deliverables": "1 reel", "productValue": 3000, "barterDetails": "Dinner for two"}).json()
    assert c["revisionPolicy"]["fee"] == 300
    pay(client, ct, bt, c["id"])
    submit(client, ct, c["id"])
    assert ask(client, bt, c["id"]).status_code == 200


async def _seed_completed(rounds_list, creator_uid, brand_uid):
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    for i, n in enumerate(rounds_list):
        doc = {"id": f"done{i}", "status": "completed", "campaignType": "paid", "senderUserId": brand_uid, "senderType": "business",
               "receiverUserId": creator_uid, "receiverType": "creator", "paymentStatus": "paid", "statusHistory": [{"status": "paid", "at": now}, {"status": "link_submitted", "at": now}],
               "revisions": [{"round": r + 1} for r in range(n)]}
        await server.db.campaigns.insert_one(doc)
    # One older collaboration from before revision rounds existed: not counted.
    await server.db.campaigns.insert_one({"id": "old", "status": "completed", "campaignType": "paid", "senderUserId": brand_uid, "senderType": "business",
                                          "receiverUserId": creator_uid, "receiverType": "creator", "paymentStatus": "paid", "statusHistory": []})


def test_trustscore_rewards_fewer_rounds(client):
    from orange.trust import creator_trust
    ct, bt, creator = people(client)
    me_c = client.get("/api/auth/me", headers=auth(ct)).json()["id"]
    me_b = client.get("/api/auth/me", headers=auth(bt)).json()["id"]
    client.portal.call(_seed_completed, [0, 1, 2, 4], me_c, me_b)
    t = client.portal.call(creator_trust, server.db, me_c)
    f = {x["factor"]: x for x in t["factors"]}["revisions"]
    assert f["weight"] == 15
    assert f["value"] == (1 + 0.75 + 0.5 + 0) / 4
    assert f["detail"] == "3 of 4 approved within 2 rounds, 1.8 rounds on average"
