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


def test_media_kit_stays_anonymous_to_brands_even_after_a_reveal(client):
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
    assert kit["identityUnlocked"] is False and kit["stats"]["username"] is None and kit["stats"]["topPosts"] == []
    # The creator still sees their own kit in full.
    own = client.get(f"/api/marketplace/creators/{creator['id']}/media-kit", headers=auth(ct)).json()
    assert own["stats"]["username"] == "asha.eats" and len(own["stats"]["topPosts"]) == 3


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


# ---------------------------------------------------------------- Unified login (new Meta apps)

UNIFIED_ENV = {"META_APP_ID": "123", "META_APP_SECRET": "shh", "META_LOGIN_CONFIG_ID": "cfg9"}


def fake_facebook_graph(calls):
    def get(url, params):
        calls.append((url, params))
        assert url.startswith("https://graph.facebook.com/")
        if url.endswith("/oauth/access_token"):
            assert params["code"] == "abc" and params["client_secret"] == "shh"
            return {"access_token": "suat"}
        if url.endswith("/me/assigned_instagram_accounts"):
            return {"data": [{"id": "1784", "username": "asha.eats"}]}
        if url.endswith("/1784"):
            return {**RAW["profile"], "id": "1784"}
        if url.endswith("/1784/media"):
            return {"data": [{k: v for k, v in m.items() if k != "insights"} for m in RAW["media"]]}
        raise instagram.InstagramError("needs insights permission")
    return get


def test_unified_login_url_and_code_exchange(monkeypatch):
    for k, v in UNIFIED_ENV.items():
        monkeypatch.setenv(k, v)
    assert instagram.unified_enabled()
    url = instagram.unified_login_url("st8", "https://api.x/api/auth/instagram/callback")
    assert url.startswith("https://www.facebook.com/dialog/oauth?") and "config_id=cfg9" in url and "client_id=123" in url and "state=st8" in url
    calls = []
    got = instagram.exchange_unified_code("abc", "https://api.x/api/auth/instagram/callback", fake_facebook_graph(calls))
    assert got["instagramUserId"] == "1784" and got["instagramUsername"] == "asha.eats" and got["loginMode"] == "unified"


def test_unified_stats_read_by_account_id(monkeypatch):
    calls = []
    raw = instagram.fetch_all("suat", fake_facebook_graph(calls), ig_user_id="1784")
    assert raw["profile"]["followers_count"] == 2000 and len(raw["media"]) == 4
    assert not any(u.endswith("/me") or "/me/media" in u for u, _ in calls)


def test_appsecret_proof_added_for_facebook_host(monkeypatch):
    monkeypatch.setenv("META_APP_SECRET", "shh")
    seen = {}

    class Resp:
        status_code = 200
        def json(self):
            return {"ok": True}

    monkeypatch.setattr(instagram.requests, "get", lambda url, params, timeout: seen.update(params) or Resp())
    instagram._http_get("https://graph.facebook.com/v26.0/1784", {"access_token": "suat"})
    assert len(seen["appsecret_proof"]) == 64


def test_connect_uses_unified_login_when_configured(monkeypatch):
    import app as orange_app
    for k, v in UNIFIED_ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["orange_ig_unified"])
    with TestClient(orange_app.app) as c:
        ct = signup(c, "asha@x.com", "creator")
        r = c.get("/api/auth/instagram/connect", headers=auth(ct))
        assert r.status_code == 200, r.text
        assert r.json()["authorizationUrl"].startswith("https://www.facebook.com/dialog/oauth?")
