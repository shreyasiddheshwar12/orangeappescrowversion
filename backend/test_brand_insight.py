"""A creator sees an anonymous summary of the business behind a request: fit, track record and how the offer compares."""
import os

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "orange_test")
os.environ.setdefault("JWT_SECRET", "ci-test-secret")

import server
from test_deal_terms import auth, client, pay, request, signup  # noqa: F401  (client is a fixture)


def setup(client):
    ct = signup(client, "asha@x.com", "creator")
    bt = signup(client, "cafe@x.com", "business")
    creator = client.post("/api/creator/profile", headers=auth(ct), json={"name": "Asha", "niches": ["Food", "Lifestyle"], "location": "Baner, Pune", "rates": {"reelPrice": 5000}}).json()
    client.portal.call(server.db.creator_profiles.update_one, {"id": creator["id"]}, {"$set": {"instagramVerified": True}})
    client.post("/api/business/profile", headers=auth(bt), json={"brandName": "Third Wave Corner", "industry": "Cafe", "location": "Aundh, Pune", "bio": "Third Wave Corner serves cold brew",
                                                                  "preferredNiches": ["Food"], "targetAudience": "College students", "objectives": ["Footfall"], "websiteUrl": "https://thirdwave.example"})
    return ct, bt, creator


def test_creator_sees_fit_and_track_record_without_the_name(client):
    ct, bt, creator = setup(client)
    # One finished collaboration so there is a track record.
    first = request(client, bt, creator, budget=5000).json()
    pay(client, ct, bt, first["id"])
    client.post(f"/api/campaigns/{first['id']}/submit-link?contentLink=https://instagram.com/reel/y", headers=auth(ct))
    client.post(f"/api/campaigns/{first['id']}/verify-link", headers=auth(bt))
    client.post(f"/api/campaigns/{first['id']}/complete", headers=auth(bt))
    client.post(f"/api/campaigns/{first['id']}/rate?rating=5&feedback=Paid%20on%20time%2C%20lovely%20team", headers=auth(ct))

    c = request(client, bt, creator, budget=6000).json()
    a = client.get(f"/api/campaigns/{c['id']}/about-brand", headers=auth(ct))
    assert a.status_code == 200
    a = a.json()
    assert a["industry"] == "Cafe" and a["location"] == "Aundh, Pune" and a["targetAudience"] == "College students"
    assert a["nicheMatch"] == ["Food"] and a["nearYou"] is True
    assert a["completedCollaborations"] == 1 and a["workedWithYou"] == 1 and a["reviews"][0]["rating"] == 5
    assert a["offer"] == {"offer": 6000, "yourRate": 5000, "diffPercent": 20}
    assert any("matches your niche" in r for r in a["reasons"]) and any("20% above" in r for r in a["reasons"])
    # Nothing that names the business.
    body = str(a)
    assert "Third Wave" not in body and "thirdwave" not in body


def test_new_business_and_low_offer_are_flagged(client):
    ct, bt, creator = setup(client)
    c = request(client, bt, creator, budget=3000).json()
    a = client.get(f"/api/campaigns/{c['id']}/about-brand", headers=auth(ct)).json()
    assert a["completedCollaborations"] == 0 and a["trust"]["isNew"] is True
    assert any("40% below" in x for x in a["cautions"]) and any("New on Orange" in x for x in a["cautions"])


def test_only_the_creator_on_the_request_can_see_it(client):
    ct, bt, creator = setup(client)
    c = request(client, bt, creator).json()
    assert client.get(f"/api/campaigns/{c['id']}/about-brand", headers=auth(bt)).status_code == 403
    other = signup(client, "other@x.com", "creator")
    assert client.get(f"/api/campaigns/{c['id']}/about-brand", headers=auth(other)).status_code == 403
