"""Usage rights, partnership-ad codes, UGC-only deals, ASCI labels and the 194R barter tracker."""
import os

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "orange_test")
os.environ.setdefault("JWT_SECRET", "ci-test-secret")

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import server
from orange import deal_terms


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["orange_deal_terms"])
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


def people(client):
    ct = signup(client, "asha@x.com", "creator")
    bt = signup(client, "cafe@x.com", "business")
    creator = client.post("/api/creator/profile", headers=auth(ct), json={"name": "Asha Kulkarni", "niches": ["Food"], "location": "Baner", "rates": {"reelPrice": 10000, "ugcPrice": 4000}}).json()
    client.portal.call(server.db.creator_profiles.update_one, {"id": creator["id"]}, {"$set": {"instagramVerified": True, "instagramUsername": "asha.eats"}})
    client.post("/api/business/profile", headers=auth(bt), json={"brandName": "Third Wave Corner", "industry": "Cafe", "location": "Baner"})
    return ct, bt, creator


def request(client, bt, creator, **extra):
    body = {"receiverId": creator["id"], "receiverType": "creator", "campaignType": "paid", "deliverables": "1 reel", "budget": 10000, **extra}
    return client.post("/api/campaigns/", headers=auth(bt), json=body)


def pay(client, ct, bt, camp_id, consent=True):
    assert client.patch(f"/api/campaigns/{camp_id}/respond?action=accept&revealConsent={str(consent).lower()}", headers=auth(ct)).status_code == 200
    order = client.post(f"/api/payments/campaigns/{camp_id}/order", headers=auth(bt)).json()
    settled = client.post(f"/api/payments/simulated/{order['orderId']}/settle", headers=auth(bt)).json()
    assert client.post(f"/api/payments/campaigns/{camp_id}/verify", headers=auth(bt), json=settled).status_code == 200
    return order


def test_usage_rights_are_priced_into_escrow(client):
    ct, bt, creator = people(client)
    expected = {"organic": 10000, "repost": 12500, "paid_ads_30": 13000, "paid_ads_90": 15000}
    for usage, escrow in expected.items():
        c = request(client, bt, creator, usageRights=usage).json()
        assert c["escrowAmount"] == escrow and c["usageRightsFee"] == escrow - 10000
        assert c["platformCommission"] == round(escrow * 0.1, 2) and c["creatorPayout"] == round(escrow * 0.9, 2)
    # Default is the creator's post only, with no extra fee.
    plain = request(client, bt, creator).json()
    assert plain["usageRights"] == "organic" and plain["usageRightsFee"] == 0 and plain["usageRightsLabel"] == "Creator's post only"


def test_ad_rights_end_date_and_partnership_code(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator, usageRights="paid_ads_30", partnershipAd=True).json()
    assert c["partnershipAd"] is True and c["usageRightsDays"] == 30 and c["usageRightsEndsAt"] is None
    # The creator can't add a code before payment, and the brand can't add one at all.
    assert client.post(f"/api/campaigns/{c['id']}/ad-code", headers=auth(ct), json={"code": "ABCD1234"}).status_code == 400
    order = pay(client, ct, bt, c["id"])
    assert order["amount"] == 1300000  # paise: fee plus the 30% ad premium
    assert client.post(f"/api/campaigns/{c['id']}/ad-code", headers=auth(bt), json={"code": "ABCD1234"}).status_code == 403
    assert client.post(f"/api/campaigns/{c['id']}/ad-code", headers=auth(ct), json={"code": "has spaces in it"}).status_code == 400
    ok = client.post(f"/api/campaigns/{c['id']}/ad-code", headers=auth(ct), json={"code": "AbC-123_xyz"})
    assert ok.status_code == 200
    client.post(f"/api/campaigns/{c['id']}/submit-link?contentLink=https://instagram.com/reel/y", headers=auth(ct))
    client.post(f"/api/campaigns/{c['id']}/verify-link", headers=auth(bt))
    seen = client.get(f"/api/campaigns/{c['id']}", headers=auth(bt)).json()
    assert seen["adCode"] == "AbC-123_xyz"
    ends = datetime.fromisoformat(seen["usageRightsEndsAt"])
    assert abs(ends - (datetime.now(timezone.utc) + timedelta(days=30))) < timedelta(minutes=1)
    # Both sides see the same end date.
    assert client.get(f"/api/campaigns/{c['id']}", headers=auth(ct)).json()["usageRightsEndsAt"] == seen["usageRightsEndsAt"]
    # Payout covers the premium too.
    done = client.post(f"/api/campaigns/{c['id']}/complete", headers=auth(bt)).json()
    assert done["payoutAmount"] == 11700


