"""HTTP API for Orange DNA (identity) and the paid identity reveal."""
from __future__ import annotations

from typing import Callable, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from orange import hardening
from . import identity, naming, reveal

dna_limit = hardening.RateLimit("dna", 60, 60)
reveal_limit = hardening.RateLimit("reveal", 30, 60)
hardening.ALL_LIMITS = tuple(hardening.ALL_LIMITS) + (dna_limit, reveal_limit)


class Choices(BaseModel):
    interests: List[str] = Field(default_factory=list, max_length=naming.MAX_INTERESTS)
    personality: List[str] = Field(default_factory=list, max_length=naming.MAX_PERSONALITIES)
    customInterest: Optional[str] = None


class SuggestRequest(Choices):
    round: int = Field(0, ge=0, le=500)


class ClaimRequest(Choices):
    username: str = Field(..., min_length=1, max_length=32)


class VisibilityRequest(BaseModel):
    showRealName: Optional[bool] = None
    showInstagram: Optional[bool] = None
    showProfilePhoto: Optional[bool] = None


class DecisionRequest(BaseModel):
    decision: Literal["approve", "decline"]


def _http(exc: Exception) -> HTTPException:
    return HTTPException(status_code=getattr(exc, "status_code", 400), detail=str(exc))


def build_router(*, get_db: Callable, get_current_user: Callable, brand_user_id: Callable, creator_user_id: Callable, refund: Callable) -> APIRouter:
    r = APIRouter()

    # ---------- Orange DNA ----------
    @r.get("/dna/options")
    async def options():
        return {
            "interests": [{"id": k, "label": v} for k, v in naming.INTERESTS.items()],
            "personality": [{"id": k, "label": v} for k, v in naming.PERSONALITIES.items()],
            "maxInterests": naming.MAX_INTERESTS, "maxPersonality": naming.MAX_PERSONALITIES,
            "usernameChangeCooldownDays": identity.USERNAME_CHANGE_COOLDOWN_DAYS,
        }

    @r.get("/dna/me")
    async def me(user=Depends(get_current_user)):
        return {"identity": identity.public_view(await identity.get(get_db(), user["id"]))}

    @r.post("/dna/suggestions", dependencies=[Depends(dna_limit)])
    async def suggestions(body: SuggestRequest, user=Depends(get_current_user)):
        try:
            names = await identity.suggest(get_db(), user, body.interests, body.personality, round_no=body.round, custom_interest=body.customInterest)
        except identity.IdentityError as exc:
            raise _http(exc)
        return {"suggestions": names, "round": body.round}

    @r.get("/dna/availability", dependencies=[Depends(dna_limit)])
    async def availability(username: str = Query(..., max_length=32), user=Depends(get_current_user)):
        ok, reason = await identity.availability(get_db(), username.strip(), user=user)
        own = await identity.get(get_db(), user["id"])
        if own and own["usernameLower"] == username.strip().lower():
            ok, reason = True, None
        return {"username": username.strip(), "available": ok, "reason": reason}

    @r.post("/dna/claim", dependencies=[Depends(dna_limit)])
    async def claim(body: ClaimRequest, user=Depends(get_current_user)):
        try:
            doc = await identity.claim(get_db(), user, body.username, body.interests, body.personality, body.customInterest)
        except identity.IdentityError as exc:
            raise _http(exc)
        return {"identity": identity.public_view(doc)}

    @r.patch("/dna/me")
    async def update_traits(body: Choices, user=Depends(get_current_user)):
        try:
            doc = await identity.update_traits(get_db(), user, body.interests, body.personality, body.customInterest)
        except identity.IdentityError as exc:
            raise _http(exc)
        return {"identity": identity.public_view(doc)}

    @r.put("/dna/visibility")
    async def visibility(body: VisibilityRequest, user=Depends(get_current_user)):
        try:
            doc = await identity.set_visibility(get_db(), user, body.model_dump(exclude_none=True))
        except identity.IdentityError as exc:
            raise _http(exc)
        return {"identity": identity.public_view(doc)}

    # ---------- Identity reveal ----------
    async def load(campaign_id: str, user: dict) -> dict:
        c = await get_db().campaigns.find_one({"id": campaign_id}, {"_id": 0})
        # Same answer for "missing" and "not yours", so ids can't be probed.
        if not c or user["id"] not in (c.get("senderUserId"), c.get("receiverUserId")):
            raise HTTPException(status_code=404, detail="Collaboration not found")
        return c

    @r.get("/reveal/campaigns/{campaign_id}", dependencies=[Depends(reveal_limit)])
    async def reveal_status(campaign_id: str, user=Depends(get_current_user)):
        c = await load(campaign_id, user)
        return reveal.view(c, creator_user_id(c) == user["id"])

    @r.post("/reveal/campaigns/{campaign_id}/decision", dependencies=[Depends(reveal_limit)])
    async def decide(campaign_id: str, body: DecisionRequest, user=Depends(get_current_user)):
        c = await load(campaign_id, user)
        if creator_user_id(c) != user["id"]:
            raise HTTPException(status_code=403, detail="Only the creator can answer a reveal request")
        try:
            c = await reveal.decide(get_db(), c, approve=body.decision == "approve", actor=user, refund=refund)
        except reveal.RevealError as exc:
            raise _http(exc)
        return reveal.view(c, True)

    @r.get("/reveal/campaigns/{campaign_id}/identity", dependencies=[Depends(reveal_limit)])
    async def revealed_identity(campaign_id: str, user=Depends(get_current_user)):
        """The creator's authorised identity, for the brand on this collaboration only."""
        db = get_db()
        c = await load(campaign_id, user)
        if brand_user_id(c) != user["id"]:
            raise HTTPException(status_code=403, detail="Only the brand on this collaboration can view the revealed identity")
        if reveal.derive_state(c) != reveal.UNLOCKED or c.get("paymentStatus") != "paid" or c.get("revealConsent") != "granted":
            await reveal.audit(db, c, "identity_access_denied", actor=user, meta={"state": reveal.derive_state(c)})
            raise HTTPException(status_code=403, detail="Identity is locked until payment is verified and the creator agrees")
        cuid = creator_user_id(c)
        profile = await db.creator_profiles.find_one({"userId": cuid}, {"_id": 0}) or {}
        ident = await identity.get(db, cuid) or {}
        vis = ident.get("visibility") or identity.DEFAULT_VISIBILITY
        ig = (profile.get("instagramUsername") or "").lstrip("@") or None
        shared = {
            "orangeUsername": ident.get("username"),
            "realName": profile.get("name") if vis.get("showRealName") else None,
            "instagramUsername": ig if vis.get("showInstagram") else None,
            "instagramUrl": f"https://instagram.com/{ig}" if ig and vis.get("showInstagram") else None,
            "profilePhotoUrl": profile.get("profilePhotoUrl") if vis.get("showProfilePhoto") else None,
        }
        await reveal.audit(db, c, "identity_viewed", actor=user, meta={"fields": [k for k, v in shared.items() if v]})
        return {"campaignId": c["id"], "state": reveal.UNLOCKED, "revealedAt": c.get("revealedAt"), "identity": shared,
                "hidden": [k for k, flag in (("realName", "showRealName"), ("instagramUsername", "showInstagram"), ("profilePhotoUrl", "showProfilePhoto")) if not vis.get(flag)]}

    @r.get("/reveal/requests")
    async def my_requests(user=Depends(get_current_user)):
        """Creator: every collaboration with its reveal state, newest first, pending answers on top."""
        db = get_db()
        items = await db.campaigns.find({"$or": [{"receiverUserId": user["id"]}, {"senderUserId": user["id"]}]}, {"_id": 0}).sort("createdAt", -1).to_list(200)
        out = []
        for c in items:
            is_creator = creator_user_id(c) == user["id"]
            row = reveal.view(c, is_creator)
            # Each side stays anonymous to the other until the reveal.
            if c.get("identityUnlocked"):
                other_name = c["senderName"] if c.get("receiverUserId") == user["id"] else c["receiverName"]
            else:
                other_name = "Brand" if is_creator else (c.get("creatorOrangeName") or "Creator")
            out.append({**row, "status": c.get("status"), "campaignType": c.get("campaignType"), "amount": c.get("escrowAmount") or c.get("barterFee") or 0,
                        "deliverables": c.get("deliverables", ""), "counterpart": other_name, "createdAt": c.get("createdAt")})
        out.sort(key=lambda x: (not x.get("needsYourAnswer", False)))
        return {"items": out}

    @r.get("/reveal/access-log")
    async def access_log(user=Depends(get_current_user)):
        """Creator: which brands have accessed your identity, and when."""
        db = get_db()
        if user.get("role") != "creator":
            raise HTTPException(status_code=403, detail="Only creators have an identity access log")
        # Only events where the brand actually had access: the unlock itself and each later view.
        events = await db.identity_reveal_audit.find({"creatorUserId": user["id"], "$or": [{"event": "identity_viewed"}, {"toState": reveal.UNLOCKED}]}, {"_id": 0}).sort("at", -1).to_list(200)
        brand_ids = list({e["brandUserId"] for e in events})
        brands = {b["userId"]: b.get("brandName") for b in await db.brand_profiles.find({"userId": {"$in": brand_ids}}, {"_id": 0, "userId": 1, "brandName": 1}).to_list(None)}
        return {"items": [{"campaignId": e["campaignId"], "event": e["event"], "toState": e.get("toState"), "at": e["at"],
                           "brand": brands.get(e["brandUserId"], "Brand"), "fields": (e.get("meta") or {}).get("fields", [])} for e in events]}

    @r.post("/reveal/campaigns/{campaign_id}/retry-refund")
    async def retry_refund(campaign_id: str, user=Depends(get_current_user)):
        if not user.get("isAdmin"):
            raise HTTPException(status_code=403, detail="Admin access required")
        db = get_db()
        c = await db.campaigns.find_one({"id": campaign_id}, {"_id": 0})
        if not c:
            raise HTTPException(status_code=404, detail="Collaboration not found")
        c = await reveal.process_refund(db, c, refund=refund)
        return {"state": reveal.derive_state(c), "refundId": c.get("revealRefundId"), "error": c.get("revealRefundError")}

    return r
