"""Revision rounds: the brand can ask for changes after reviewing submitted content.

The first 2 rounds are included in every collaboration. From round 3 the brand pays
the creator a small fee for each extra round, paid into Orange when the brand asks for
it and released to the creator with the main payout. A collaboration allows at most 5
rounds; after that the brand approves the content or reports a problem.

Fewer rounds is better for the creator: the TrustScore counts how many rounds each
completed collaboration needed (see ``trust.py``).
"""
from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import ledger

FREE_ROUNDS = 2
MAX_ROUNDS = 5
FEE_PERCENT = 10      # of the creator's fee (or the barter value)
MIN_FEE = 250         # rupees
REVIEW_STATE = "link_submitted"
REVISION_STATE = "revision_requested"


class RevisionRequest(BaseModel):
    feedback: str = Field(min_length=10, max_length=2000)


def fee_for(c: dict) -> float:
    """Price of one paid round: 10% of the creator's fee (barter: of the product value), at least Rs 250, in steps of Rs 50."""
    if c.get("revisionFee"):
        return float(c["revisionFee"])
    base = (c.get("budget") or 0) if c.get("campaignType") == "paid" else (c.get("productValue") or 0)
    return float(max(MIN_FEE, math.floor(base * FEE_PERCENT / 100 / 50 + 0.5) * 50))


def round_score(rounds: int) -> float:
    """TrustScore credit for one collaboration: approved first time 1.0, one round 0.75, two 0.5, more than two 0."""
    return {0: 1.0, 1: 0.75, 2: 0.5}.get(rounds, 0.0)


def policy(c: dict) -> dict:
    used = len(c.get("revisions") or [])
    fee = fee_for(c)
    next_paid = used >= FREE_ROUNDS
    return {
        "freeRounds": FREE_ROUNDS,
        "maxRounds": MAX_ROUNDS,
        "used": used,
        "freeLeft": max(0, FREE_ROUNDS - used),
        "fee": fee,
        "nextRound": used + 1 if used < MAX_ROUNDS else None,
        "nextIsPaid": next_paid,
        "nextFee": fee if next_paid else 0,
        "canRequest": c.get("status") == REVIEW_STATE and used < MAX_ROUNDS,
        "paidTotal": round(sum(r.get("fee", 0) for r in c.get("revisions") or [] if r.get("paid")), 2),
    }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def open_round(db, c: dict, feedback: str, *, paid: bool = False, fee: float = 0, commission_percent: float = 10,
                     payment_id: Optional[str] = None, provider: Optional[str] = None) -> Optional[dict]:
    """Send the content back to the creator. Returns the updated campaign, or None if it is no longer in review."""
    used = len(c.get("revisions") or [])
    commission = round(fee * commission_percent / 100, 2) if paid else 0
    entry = {
        "round": used + 1, "feedback": feedback.strip(), "requestedAt": _now(), "paid": paid,
        "fee": fee if paid else 0, "commission": commission, "creatorAmount": round(fee - commission, 2) if paid else 0,
        "paymentId": payment_id, "provider": provider, "previousLink": c.get("contentLink"),
        "resubmittedAt": None, "resubmittedLink": None, "payoutStatus": None,
    }
    now = _now()
    # Only if nobody changed it meanwhile: still in review with the same number of rounds.
    return await db.campaigns.find_one_and_update(
        {"id": c["id"], "status": REVIEW_STATE, "$or": [{"revisions": {"$size": used}}] + ([{"revisions": {"$exists": False}}] if used == 0 else [])},
        {"$set": {"status": REVISION_STATE, "linkVerified": False, "updatedAt": now},
         "$push": {"revisions": entry, "statusHistory": {"status": REVISION_STATE, "at": now}}},
    )


