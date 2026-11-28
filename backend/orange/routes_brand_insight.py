"""What a creator can learn about a business before accepting, without its name.

Names and handles stay hidden until the collaboration is paid. Until then the
creator sees what the business does, where, who it wants to reach, how well it
fits the creator, and how it has treated other creators on Orange.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException

from . import trust


def _places(text: str) -> set[str]:
    return {w for w in re.split(r"[^a-z]+", (text or "").lower()) if len(w) > 2}


def build_router(*, get_db: Callable, get_current_user: Callable, brand_user_id: Callable, creator_user_id: Callable) -> APIRouter:
    r = APIRouter()

    @r.get("/campaigns/{campaign_id}/about-brand")
    async def about_brand(campaign_id: str, user=Depends(get_current_user)):
        db = get_db()
        c = await db.campaigns.find_one({"id": campaign_id}, {"_id": 0})
        if not c:
            raise HTTPException(status_code=404, detail="Campaign not found")
        if creator_user_id(c) != user["id"]:
            raise HTTPException(status_code=403, detail="Only the creator on this collaboration can see this")
        buid = brand_user_id(c)
        b = await db.brand_profiles.find_one({"userId": buid}, {"_id": 0}) or {}
        me = await db.creator_profiles.find_one({"userId": user["id"]}, {"_id": 0}) or {}
        owner = await db.users.find_one({"id": buid}, {"_id": 0, "createdAt": 1, "instagramVerified": 1}) or {}

        my_niches = {n.lower() for n in (me.get("niches") or []) + ([me["niche"]] if me.get("niche") else [])}
        wanted = b.get("preferredNiches") or []
        niche_match = [n for n in wanted if n.lower() in my_niches]
        shared_place = _places(b.get("location")) & _places(me.get("location"))

        cs = await db.campaigns.find({"$or": [{"senderUserId": buid}, {"receiverUserId": buid}], "id": {"$ne": campaign_id}}, {"_id": 0}).to_list(1000)
        done = [x for x in cs if x["status"] == "completed"]
        per_creator: dict[str, int] = {}
        for x in done:
            per_creator[creator_user_id(x)] = per_creator.get(creator_user_id(x), 0) + 1
        worked_with_me = per_creator.get(user["id"], 0)
        reviews = await db.ratings.find({"targetId": buid}, {"_id": 0, "rating": 1, "feedback": 1, "createdAt": 1}).sort("createdAt", -1).to_list(3)
        score = await trust.business_trust(db, buid)

        offer = None
        if c["campaignType"] == "paid":
            rate = me.get("ugcPrice") if c.get("deliverableFormat") == "ugc_only" else me.get("reelPrice")
            if rate:
                offer = {"offer": c.get("budget") or 0, "yourRate": rate, "diffPercent": round(((c.get("budget") or 0) - rate) / rate * 100)}

        # Plain reasons a creator might feel good (or careful) about this request.
        good, careful = [], []
        if niche_match:
            good.append(f"Looking for {', '.join(niche_match)} creators, which matches your niche")
        elif b.get("industry") and any(n in b["industry"].lower() for n in my_niches):
            good.append(f"A {b['industry']} business, which matches your niche")
        if shared_place:
            good.append(f"Based in {b.get('location')}, near you")
        if worked_with_me:
            good.append(f"You have completed {worked_with_me} collaboration{'s' if worked_with_me != 1 else ''} with them before")
        if done:
            good.append(f"Completed {len(done)} collaboration{'s' if len(done) != 1 else ''} on Orange with {len(per_creator)} creator{'s' if len(per_creator) != 1 else ''}")
        repeat = sum(1 for n in per_creator.values() if n > 1)
        if repeat:
            good.append(f"{repeat} creator{'s' if repeat != 1 else ''} worked with them more than once")
        if owner.get("instagramVerified") or b.get("instagramVerified"):
            good.append("Instagram account connected and verified")
        if offer and offer["diffPercent"] >= 0:
            good.append("The offer is at or above your listed rate" if offer["diffPercent"] < 5 else f"The offer is {offer['diffPercent']}% above your listed rate")
        if offer and offer["diffPercent"] <= -20:
            careful.append(f"The offer is {abs(offer['diffPercent'])}% below your listed rate")
        if not done:
            careful.append("New on Orange, with no completed collaborations yet")
        if c["campaignType"] == "paid":
            good.append("Your fee is paid into Orange before you start, and released when they approve")

        since = owner.get("createdAt")
        return {
            "industry": b.get("industry") or "", "location": b.get("location") or "",
            "targetAudience": b.get("targetAudience") or "", "objectives": b.get("objectives") or [], "brandVoice": b.get("brandVoice") or [],
            "preferredNiches": wanted, "nicheMatch": niche_match, "nearYou": bool(shared_place),
            "memberSince": datetime.fromisoformat(since).strftime("%b %Y") if since else None,
            "instagramVerified": bool(owner.get("instagramVerified") or b.get("instagramVerified")),
            "completedCollaborations": len(done), "creatorsWorkedWith": len(per_creator), "repeatCreators": repeat, "workedWithYou": worked_with_me,
            "rating": b.get("rating"), "reviews": reviews, "trust": score, "offer": offer,
            "reasons": good, "cautions": careful,
            "unlocksWhen": "once they pay" if c["campaignType"] == "paid" else "once they approve your content",
        }

    return r
