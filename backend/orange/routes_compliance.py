"""Routes for partnership-ad codes and the Section 194R barter tracker."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from . import deal_terms

AD_CODE_STATES = ["paid", "in_progress", "link_submitted", "link_verified", "completed"]
GIVEN_STATES = ["paid", "in_progress", "link_submitted", "link_verified", "completed", "disputed"]
PENDING_STATES = ["requested", "accepted", "payment_pending"]


class AdCode(BaseModel):
    code: str = Field(min_length=4, max_length=200)


def build_router(*, get_db: Callable, get_current_user: Callable, brand_user_id: Callable, creator_user_id: Callable) -> APIRouter:
    r = APIRouter()

    # --- Partnership-ad code ----------------------------------------------
    @r.post("/campaigns/{campaign_id}/ad-code")
    async def add_ad_code(campaign_id: str, body: AdCode, user=Depends(get_current_user)):
        """The creator pastes the partnership-ad code from Instagram. Orange only stores it; Instagram grants the permission."""
        db = get_db()
        c = await db.campaigns.find_one({"id": campaign_id}, {"_id": 0})
        if not c:
            raise HTTPException(status_code=404, detail="Campaign not found")
        if creator_user_id(c) != user["id"]:
            raise HTTPException(status_code=403, detail="Only the creator can add the ad code")
        if not c.get("partnershipAd"):
            raise HTTPException(status_code=400, detail="This collaboration does not include a partnership ad")
        if c["status"] not in AD_CODE_STATES:
            raise HTTPException(status_code=400, detail="Add the ad code after the brand has paid")
        code = body.code.strip()
        if not re.fullmatch(r"[A-Za-z0-9_\-=+/.:]+", code):
            raise HTTPException(status_code=400, detail="Paste only the code Instagram gave you, with no spaces")
        now = datetime.now(timezone.utc).isoformat()
        await db.campaigns.update_one({"id": campaign_id}, {"$set": {"adCode": code, "adCodeAddedAt": now, "updatedAt": now}})
        return {"success": True, "adCode": code, "adCodeAddedAt": now, "usageRightsEndsAt": c.get("usageRightsEndsAt")}

    # --- Section 194R barter tracker --------------------------------------
    def year_of(c: dict) -> str:
        when = c.get("paymentVerifiedAt") or c.get("createdAt")
        return deal_terms.financial_year(datetime.fromisoformat(when))

    async def barter_rows(user: dict, fy: str) -> list[dict]:
        db = get_db()
        is_business = user.get("role") == "business"
        cs = await db.campaigns.find({"$or": [{"senderUserId": user["id"]}, {"receiverUserId": user["id"]}],
                                      "campaignType": {"$in": ["barter_product", "barter_service"]}}, {"_id": 0}).to_list(2000)
        rows: dict[str, dict] = {}
        for c in cs:
            if year_of(c) != fy:
                continue
            mine_brand = brand_user_id(c) == user["id"]
            if mine_brand != is_business:
                continue
            other_user = creator_user_id(c) if is_business else brand_user_id(c)
            other_is_sender = c["senderUserId"] == other_user
            row = rows.setdefault(other_user, {"profileId": c["senderId"] if other_is_sender else c["receiverId"], "name": None,
                                               "given": 0.0, "pending": 0.0, "collaborations": 0, "unlocked": False})
            row["unlocked"] = row["unlocked"] or bool(c.get("identityUnlocked"))
            if row["unlocked"] or row["name"] is None:
                row["name"] = (c["senderName"] if other_is_sender else c["receiverName"]) if row["unlocked"] else None
            value = float(c.get("productValue") or 0)
            if c["status"] in GIVEN_STATES:
                row["given"] += value
                row["collaborations"] += 1
            elif c["status"] in PENDING_STATES:
                row["pending"] += value
        out = []
        t = deal_terms.TDS_194R_THRESHOLD
        for uid, row in rows.items():
            if not row["name"]:
                # Use the real name once any collaboration between the two has unlocked identities.
                other = await db.campaigns.find_one({"identityUnlocked": True, "$or": [
                    {"senderUserId": user["id"], "receiverUserId": uid}, {"senderUserId": uid, "receiverUserId": user["id"]}]}, {"_id": 0})
                if other:
                    row["name"] = other["receiverName"] if other["senderUserId"] == user["id"] else other["senderName"]
            if not row["name"]:
                # Names stay hidden until the collaboration unlocks them, so describe the other side instead.
                col = "creator_profiles" if is_business else "brand_profiles"
                p = await db[col].find_one({"id": row["profileId"]}, {"_id": 0, "niche": 1, "industry": 1, "location": 1}) or {}
                kind = p.get("niche") if is_business else p.get("industry")
                row["name"] = f"{kind or 'Local'} {'creator' if is_business else 'brand'}" + (f", {p['location']}" if p.get("location") else "")
            row.pop("unlocked")
            row["given"] = round(row["given"], 2)
            row["pending"] = round(row["pending"], 2)
            row["overThreshold"] = row["given"] > t
            row["wouldCross"] = not row["overThreshold"] and row["given"] + row["pending"] > t
            row["remaining"] = round(max(t - row["given"], 0), 2)
            out.append(row)
        out.sort(key=lambda x: -x["given"])
        return out

    def current_fy() -> str:
        return deal_terms.financial_year(datetime.now(timezone.utc))

    @r.get("/compliance/barter-194r")
    async def barter_tracker(fy: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}$"), user=Depends(get_current_user)):
        fy = fy or current_fy()
        rows = await barter_rows(user, fy)
        business = user.get("role") == "business"
        note = ("Section 194R: if the barter you give one creator in a financial year (April to March) adds up to more than Rs 20,000, "
                "you need to deduct 10% TDS on it and file it. Orange does not deduct this for you. Check with your CA."
                if business else
                "Barter counts as income. If one business gives you more than Rs 20,000 of barter in a financial year (April to March), "
                "they have to deduct TDS on it, and you should show it in your tax return. Check with your CA.")
        return {"financialYear": fy, "threshold": deal_terms.TDS_194R_THRESHOLD, "rows": rows,
                "total": round(sum(x["given"] for x in rows), 2), "note": note}

    @r.get("/compliance/barter-194r/check")
    async def barter_check(creatorProfileId: str, value: float = Query(ge=0), user=Depends(get_current_user)):
        """Before a business sends a barter request: how much it has given this creator this year, and whether this one crosses Rs 20,000."""
        if user.get("role") != "business":
            raise HTTPException(status_code=403, detail="Only businesses can check this")
        rows = await barter_rows(user, current_fy())
        row = next((x for x in rows if x["profileId"] == creatorProfileId), None)
        given = row["given"] if row else 0.0
        pending = row["pending"] if row else 0.0
        t = deal_terms.TDS_194R_THRESHOLD
        after = round(given + pending + value, 2)
        return {"financialYear": current_fy(), "threshold": t, "given": given, "pending": pending, "afterThis": after,
                "crosses": after > t, "alreadyOver": given > t}

    return r
