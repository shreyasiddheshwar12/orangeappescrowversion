"""Instagram stats: the maths, the refresh route and what brands may see before and after unlocking."""
import os

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "orange_test")
os.environ.setdefault("JWT_SECRET", "ci-test-secret")

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import server
from orange import instagram
from test_stage5 import auth, signup

NOW = datetime(2026, 11, 1, 12, tzinfo=timezone.utc)


def post(i, likes, comments, days_ago, reel=False, views=None):
    return {"id": f"m{i}", "media_type": "VIDEO" if reel else "IMAGE", "media_product_type": "REELS" if reel else "FEED",
            "timestamp": (NOW - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S+0000"),
            "permalink": f"https://instagram.com/p/m{i}", "like_count": likes, "comments_count": comments,
            "insights": {"views": views, "reach": 800} if views else {}}


RAW = {
    "profile": {"username": "asha.eats", "name": "Asha", "followers_count": 2000, "follows_count": 300, "media_count": 90},
    "media": [post(0, 500, 50, 0.2),  # under 24h old: left out of the averages
              post(1, 100, 20, 2, reel=True, views=5000), post(2, 60, 20, 5), post(3, 200, 40, 9, reel=True, views=9000)],
    "account": {"reach": 15000, "accounts_engaged": 1200, "views": 40000},
    "audience": {"age": [{"label": "18-24", "value": 60}, {"label": "25-34", "value": 40}],
                 "gender": [{"label": "F", "value": 70}, {"label": "M", "value": 30}],
                 "city": [{"label": "Pune, Maharashtra", "value": 75}, {"label": "Mumbai, Maharashtra", "value": 25}]},
    "missing": [],
}


def test_compute_engagement_and_media_kit_numbers():
    s = instagram.compute(RAW, now=NOW)
    # (120 + 80 + 240) / 3 posts / 2000 followers = 7.33%
    assert s["postsAnalysed"] == 3 and s["engagementRate"] == 7.33
    assert s["avgLikes"] == 120 and s["avgComments"] == 27 and s["avgReelViews"] == 7000
    assert s["topPosts"][0]["permalink"].endswith("m3")
    assert s["audience"]["genders"][0] == {"label": "Women", "share": 70.0}
    assert s["audience"]["cities"][0]["share"] == 75.0
    assert {"label": "Reel", "count": 2} in s["contentMix"] and s["reach28d"] == 15000


def test_compute_never_invents_engagement():
    s = instagram.compute({"profile": {"followers_count": 0}, "media": []}, now=NOW)
    assert s["engagementRate"] is None and s["avgLikes"] is None


def fake_graph(url, params):
    if url.endswith("/me"):
        return RAW["profile"]
    if url.endswith("/me/media"):
        return {"data": [{k: v for k, v in m.items() if k != "insights"} for m in RAW["media"]]}
    raise instagram.InstagramError("needs insights permission")


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["orange_ig"])
    monkeypatch.setattr(instagram, "_http_get", fake_graph)
    monkeypatch.setattr(instagram, "_now", lambda: NOW)
    for key in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "PAYMENT_PROVIDER", "APP_ENV"):
        monkeypatch.delenv(key, raising=False)
    with TestClient(server.app) as c:
        yield c


def connected_creator(client):
    ct = signup(client, "asha@x.com", "creator")
    creator = client.post("/api/creator/profile", headers=auth(ct), json={"name": "Asha Kulkarni", "niches": ["Food"], "rates": {"reelPrice": 3000}}).json()
    client.portal.call(server.db.creator_profiles.update_one, {"id": creator["id"]}, {"$set": {"instagramVerified": True}})
    client.portal.call(server.db.users.update_one, {"email": "asha@x.com"},
                       {"$set": {"instagramAccessToken": "tok", "instagramConnectedAt": NOW, "instagramVerified": True}})
    return ct, creator


def test_creator_refreshes_stats_and_profile_gets_real_engagement(client):
    ct, creator = connected_creator(client)
    r = client.post("/api/creator/instagram/refresh", headers=auth(ct))
    assert r.status_code == 200, r.text
    stats = r.json()["stats"]
    assert stats["followers"] == 2000 and stats["engagementRate"] == 7.33
    assert any("insights permission" in m for m in stats["missing"])
    profile = client.portal.call(server.db.creator_profiles.find_one, {"id": creator["id"]})
    assert profile["followersCount"] == 2000 and profile["engagementMeasured"] is True
    # Second press within 10 minutes reuses the saved numbers.
    assert client.post("/api/creator/instagram/refresh", headers=auth(ct)).json()["note"]


def test_brand_sees_media_kit_without_identity_until_unlocked(client):
    ct, creator = connected_creator(client)
    client.post("/api/creator/instagram/refresh", headers=auth(ct))
    bt = signup(client, "cafe@x.com", "business")
    client.post("/api/business/profile", headers=auth(bt), json={"brandName": "Third Wave", "industry": "Food"})
    kit = client.get(f"/api/marketplace/creators/{creator['id']}/media-kit", headers=auth(bt)).json()
    assert kit["identityUnlocked"] is False and kit["displayName"] == "Food creator"
    assert kit["stats"]["engagementRate"] == 7.33 and kit["stats"]["username"] is None and kit["stats"]["topPosts"] == []
    assert kit["rates"]["reelPrice"] == 3000

    uid = lambda email: client.portal.call(server.db.users.find_one, {"email": email})["id"]
    client.portal.call(server.db.campaigns.insert_one, {"id": "c1", "identityUnlocked": True,
                       "senderUserId": uid("cafe@x.com"), "receiverUserId": uid("asha@x.com")})
    kit = client.get(f"/api/marketplace/creators/{creator['id']}/media-kit", headers=auth(bt)).json()
    assert kit["identityUnlocked"] is True and kit["stats"]["username"] == "asha.eats" and len(kit["stats"]["topPosts"]) == 3


def test_hidden_creator_has_no_media_kit(client):
    ct, creator = connected_creator(client)
    client.portal.call(server.db.creator_profiles.update_one, {"id": creator["id"]}, {"$set": {"isVisible": False}})
    bt = signup(client, "cafe@x.com", "business")
    assert client.get(f"/api/marketplace/creators/{creator['id']}/media-kit", headers=auth(bt)).status_code == 404
    assert client.get(f"/api/marketplace/creators/{creator['id']}/media-kit", headers=auth(ct)).status_code == 200


def test_refresh_needs_connection(client):
    ct = signup(client, "new@x.com", "creator")
    assert client.post("/api/creator/instagram/refresh", headers=auth(ct)).status_code == 400
    assert client.get("/api/creator/instagram/stats", headers=auth(ct)).json() == {"connected": False, "stats": None}
