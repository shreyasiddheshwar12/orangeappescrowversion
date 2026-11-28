"""Creator stats from Instagram's official API (Unified login for new Meta apps, Instagram login for older ones).

Nothing here scrapes. A creator connects their professional account once, and Orange reads
their own profile, recent posts and insights with the token they granted. Every number shown
to brands comes from that data; anything Instagram doesn't return is reported as missing,
never estimated.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import mean
from typing import Any, Callable, Optional
from urllib.parse import urlencode

import requests

SCOPES = "instagram_business_basic,instagram_business_manage_insights"
POSTS_ANALYSED = 12          # recent feed posts and reels used for averages
MIN_POST_AGE = timedelta(hours=24)   # very new posts haven't collected their engagement yet
STALE_AFTER = timedelta(hours=24)
INSIGHT_POSTS = 12           # per-post insight calls are limited to keep within Instagram's rate limits


class InstagramError(Exception):
    pass


def graph_base() -> str:
    version = os.environ.get("INSTAGRAM_GRAPH_VERSION", "v23.0").strip("/")
    return f"https://graph.instagram.com/{version}" if version else "https://graph.instagram.com"


# ---------------------------------------------------------------- Unified Login (new Meta apps)
# Meta apps created from late 2026 only offer "Instagram API with Unified login": a Facebook Login for
# Business configuration (config_id) that hands back a business system-user token, read on graph.facebook.com.

def unified_settings() -> tuple[str, str, str]:
    return (os.environ.get("META_APP_ID", "").strip(), os.environ.get("META_APP_SECRET", "").strip(),
            os.environ.get("META_LOGIN_CONFIG_ID", "").strip())


def unified_enabled() -> bool:
    return all(unified_settings())


def fb_base() -> str:
    return f"https://graph.facebook.com/{os.environ.get('META_GRAPH_VERSION', 'v26.0').strip('/')}"


def unified_login_url(state: str, redirect_uri: str) -> str:
    app_id, _, config_id = unified_settings()
    return "https://www.facebook.com/dialog/oauth?" + urlencode({
        "client_id": app_id, "config_id": config_id, "redirect_uri": redirect_uri,
        "response_type": "code", "state": state, "prompt": "login",
    })


def exchange_unified_code(code: str, redirect_uri: str, get: Optional[Callable[[str, dict], dict]] = None) -> dict:
    """Swap the login code for a token and find the Instagram account the creator shared."""
    get = get or _http_get
    app_id, secret, _ = unified_settings()
    token_body = get(f"{fb_base()}/oauth/access_token", {
        "client_id": app_id, "client_secret": secret, "redirect_uri": redirect_uri, "code": code,
    })
    token = token_body.get("access_token")
    if not token:
        raise InstagramError("Meta did not return an access token")
    accounts = get(f"{fb_base()}/me/assigned_instagram_accounts", {"fields": "id,username", "access_token": token}).get("data", [])
    if not accounts:
        raise InstagramError("No Instagram account was shared. Connect again and tick your Instagram account")
    account = accounts[0]
    profile = get(f"{fb_base()}/{account['id']}", {"fields": "username,media_count", "access_token": token})
    return {
        "accessToken": token, "expiresIn": token_body.get("expires_in"),
        "instagramUserId": account["id"], "instagramUsername": profile.get("username") or account.get("username"),
        "accountType": "BUSINESS", "mediaCount": profile.get("media_count"), "loginMode": "unified",
    }


def _http_get(url: str, params: dict) -> dict:
    secret = os.environ.get("META_APP_SECRET", "")
    if "graph.facebook.com" in url and secret and params.get("access_token"):
        params = {**params, "appsecret_proof": hmac.new(secret.encode(), params["access_token"].encode(), hashlib.sha256).hexdigest()}
    r = requests.get(url, params=params, timeout=20)
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400 or "error" in body:
        message = (body.get("error") or {}).get("message") or f"HTTP {r.status_code}"
        raise InstagramError(message)
    return body


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_time(value: str) -> Optional[datetime]:
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S%z")
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- fetching

def fetch_all(token: str, get: Optional[Callable[[str, dict], dict]] = None, ig_user_id: Optional[str] = None) -> dict:
    """Read everything Orange uses. Missing pieces are collected in `missing`, not raised.

    With `ig_user_id` (Unified login) the account is read on graph.facebook.com by its id;
    without it (Instagram login) it is read on graph.instagram.com as /me."""
    get = get or _http_get
    if ig_user_id:
        base, node = fb_base(), f"{fb_base()}/{ig_user_id}"
        fields = "id,username,name,profile_picture_url,followers_count,follows_count,media_count,biography"
    else:
        base, node = graph_base(), f"{graph_base()}/me"
        fields = "user_id,username,name,account_type,profile_picture_url,followers_count,follows_count,media_count,biography"
    missing: list[str] = []
    profile = get(node, {"fields": fields, "access_token": token})

    media: list[dict] = []
    try:
        page = get(f"{node}/media", {
            "fields": "id,caption,media_type,media_product_type,timestamp,permalink,thumbnail_url,media_url,like_count,comments_count",
            "limit": 30, "access_token": token,
        })
        media = page.get("data", [])
    except InstagramError:
        missing.append("Recent posts couldn't be read.")

    insights_ok = True
    for m in media[:INSIGHT_POSTS]:
        metrics = "reach,views,saved,shares"
        try:
            data = get(f"{base}/{m['id']}/insights", {"metric": metrics, "access_token": token}).get("data", [])
            m["insights"] = {d["name"]: (d.get("values") or [{}])[0].get("value", (d.get("total_value") or {}).get("value")) for d in data}
        except InstagramError:
            insights_ok = False
            m["insights"] = {}
    if media and not insights_ok:
        missing.append("Views and reach per post need the insights permission.")

    account: dict[str, Any] = {}
    until = _now()
    since = until - timedelta(days=28)
    try:
        data = get(f"{node}/insights", {
            "metric": "reach,accounts_engaged,total_interactions,views", "period": "day", "metric_type": "total_value",
            "since": int(since.timestamp()), "until": int(until.timestamp()), "access_token": token,
        }).get("data", [])
        account = {d["name"]: (d.get("total_value") or {}).get("value") for d in data}
    except InstagramError:
        missing.append("28-day reach needs the insights permission.")

    audience: dict[str, list] = {}
    for breakdown in ("age", "gender", "city", "country"):
        params = {"metric": "follower_demographics", "period": "lifetime", "metric_type": "total_value",
                  "breakdown": breakdown, "timeframe": "this_month", "access_token": token}
        try:
            try:
                data = get(f"{node}/insights", params).get("data", [])
            except InstagramError:
                params.pop("timeframe")
                data = get(f"{node}/insights", params).get("data", [])
            results = ((((data or [{}])[0].get("total_value") or {}).get("breakdowns") or [{}])[0].get("results")) or []
            audience[breakdown] = [{"label": (r.get("dimension_values") or ["?"])[0], "value": r.get("value", 0)} for r in results]
        except InstagramError:
            audience = {}
            missing.append("Audience details need 100+ followers and the insights permission.")
            break

    return {"profile": profile, "media": media, "account": account, "audience": audience, "missing": missing}


# ---------------------------------------------------------------- numbers

def _shares(rows: list[dict], top: int) -> list[dict]:
    total = sum(r["value"] for r in rows) or 0
    if not total:
        return []
    out = sorted(rows, key=lambda r: r["value"], reverse=True)[:top]
    return [{"label": r["label"], "share": round(r["value"] * 100 / total, 1)} for r in out]


GENDER_LABEL = {"F": "Women", "M": "Men", "U": "Not shared"}


def compute(raw: dict, now: Optional[datetime] = None) -> dict:
    """Turn raw API data into the stats brands see. Pure function, easy to test."""
    now = now or _now()
    p = raw.get("profile") or {}
    followers = int(p.get("followers_count") or 0)
    posts = [m for m in raw.get("media") or [] if m.get("media_type") in ("IMAGE", "VIDEO", "CAROUSEL_ALBUM")]
    dated = [(m, _parse_time(m.get("timestamp"))) for m in posts]
    matured = [m for m, t in dated if t and now - t >= MIN_POST_AGE][:POSTS_ANALYSED]

    def interactions(m):
        return int(m.get("like_count") or 0) + int(m.get("comments_count") or 0)

    engagement = round(mean(interactions(m) / followers for m in matured) * 100, 2) if matured and followers else None
    reels = [m for m in matured if m.get("media_product_type") == "REELS"]
    reel_views = [m["insights"]["views"] for m in reels if (m.get("insights") or {}).get("views") is not None]
    reach = [m["insights"]["reach"] for m in matured if (m.get("insights") or {}).get("reach") is not None]
    last_30 = [t for _, t in dated if t and now - t <= timedelta(days=30)]

    top = sorted(matured, key=interactions, reverse=True)[:3]
    audience = raw.get("audience") or {}
    genders = _shares(audience.get("gender", []), 3)
    for g in genders:
        g["label"] = GENDER_LABEL.get(g["label"], g["label"])

    mix = Counter("Reel" if m.get("media_product_type") == "REELS" else "Carousel" if m.get("media_type") == "CAROUSEL_ALBUM" else "Photo" for m in matured)
    account = raw.get("account") or {}
    return {
        "username": p.get("username"),
        "name": p.get("name"),
        "profilePictureUrl": p.get("profile_picture_url"),
        "followers": followers,
        "following": p.get("follows_count"),
        "mediaCount": p.get("media_count"),
        "postsAnalysed": len(matured),
        "engagementRate": engagement,
        "avgLikes": round(mean(int(m.get("like_count") or 0) for m in matured)) if matured else None,
        "avgComments": round(mean(int(m.get("comments_count") or 0) for m in matured)) if matured else None,
        "avgReelViews": round(mean(reel_views)) if reel_views else None,
        "avgReach": round(mean(reach)) if reach else None,
        "postsPerWeek": round(len(last_30) * 7 / 30, 1),
        "contentMix": [{"label": k, "count": v} for k, v in mix.most_common()],
        "reach28d": account.get("reach"),
        "accountsEngaged28d": account.get("accounts_engaged"),
        "views28d": account.get("views"),
        "audience": {
            "ages": _shares(audience.get("age", []), 4),
            "genders": genders,
            "cities": _shares(audience.get("city", []), 5),
            "countries": _shares(audience.get("country", []), 3),
        },
        "topPosts": [{
            "permalink": m.get("permalink"),
            "thumbnailUrl": m.get("thumbnail_url") or m.get("media_url"),
            "type": "Reel" if m.get("media_product_type") == "REELS" else "Post",
            "likes": int(m.get("like_count") or 0),
            "comments": int(m.get("comments_count") or 0),
            "views": (m.get("insights") or {}).get("views"),
            "postedAt": m.get("timestamp"),
        } for m in top],
        "missing": raw.get("missing") or [],
        "fetchedAt": now.isoformat(),
    }


# ---------------------------------------------------------------- tokens and refresh

def refresh_token(token: str, get: Optional[Callable[[str, dict], dict]] = None) -> dict:
    get = get or _http_get
    return get("https://graph.instagram.com/refresh_access_token", {"grant_type": "ig_refresh_token", "access_token": token})


def _as_dt(value) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


async def refresh(db, user_id: str, get: Optional[Callable[[str, dict], dict]] = None) -> dict:
    """Fetch fresh stats for a connected creator and store them. Raises InstagramError on failure."""
    user = await db.users.find_one({"id": user_id}, {"_id": 0})
    token = (user or {}).get("instagramAccessToken")
    if not token:
        raise InstagramError("Instagram isn't connected.")

    # Long-lived tokens last 60 days. Renew once they're a week old so active creators never expire.
    unified = user.get("instagramLoginMode") == "unified"
    connected = _as_dt(user.get("instagramTokenRefreshedAt") or user.get("instagramConnectedAt"))
    if not unified and connected and _now() - connected > timedelta(days=7):
        try:
            renewed = await asyncio.to_thread(refresh_token, token, get)
            token = renewed.get("access_token") or token
            update = {"instagramAccessToken": token, "instagramTokenRefreshedAt": _now()}
            if renewed.get("expires_in"):
                update["instagramTokenExpiresAt"] = _now() + timedelta(seconds=int(renewed["expires_in"]))
            await db.users.update_one({"id": user_id}, {"$set": update})
        except InstagramError:
            pass  # the current token may still work; fetching below reports if it doesn't

    raw = await asyncio.to_thread(fetch_all, token, get, user.get("instagramUserId") if unified else None)
    stats = compute(raw)
    await db.instagram_stats.update_one({"userId": user_id}, {"$set": {"userId": user_id, **stats}}, upsert=True)
    profile_fields = {
        "followersCount": stats["followers"],
        "engagementRate": stats["engagementRate"] or 0,
        "engagementMeasured": stats["engagementRate"] is not None,
        "instagramUsername": stats["username"] or user.get("instagramUsername"),
        "instagramStatsAt": stats["fetchedAt"],
    }
    await db.users.update_one({"id": user_id}, {"$set": profile_fields})
    await db.creator_profiles.update_one({"userId": user_id}, {"$set": profile_fields})
    return stats


def is_stale(stats: Optional[dict]) -> bool:
    fetched = _as_dt((stats or {}).get("fetchedAt"))
    return not fetched or _now() - fetched > STALE_AFTER