def test_ad_code_only_when_partnership_ad_was_agreed(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator, usageRights="paid_ads_90").json()
    pay(client, ct, bt, c["id"])
    assert client.post(f"/api/campaigns/{c['id']}/ad-code", headers=auth(ct), json={"code": "ABCD1234"}).status_code == 400


@pytest.mark.parametrize("extra,message", [
    ({"usageRights": "organic", "partnershipAd": True}, "Partnership ads need"),
    ({"usageRights": "repost", "partnershipAd": True}, "Partnership ads need"),
    ({"deliverableFormat": "ugc_only", "usageRights": "paid_ads_30", "partnershipAd": True}, "posted deliverable"),
    ({"campaignType": "barter_product", "productValue": 3000, "usageRights": "paid_ads_30"}, "paid collaboration"),
    ({"campaignType": "barter_product", "productValue": 3000, "usageRights": "repost"}, "paid collaboration"),
])
def test_combinations_that_do_not_make_sense_are_refused(client, extra, message):
    ct, bt, creator = people(client)
    r = request(client, bt, creator, **extra)
    assert r.status_code == 400 and message in r.json()["detail"]


def test_ugc_only_includes_posting_rights_and_skips_the_creator_label(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator, deliverableFormat="ugc_only", budget=4000).json()
    assert c["deliverableFormat"] == "ugc_only" and c["usageRights"] == "repost" and c["usageRightsFee"] == 0 and c["escrowAmount"] == 4000
    assert c["usageRightsLabel"] == "Brand may post it on its own page"
    assert c["asci"]["required"] is False
    # Ads on top of UGC still cost extra.
    ads = request(client, bt, creator, deliverableFormat="ugc_only", usageRights="paid_ads_90", budget=4000).json()
    assert ads["escrowAmount"] == 6000
    # UGC works for barter too.
    barter = request(client, bt, creator, campaignType="barter_product", productValue=2500, deliverableFormat="ugc_only", budget=0)
    assert barter.status_code == 201 and barter.json()["usageRights"] == "repost"
    # The creator's UGC rate shows to businesses.
    assert client.get(f"/api/marketplace/creators/{creator['id']}", headers=auth(bt)).json()["ugcPrice"] == 4000


def test_asci_label_on_every_brief(client):
    ct, bt, creator = people(client)
    paid = request(client, bt, creator).json()
    assert paid["asci"]["required"] and paid["asci"]["label"] == "#Ad"
    gift = request(client, bt, creator, campaignType="barter_product", productValue=1500, budget=0).json()
    assert gift["asci"]["required"] and gift["asci"]["label"] == "#FreeGift" and "barter" in gift["asci"]["text"]
    service = request(client, bt, creator, campaignType="barter_service", productValue=1500, budget=0).json()
    assert service["asci"]["label"] == "#Collaboration"
    # The creator sees it on the incoming request.
    assert client.get("/api/campaigns/incoming", headers=auth(ct)).json()[0]["asci"]["required"]