def build_router(*, get_db: Callable, get_current_user: Callable, brand_user_id: Callable, active_provider: Callable,
                 commission_percent: float = 10) -> APIRouter:
    r = APIRouter()

    async def brand_campaign(campaign_id: str, user: dict) -> dict:
        c = await get_db().campaigns.find_one({"id": campaign_id}, {"_id": 0})
        if not c:
            raise HTTPException(status_code=404, detail="Campaign not found")
        if brand_user_id(c) != user["id"]:
            raise HTTPException(status_code=403, detail="Only the brand can ask for changes")
        p = policy(c)
        if c["status"] != REVIEW_STATE:
            raise HTTPException(status_code=400, detail="You can ask for changes while the content is waiting for your review")
        if not p["canRequest"]:
            raise HTTPException(status_code=400, detail=f"This collaboration has used all {MAX_ROUNDS} revision rounds. Approve the content or report a problem.")
        return c

    @r.get("/campaigns/{campaign_id}/revisions")
    async def get_revisions(campaign_id: str, user=Depends(get_current_user)):
        c = await get_db().campaigns.find_one({"id": campaign_id}, {"_id": 0})
        if not c:
            raise HTTPException(status_code=404, detail="Campaign not found")
        if user["id"] not in (c["senderUserId"], c["receiverUserId"]):
            raise HTTPException(status_code=403, detail="Access denied")
        return {"policy": policy(c), "revisions": c.get("revisions") or []}

    @r.post("/campaigns/{campaign_id}/request-revision")
    async def request_revision(campaign_id: str, body: RevisionRequest, user=Depends(get_current_user)):
        """A free round. Once the free rounds are used, the brand pays through /payments/campaigns/{id}/revision-order."""
        c = await brand_campaign(campaign_id, user)
        p = policy(c)
        if p["nextIsPaid"]:
            raise HTTPException(status_code=402, detail=f"You've used your {FREE_ROUNDS} free revision rounds. Round {p['nextRound']} costs Rs {p['fee']:,.0f}, paid to the creator.")
        if not await open_round(get_db(), c, body.feedback):
            raise HTTPException(status_code=409, detail="This collaboration just changed. Refresh and try again.")
        left = p["freeLeft"] - 1
        return {"success": True, "status": REVISION_STATE, "round": p["nextRound"], "paid": False,
                "message": f"Sent to the creator. {left} free round{'s' if left != 1 else ''} left." if left else "Sent to the creator. That was your last free round."}

    @r.post("/payments/campaigns/{campaign_id}/revision-order")
    async def revision_order(campaign_id: str, body: RevisionRequest, user=Depends(get_current_user)):
        """Start checkout for a paid round. The round opens when the payment is verified."""
        db = get_db()
        c = await brand_campaign(campaign_id, user)
        p = policy(c)
        if not p["nextIsPaid"]:
            raise HTTPException(status_code=400, detail="This round is free. Ask for changes without paying.")
        provider = active_provider()
        amount = p["fee"]
        order = await provider.create_order(int(round(amount * 100)), f"orange_rev_{campaign_id[:8]}_{p['nextRound']}_{int(datetime.now(timezone.utc).timestamp())}",
                                            {"campaign_id": campaign_id, "payment_type": "revision_fee", "round": p["nextRound"]})
        now = _now()
        await db.payments.update_many({"campaignId": campaign_id, "paymentType": "revision_fee", "status": {"$in": ["created", "pending"]}}, {"$set": {"status": "superseded", "updatedAt": now}})
        await db.payments.insert_one({"id": str(uuid.uuid4()), "campaignId": campaign_id, "userId": user["id"], "amount": amount, "amountPaise": order["amount"],
                                      "paymentType": "revision_fee", "round": p["nextRound"], "feedback": body.feedback.strip(), "status": "created",
                                      "mode": provider.name, "orderId": order["id"], "razorpayOrderId": order["id"], "createdAt": now, "updatedAt": now})
        return {"success": True, "provider": provider.name, "checkout": provider.checkout, "simulated": provider.name == "simulated", "keyId": provider.public_key,
                "orderId": order["id"], "amount": order["amount"], "currency": "INR", "campaignId": campaign_id, "round": p["nextRound"],
                "name": "Orange", "description": f"Extra revision round {p['nextRound']}", "prefill": {"email": user.get("email", "")}}

    return r


