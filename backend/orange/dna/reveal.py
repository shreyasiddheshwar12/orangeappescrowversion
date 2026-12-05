"""Paid identity reveal: a state machine on each collaboration, plus an audit log.

A brand sees a creator's real identity only when BOTH are true for that collaboration:
  1. the payment was verified on the backend (provider signature plus a server-side fetch, or a signed webhook), and
  2. the creator consented to the reveal.

States and transitions
  ANONYMOUS               -> PAYMENT_PENDING (creator accepts the request), DECLINED (creator declines it)
  PAYMENT_PENDING         -> UNLOCKED (payment verified, consent already given)
                          -> CREATOR_CONSENT_PENDING (payment verified, consent not given yet)
                          -> DECLINED (creator declines the reveal before payment, or the collaboration ends unpaid)
  CREATOR_CONSENT_PENDING -> UNLOCKED (creator approves)
                          -> REFUND_PENDING (creator declines before any work: the payment goes back)
                          -> DECLINED (creator declines after work started: the collaboration continues anonymously)
  REFUND_PENDING          -> REFUNDED (the provider confirms the refund)
  UNLOCKED, DECLINED, REFUNDED are final.

Every transition is a conditional update on the current state, so repeated requests, duplicate webhooks
and races can't apply a transition twice or skip a step. `identityUnlocked` on the campaign mirrors
UNLOCKED, so existing code that reads it keeps working.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

ANONYMOUS = "ANONYMOUS"
PAYMENT_PENDING = "PAYMENT_PENDING"
CREATOR_CONSENT_PENDING = "CREATOR_CONSENT_PENDING"
UNLOCKED = "UNLOCKED"
DECLINED = "DECLINED"
REFUND_PENDING = "REFUND_PENDING"
REFUNDED = "REFUNDED"

STATES = (ANONYMOUS, PAYMENT_PENDING, CREATOR_CONSENT_PENDING, UNLOCKED, DECLINED, REFUND_PENDING, REFUNDED)
TRANSITIONS: dict[str, set[str]] = {
    ANONYMOUS: {PAYMENT_PENDING, DECLINED},
    PAYMENT_PENDING: {UNLOCKED, CREATOR_CONSENT_PENDING, DECLINED},
    CREATOR_CONSENT_PENDING: {UNLOCKED, REFUND_PENDING, DECLINED},
    REFUND_PENDING: {REFUNDED},
    UNLOCKED: set(),
    DECLINED: set(),
    REFUNDED: set(),
}
FINAL = {UNLOCKED, DECLINED, REFUNDED}
# Work has not started yet, so declining the reveal cancels the collaboration and refunds the brand.
REFUNDABLE_STATUSES = {"paid"}


class RevealError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def can_transition(src: str, dst: str) -> bool:
    return dst in TRANSITIONS.get(src, set())


def derive_state(c: dict) -> str:
    """State for collaborations created before Orange DNA, which have no revealState yet."""
    if c.get("revealState") in STATES:
        return c["revealState"]
    # Before Orange DNA, payment alone unlocked identity and nobody asked the creator. Only a recorded
    # consent counts as a reveal; otherwise a paid collaboration waits for the creator's answer.
    if c.get("identityUnlocked") and c.get("revealConsent") == "granted":
        return UNLOCKED
    if c.get("status") == "requested":
        return ANONYMOUS
    if c.get("status") == "cancelled":
        return DECLINED
    if c.get("paymentStatus") == "paid":
        return CREATOR_CONSENT_PENDING
    return PAYMENT_PENDING


async def audit(db, c: dict, event: str, *, actor: dict | None, src: str | None = None, dst: str | None = None, meta: dict | None = None) -> None:
    from_brand = c.get("senderType") == "business"
    await db.identity_reveal_audit.insert_one({
        "id": str(uuid.uuid4()),
        "campaignId": c["id"],
        "brandUserId": c["senderUserId"] if from_brand else c["receiverUserId"],
        "creatorUserId": c["receiverUserId"] if from_brand else c["senderUserId"],
        "event": event, "fromState": src, "toState": dst,
        "actorUserId": (actor or {}).get("id"), "actorRole": (actor or {}).get("role", "system"),
        "meta": meta or {}, "at": _now(),
    })


async def transition(db, c: dict, dst: str, *, actor: dict | None, event: str, extra: dict | None = None, meta: dict | None = None) -> dict | None:
    """Move from the campaign's current state to dst. Returns the updated campaign, or None if another
    request already moved it (the caller then treats the call as a repeat)."""
    src = derive_state(c)
    if src == dst:
        return None
    if not can_transition(src, dst):
        raise RevealError(f"Can't move identity reveal from {src} to {dst}.", 409)
    stored = {"revealState": src} if c.get("revealState") in STATES else {"revealState": {"$exists": False}}
    update = {"revealState": dst, "identityUnlocked": dst == UNLOCKED, "revealUpdatedAt": _now(), **(extra or {})}
    if dst == UNLOCKED:
        update["revealedAt"] = _now()
    res = await db.campaigns.update_one({"id": c["id"], **stored}, {"$set": update})
    if not res.modified_count:
        return None
    await audit(db, c, event, actor=actor, src=src, dst=dst, meta=meta)
    return await db.campaigns.find_one({"id": c["id"]}, {"_id": 0})


async def on_request_answered(db, c: dict, *, accepted: bool, consent: bool | None, actor: dict) -> None:
    if accepted:
        extra = {"revealConsent": "granted" if consent else None, "revealConsentAt": _now() if consent else None}
        await transition(db, c, PAYMENT_PENDING, actor=actor, event="request_accepted", extra=extra, meta={"consent": bool(consent)})
    else:
        await transition(db, c, DECLINED, actor=actor, event="request_declined", extra={"revealConsent": "declined", "revealConsentAt": _now()})


async def on_payment_verified(db, c: dict) -> dict:
    """Called only from the backend payment path, after the provider confirmed the payment."""
    state = derive_state(c)
    if state == ANONYMOUS:
        # Older flows could reach payment without passing through accept. Never unlock on payment alone.
        c = await transition(db, c, PAYMENT_PENDING, actor=None, event="payment_started") or await db.campaigns.find_one({"id": c["id"]}, {"_id": 0})
        state = derive_state(c)
    if state != PAYMENT_PENDING:
        return c
    dst = UNLOCKED if c.get("revealConsent") == "granted" else CREATOR_CONSENT_PENDING
    return await transition(db, c, dst, actor=None, event="payment_verified") or c


async def on_cancelled_unpaid(db, c: dict, actor: dict | None) -> None:
    if derive_state(c) in (ANONYMOUS, PAYMENT_PENDING):
        await transition(db, c, DECLINED, actor=actor, event="collaboration_cancelled")


async def decide(db, c: dict, *, approve: bool, actor: dict, refund) -> dict:
    """The creator approves or declines. Before payment this records consent for later; after payment it
    unlocks, or declines (refunding when no work has started). Repeating the same answer is harmless."""
    state = derive_state(c)
    if state in FINAL or state == REFUND_PENDING:
        if (approve and state == UNLOCKED) or (not approve and state in (DECLINED, REFUND_PENDING, REFUNDED)):
            return c  # same answer again
        raise RevealError("This reveal request has already been answered.", 409)
    if state == ANONYMOUS:
        raise RevealError("Accept the collaboration request first.", 409)

    if state == PAYMENT_PENDING:
        if approve:
            if c.get("revealConsent") != "granted":
                await db.campaigns.update_one({"id": c["id"], "revealState": PAYMENT_PENDING}, {"$set": {"revealConsent": "granted", "revealConsentAt": _now()}})
                await audit(db, c, "consent_granted", actor=actor, src=state, dst=state)
            return await db.campaigns.find_one({"id": c["id"]}, {"_id": 0})
        updated = await transition(db, c, DECLINED, actor=actor, event="consent_declined",
                                   extra={"revealConsent": "declined", "revealConsentAt": _now(), "status": "cancelled", "updatedAt": _now()})
        if updated:
            await db.campaigns.update_one({"id": c["id"]}, {"$push": {"statusHistory": {"status": "cancelled", "at": _now(), "reason": "creator declined identity reveal"}}})
        return updated or await db.campaigns.find_one({"id": c["id"]}, {"_id": 0})

    # CREATOR_CONSENT_PENDING: payment is already verified.
    if approve:
        return await transition(db, c, UNLOCKED, actor=actor, event="consent_granted",
                                extra={"revealConsent": "granted", "revealConsentAt": _now()}) or await db.campaigns.find_one({"id": c["id"]}, {"_id": 0})
    if c.get("status") not in REFUNDABLE_STATUSES:
        # Work has started: keep the collaboration going, identity stays hidden, no refund.
        return await transition(db, c, DECLINED, actor=actor, event="consent_declined",
                                extra={"revealConsent": "declined", "revealConsentAt": _now()}) or await db.campaigns.find_one({"id": c["id"]}, {"_id": 0})
    updated = await transition(db, c, REFUND_PENDING, actor=actor, event="consent_declined",
                               extra={"revealConsent": "declined", "revealConsentAt": _now(), "status": "cancelled", "paymentStatus": "refund_pending", "updatedAt": _now()})
    if not updated:
        return await db.campaigns.find_one({"id": c["id"]}, {"_id": 0})
    await db.campaigns.update_one({"id": c["id"]}, {"$push": {"statusHistory": {"status": "cancelled", "at": _now(), "reason": "creator declined identity reveal"}}})
    return await process_refund(db, updated, refund=refund)


async def process_refund(db, c: dict, *, refund) -> dict:
    """Ask the provider to refund the collaboration's verified payment. Safe to call again: a refund that
    already has a provider id is not requested twice."""
    if derive_state(c) != REFUND_PENDING:
        return c
    if c.get("revealRefundId"):
        return c
    payment = await db.payments.find_one({"campaignId": c["id"], "status": "paid", "paymentType": {"$in": ["escrow", "barter_fee"]}}, {"_id": 0})
    if not payment:
        await db.campaigns.update_one({"id": c["id"]}, {"$set": {"revealRefundError": "No verified payment found to refund."}})
        return await db.campaigns.find_one({"id": c["id"]}, {"_id": 0})
    # Claim the refund so two concurrent calls can't both reach the provider.
    claim = await db.campaigns.update_one({"id": c["id"], "revealState": REFUND_PENDING, "revealRefundClaim": {"$exists": False}},
                                          {"$set": {"revealRefundClaim": _now()}})
    if not claim.modified_count:
        return await db.campaigns.find_one({"id": c["id"]}, {"_id": 0})
    try:
        result = await refund(payment.get("mode", "razorpay"), payment.get("providerPaymentId") or payment.get("razorpayPaymentId"), payment["amount"], c)
    except Exception as exc:  # leave it REFUND_PENDING for a retry; never pretend the money moved
        await db.campaigns.update_one({"id": c["id"]}, {"$set": {"revealRefundError": str(exc)[:300]}, "$unset": {"revealRefundClaim": ""}})
        await audit(db, c, "refund_failed", actor=None, src=REFUND_PENDING, dst=REFUND_PENDING, meta={"error": str(exc)[:300]})
        return await db.campaigns.find_one({"id": c["id"]}, {"_id": 0})
    refund_id = result.get("id")
    await db.campaigns.update_one({"id": c["id"]}, {"$set": {"revealRefundId": refund_id, "revealRefundAmount": payment["amount"]}, "$unset": {"revealRefundError": ""}})
    await db.payments.update_one({"id": payment["id"]}, {"$set": {"status": "refund_pending", "refundId": refund_id, "updatedAt": _now()}})
    from orange import ledger
    await ledger.record(db, campaign_id=c["id"], entry_type="refund", amount=payment["amount"], provider=payment.get("mode", "razorpay"),
                        payment_id=payment.get("providerPaymentId"), meta={"refundId": refund_id, "reason": "creator declined identity reveal"})
    # Razorpay answers "processed" or "pending"; pending refunds finish through the refund.processed webhook.
    if result.get("status", "processed") == "processed":
        return await mark_refunded(db, refund_id)
    return await db.campaigns.find_one({"id": c["id"]}, {"_id": 0})


async def mark_refunded(db, refund_id: str) -> dict | None:
    c = await db.campaigns.find_one({"revealRefundId": refund_id}, {"_id": 0})
    if not c:
        return None
    updated = await transition(db, c, REFUNDED, actor=None, event="refund_processed", extra={"paymentStatus": "refunded", "updatedAt": _now()}, meta={"refundId": refund_id})
    if updated:
        await db.payments.update_many({"campaignId": c["id"], "refundId": refund_id}, {"$set": {"status": "refunded", "updatedAt": _now()}})
    return updated or await db.campaigns.find_one({"id": c["id"]}, {"_id": 0})


async def migrate_legacy(db) -> int:
    """Give every collaboration created before Orange DNA an explicit reveal state. Collaborations that
    were unlocked without the creator's consent are locked again (the old value is kept in
    `legacyIdentityUnlocked`) and, when paid, wait for the creator's answer. Safe to run on every start."""
    moved = 0
    for c in await db.campaigns.find({"revealState": {"$exists": False}}, {"_id": 0}).to_list(None):
        state = derive_state(c)
        update = {"revealState": state, "identityUnlocked": state == UNLOCKED}
        if c.get("identityUnlocked") and state != UNLOCKED:
            update["legacyIdentityUnlocked"] = True
        res = await db.campaigns.update_one({"id": c["id"], "revealState": {"$exists": False}}, {"$set": update})
        if res.modified_count:
            moved += 1
            if update.get("legacyIdentityUnlocked"):
                await audit(db, c, "legacy_unlock_revoked", actor=None, src=UNLOCKED, dst=state)
    return moved


def view(c: dict, viewer_is_creator: bool) -> dict:
    """What either party may see about a reveal. Never includes identity fields."""
    state = derive_state(c)
    out = {"campaignId": c["id"], "state": state, "consent": c.get("revealConsent"), "revealedAt": c.get("revealedAt"),
           "paymentVerified": c.get("paymentStatus") in ("paid", "refund_pending", "refunded") or state in (UNLOCKED, CREATOR_CONSENT_PENDING, REFUND_PENDING, REFUNDED),
           "refundAmount": c.get("revealRefundAmount")}
    if viewer_is_creator:
        out["needsYourAnswer"] = state == CREATOR_CONSENT_PENDING or (state == PAYMENT_PENDING and c.get("revealConsent") != "granted")
        out["declineRefunds"] = state == CREATOR_CONSENT_PENDING and c.get("status") in REFUNDABLE_STATUSES
    return out