def test_older_collaborations_without_deal_options_still_load(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator).json()
    client.portal.call(server.db.campaigns.update_one, {"id": c["id"]}, {"$unset": {"usageRights": "", "deliverableFormat": "", "usageRightsFee": "", "partnershipAd": "", "adCode": "", "usageRightsEndsAt": ""}})
    old = client.get(f"/api/campaigns/{c['id']}", headers=auth(bt)).json()
    assert old["usageRights"] == "organic" and old["deliverableFormat"] == "post" and old["asci"]["label"] == "#Ad"


def test_barter_tracker_flags_194r_threshold(client):
    ct, bt, creator = people(client)
    first = request(client, bt, creator, campaignType="barter_product", productValue=15000, budget=0).json()
    pay(client, ct, bt, first["id"], consent=False)  # paid, but the creator hasn't agreed to the reveal
    check = client.get(f"/api/compliance/barter-194r/check?creatorProfileId={creator['id']}&value=8000", headers=auth(bt)).json()
    assert check["given"] == 15000 and check["afterThis"] == 23000 and check["crosses"] is True and check["alreadyOver"] is False
    small = client.get(f"/api/compliance/barter-194r/check?creatorProfileId={creator['id']}&value=4000", headers=auth(bt)).json()
    assert small["crosses"] is False

    second = request(client, bt, creator, campaignType="barter_service", productValue=8000, budget=0).json()
    t = client.get("/api/compliance/barter-194r", headers=auth(bt)).json()
    assert t["threshold"] == 20000 and t["financialYear"] == deal_terms.financial_year(datetime.now(timezone.utc))
    row = t["rows"][0]
    assert row["given"] == 15000 and row["pending"] == 8000 and row["wouldCross"] and not row["overThreshold"]
    assert row["name"] == "Food creator, Baner"  # name hidden until the collaboration unlocks it

    pay(client, ct, bt, second["id"], consent=False)
    row = client.get("/api/compliance/barter-194r", headers=auth(bt)).json()["rows"][0]
    assert row["given"] == 23000 and row["overThreshold"] and row["remaining"] == 0 and row["collaborations"] == 2

    # Paid collaborations are not barter and don't count, but a paid one unlocks the creator's name.
    paid = request(client, bt, creator).json()
    pay(client, ct, bt, paid["id"])
    after_paid = client.get("/api/compliance/barter-194r", headers=auth(bt)).json()
    assert after_paid["total"] == 23000 and after_paid["rows"][0]["name"] == "Asha Kulkarni"

    # The creator sees the same total from their side.
    mine = client.get("/api/compliance/barter-194r", headers=auth(ct)).json()
    assert mine["rows"][0]["given"] == 23000 and mine["rows"][0]["name"] == "Third Wave Corner"
    assert client.get(f"/api/compliance/barter-194r/check?creatorProfileId={creator['id']}&value=1", headers=auth(ct)).status_code == 403
    # Another year is empty.
    assert client.get("/api/compliance/barter-194r?fy=2019-20", headers=auth(bt)).json()["rows"] == []


def test_financial_year_runs_april_to_march():
    assert deal_terms.financial_year(datetime(2027, 3, 31, tzinfo=timezone.utc)) == "2026-27"
    assert deal_terms.financial_year(datetime(2027, 4, 1, tzinfo=timezone.utc)) == "2027-28"


def test_repeat_keeps_the_deal_options(client):
    ct, bt, creator = people(client)
    c = request(client, bt, creator, usageRights="paid_ads_90", partnershipAd=True).json()
    pay(client, ct, bt, c["id"])
    client.post(f"/api/campaigns/{c['id']}/submit-link?contentLink=https://instagram.com/reel/y", headers=auth(ct))
    client.post(f"/api/campaigns/{c['id']}/verify-link", headers=auth(bt))
    client.post(f"/api/campaigns/{c['id']}/complete", headers=auth(bt))
    again = client.post(f"/api/campaigns/{c['id']}/repeat", headers=auth(bt)).json()
    assert again["usageRights"] == "paid_ads_90" and again["partnershipAd"] is True and again["escrowAmount"] == 15000 and again["adCode"] is None