async def finalize_paid_round(db, c: dict, record: dict, payment_id: str, *, refund: Callable, commission_percent: float = 10) -> dict:
    """Called once a revision-fee payment is verified (by the browser or the webhook)."""
    now = _now()
    mode = record.get("mode", "razorpay")
    simulated = " (simulated payment, no money moved)" if mode == "simulated" else ""
    claimed = await db.payments.find_one_and_update({"id": record["id"], "status": {"$ne": "paid"}},
                                                    {"$set": {"status": "paid", "razorpayPaymentId": payment_id, "providerPaymentId": payment_id, "signatureVerified": True, "paidAt": now, "updatedAt": now}})
    if not claimed:
        return {"success": True, "status": c["status"], "message": "Payment already verified"}
    updated = await open_round(db, c, record.get("feedback") or "", paid=True, fee=record["amount"], commission_percent=commission_percent, payment_id=payment_id, provider=mode)
    if not updated:
        # The content was approved (or the round taken) while the brand was paying: give the money back.
        back = await refund(mode, payment_id, record["amount"], c)
        await db.payments.update_one({"id": record["id"]}, {"$set": {"status": "refunded", "refundId": back.get("id"), "updatedAt": _now()}})
        return {"success": False, "status": c["status"], "refunded": True,
                "message": f"This collaboration changed while you were paying, so the revision fee was refunded.{simulated}"}
    await ledger.record(db, campaign_id=c["id"], entry_type="funded", amount=record["amount"], provider=mode, payment_id=payment_id,
                        meta={"heldFor": f"revision round {record.get('round')}", "kind": "revision fee"})
    return {"success": True, "status": REVISION_STATE, "round": record.get("round"), "paid": True, "provider": mode, "simulated": mode == "simulated",
            "message": f"Paid Rs {record['amount']:,.0f} for revision round {record.get('round')}. Sent to the creator.{simulated}"}


async def release_fees(db, c: dict, transfer: Callable) -> list:
    """At completion: pay the creator their share of each paid round. Returns the rounds that were paid out."""
    out = []
    revisions = c.get("revisions") or []
    for i, rv in enumerate(revisions):
        if not rv.get("paid") or rv.get("payoutStatus") == "released" or not rv.get("creatorAmount"):
            continue
        result = await transfer({**c, "razorpayPaymentId": rv.get("paymentId"), "paymentProvider": rv.get("provider") or c.get("paymentProvider", "razorpay")}, rv["creatorAmount"])
        mode = rv.get("provider") or c.get("paymentProvider", "razorpay")
        meta = {"kind": "revision fee", "round": rv["round"], "transferId": result.get("transferId"), "reason": result.get("reason")}
        await ledger.record(db, campaign_id=c["id"], entry_type="payout_released" if result["released"] else "payout_pending", amount=rv["creatorAmount"], provider=mode, payment_id=rv.get("paymentId"), meta=meta)
        await ledger.record(db, campaign_id=c["id"], entry_type="commission", amount=rv.get("commission", 0), provider=mode, payment_id=rv.get("paymentId"), meta={"kind": "revision fee", "round": rv["round"]})
        status = "released" if result["released"] else "pending"
        await db.campaigns.update_one({"id": c["id"]}, {"$set": {f"revisions.{i}.payoutStatus": status}})
        out.append({"round": rv["round"], "amount": rv["creatorAmount"], "status": status})
    return out


async def mark_resubmitted(db, c: dict, link: str) -> None:
    revisions = c.get("revisions") or []
    if c.get("status") == REVISION_STATE and revisions:
        i = len(revisions) - 1
        await db.campaigns.update_one({"id": c["id"]}, {"$set": {f"revisions.{i}.resubmittedAt": _now(), f"revisions.{i}.resubmittedLink": link}})
