"""Instagram stats and the media kit brands see."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Awaitable, Callable

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from . import instagram

log = logging.getLogger("orange.instagram")
REFRESH_COOLDOWN = timedelta(minutes=10)
IDENTITY_FIELDS = ("username", "name", "profilePictureUrl")


async def refresh_quietly(get_db: Callable, user_id: str) -> None:
    """Background refresh: never raises, just logs why it couldn't update."""
    try:
        await instagram.refresh(get_db(), user_id)
    except Exception as exc:  # noqa: BLE001 - a background job must not crash the server
        log.warning("Instagram stats refresh failed for %s: %s", user_id, exc)


_running: set = set()


def spawn_refresh(get_db: Callable, user_id: str) -> None:
    """Start a refresh without waiting for it (keeps a reference so the task isn't dropped)."""
    import asyncio
    task = asyncio.get_running_loop().create_task(refresh_quietly(get_db, user_id))
    _running.add(task)
    task.add_done_callback(_running.discard)


def public_kit(stats: dict | None, unlocked: bool) -> dict | None:
    """What a brand may see. Until a paid collaboration is funded, nothing that reveals who they are."""
    if not stats:
        return None
    kit = {k: v for k, v in stats.items() if k not in ("_id", "userId")}
    if not unlocked:
        for k in IDENTITY_FIELDS:
            kit[k] = None
        kit["topPosts"] = []  # thumbnails and links would reveal the account
    return kit


def build_router(*, get_db: Callable, get_current_user: Callable,
                 identity_unlocked_between: Callable[[dict, str], Awaitable[bool]]) -> APIRouter:
    r = APIRouter()

    async def own_stats(user_id: str) -> dict | None:
        return await get_db().instagram_stats.find_one({"userId": user_id}, {"_id": 0})

    @r.get("/creator/instagram/stats")
    async def my_stats(background: BackgroundTasks, user=Depends(get_current_user)):
        if user.get("role") != "creator":
            raise HTTPException(status_code=403, detail="Only creators have Instagram stats")
        stats = await own_stats(user["id"])
        connected = bool(user.get("instagramAccessToken"))
        if connected and instagram.is_stale(stats):
            background.add_task(refresh_quietly, get_db, user["id"])
        return {"connected": connected, "stats": public_kit(stats, True)}

    @r.post("/creator/instagram/refresh")
    async def refresh_now(user=Depends(get_current_user)):
        if user.get("role") != "creator":
            raise HTTPException(status_code=403, detail="Only creators have Instagram stats")
        if not user.get("instagramAccessToken"):
            raise HTTPException(status_code=400, detail="Connect Instagram first")
        stats = await own_stats(user["id"])
        fetched = instagram._as_dt((stats or {}).get("fetchedAt"))
        if fetched and instagram._now() - fetched < REFRESH_COOLDOWN:
            return {"connected": True, "stats": public_kit(stats, True), "note": "Updated a few minutes ago"}
        try:
            stats = await instagram.refresh(get_db(), user["id"])
        except instagram.InstagramError as exc:
            raise HTTPException(status_code=502, detail=f"Instagram didn't return your stats: {exc}. Try reconnecting Instagram.")
        return {"connected": True, "stats": public_kit(stats, True)}

    @r.get("/marketplace/creators/{profile_id}/media-kit")
    async def media_kit(profile_id: str, background: BackgroundTasks, user=Depends(get_current_user)):
        db = get_db()
        p = await db.creator_profiles.find_one({"id": profile_id}, {"_id": 0})
        owner = bool(p) and p["userId"] == user["id"]
        hidden = not p or (not owner and not user.get("isAdmin") and
                           (p.get("isBlacklisted") or p.get("isVisible") is False or not p.get("instagramVerified")))
        if hidden:
            raise HTTPException(status_code=404, detail="Creator not found")
        unlocked = await identity_unlocked_between(user, p["userId"])
        ident = await db.orange_identities.find_one({"userId": p["userId"]}, {"_id": 0}) or {}
        vis = ident.get("visibility") or {}
        show_name = unlocked and vis.get("showRealName", True)
        show_ig = unlocked and vis.get("showInstagram", True)
        stats = await own_stats(p["userId"])
        if instagram.is_stale(stats):
            owner_user = await db.users.find_one({"id": p["userId"]}, {"_id": 0, "instagramAccessToken": 1})
            if (owner_user or {}).get("instagramAccessToken"):
                background.add_task(refresh_quietly, get_db, p["userId"])
        return {
            "profileId": p["id"],
            "identityUnlocked": unlocked,
            "orangeUsername": ident.get("username"),
            "displayName": p.get("name", "") if show_name else (ident.get("username") or f"{p.get('niche') or 'Creator'} creator"),
            "niche": p.get("niche", ""), "niches": p.get("niches", []),
            "location": p.get("location", ""), "language": p.get("language", "English"),
            "bio": p.get("bio", ""),
            "rates": {k: p.get(k, 0) for k in ("reelPrice", "storyPrice", "postPrice", "carouselPrice", "bundlePrice")},
            "barterEnabled": p.get("barterEnabled", True), "paidCollabsEnabled": p.get("paidCollabsEnabled", True),
            "rating": p.get("rating"), "totalCollabs": p.get("totalCollabs", 0),
            "stats": public_kit(stats, show_ig),
        }

    return r
