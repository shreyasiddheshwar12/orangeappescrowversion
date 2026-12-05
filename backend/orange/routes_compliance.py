"""Routes for partnership-ad codes, the pay-per-redemption bonus and the Section 194R barter tracker."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from . import deal_terms, ledger

AD_CODE_STATES = ["paid", "in_progress", "link_submitted", "revision_requested", "link_verified", "completed"]
GIVEN_STATES = ["paid", "in_progress", "link_submitted", "revision_requested", "link_verified", "completed", "disputed"]
PENDING_STATES = ["requested", "accepted", "payment_pending"]


class AdCode(BaseModel):
    code: str = Field(min_length=4, max_length=200)


def build_router(*, get_db: Callable, get_current_user: Callable, brand_user_id: Callable, creator_user_id: Callable,
                 transfer_to_creator: Optional[Callable] = None, refund_to_brand: Optional[Callable] = None, commission_percent: float = 10) -> APIRouter:
    r = APIRouter()

    # --- Pay per redeemed offer -------------------------------------------
    async def counted_redemptions(c: dict) -> int:
        """Counter redemptions of this collaboration's code between payment and the end of the window."""
        db = get_db()
        t = await db.tracking_links.find_one({"campaignId": c["id"]}, {"_id": 0, "id": 1})
        if not t:
            return 0
        q: dict = {"trackingId": t["id"], "type": "redeem"}
        window: dict = {}
        if c.get("paymentVerifiedAt"):
            window["$gte"] = c["paymentVerifiedAt"]
        if c.get("bonusWindowEndsAt"):
            window["$lt"] = c["bonusWindowEndsAt"]
        if window:
            q["createdAt"] = window
        return await db.attribution_events.count_documents(q)

    async def bonus_view(c: dict) -> dict:
        n = await counted_redemptions(c)
        split = deal_terms.bonus_split(n, c["perRedemption"], c["redemptionCap"], c["bonusPool"], commission_percent)
        now = datetime.now(timezone.utc).isoformat()
        return {"perRedemption": c["perRedemption"], "redemptionCap": c["redemptionCap"], "bonusPool": c["bonusPool"],
                "status": c.get("bonusStatus") or "not_started", "windowEndsAt": c.get("bonusWindowEndsAt"),
                "windowOver": bool(c.get("bonusWindowEndsAt")) and now >= c["bonusWindowEndsAt"],
                "redemptions": n, **split}

    async def bonus_campaign(campaign_id: str, user: dict) -> dict:
        c = await get_db().campaigns.find_one({"id": campaign_id}, {"_id": 0})
        if not c:
            raise HTTPException(status_code=404, detail="Campaign not found")
        if user["id"] not in (brand_user_id(c), creator_user_id(c)):
            raise HTTPException(status_code=403, detail="Access denied")
        if not c.get("bonusPool"):
            raise HTTPException(status_code=400, detail="This collaboration doesn't pay per redemption")
        return c

    @r.get("/campaigns/{campaign_id}/bonus")
    async def bonus(campaign_id: str, user=Depends(get_current_user)):
        c = await bonus_campaign(campaign_id, user)
        if c.get("bonusStatus") == "settled":
            return {**await bonus_view(c), "redemptions": c["bonusRedemptions"], "counted": c["bonusRedemptions"],
                    "creatorAmount": c["bonusCreatorAmount"], "refund": c["bonusRefund"]}
        return await bonus_view(c)

    @r.post("/campaigns/{campaign_id}/bonus/settle")
    async def settle_bonus(campaign_id: str, user=Depends(get_current_user)):
        """Pay the creator for counted redemptions and refund the rest of the pool to the business.
        The business can settle any time after completing; the creator can once the window has ended."""
        db = get_db()
        c = await bonus_campaign(campaign_id, user)
        if c.get("bonusStatus") != "counting":
            raise HTTPException(status_code=400, detail="The bonus is settled after the collaboration is completed" if not c.get("bonusStatus") else "The bonus is already settled")
        view = await bonus_view(c)
        if user["id"] == creator_user_id(c) and not view["windowOver"]:
            raise HTTPException(status_code=400, detail="You can claim the bonus once the redemption window ends, or the business can settle it sooner")
        # Claim the settlement so two clicks can't pay twice.
        if not await db.campaigns.find_one_and_update({"id": campaign_id, "bonusStatus": "counting"}, {"$set": {"bonusStatus": "settling"}}):
            raise HTTPException(status_code=409, detail="The bonus is already being settled")
        try:
            paid = await transfer_to_creator(c, view["creatorAmount"]) if view["creatorAmount"] > 0 else {"released": False, "amount": 0, "reason": "nothing_earned"}
            back = await refund_to_brand(c, view["refund"]) if view["refund"] > 0 else {"refunded": False, "amount": 0}
        except Exception:
            await db.campaigns.update_one({"id": campaign_id}, {"$set": {"bonusStatus": "counting"}})
            raise
        mode = c.get("paymentProvider", "razorpay")
        pid = c.get("razorpayPaymentId")
        meta = {"kind": "redemption bonus", "redemptions": view["counted"]}
        if view["creatorAmount"] > 0:
            await ledger.record(db, campaign_id=campaign_id, entry_type="payout_released" if paid["released"] else "payout_pending", amount=view["creatorAmount"], provider=mode, payment_id=pid,
                                meta={**meta, "transferId": paid.get("transferId"), "reason": paid.get("reason")})
            await ledger.record(db, campaign_id=campaign_id, entry_type="commission", amount=view["commission"], provider=mode, payment_id=pid, meta=meta)
        if view["refund"] > 0:
            await ledger.record(db, campaign_id=campaign_id, entry_type="refund", amount=view["refund"], provider=mode, payment_id=pid, meta={**meta, "refundId": back.get("refundId")})
        now = datetime.now(timezone.utc).isoformat()
        await db.campaigns.update_one({"id": campaign_id}, {"$set": {
            "bonusStatus": "settled", "bonusRedemptions": view["counted"], "bonusCreatorAmount": view["creatorAmount"], "bonusRefund": view["refund"],
            "bonusPayoutStatus": "released" if paid.get("released") else ("pending" if view["creatorAmount"] > 0 else None), "bonusSettledAt": now, "updatedAt": now}})
        simulated = " (simulated payment, no money moved)" if mode == "simulated" else ""
        return {**view, "status": "settled", "payoutReleased": bool(paid.get("released")),
                "message": f"Bonus settled: {view['counted']} redemptions, creator receives Rs {view['creatorAmount']:,.0f}, Rs {view['refund']:,.0f} back to the business.{simulated}"}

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
