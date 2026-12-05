"""Ask Orange: the small "ask me anything" genie that sits in the corner of every page.

It answers any question about Orange from three sources:
- the full rules of the app (fees, deal types, revisions, TrustScore, refunds...), built
  from the same constants the code uses, so the genie never drifts from the app;
- the signed-in person's OWN account: their profile and their collaborations, with
  status, amounts and next step;
- an anonymous overview of the marketplace (how many creators per city and niche,
  typical prices), the same information Find creators already shows.

It never receives another person's name, handle, contact details or earnings: the
other side of a collaboration is described only as "the business" or "the creator".
So it cannot reveal anyone's private identity, however it is asked.

With ANTHROPIC_API_KEY set it answers with the Claude API. Without it, it matches the
question against a short list of written answers, and says which engine replied.
"""
from __future__ import annotations

import re
from typing import Callable, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from . import hardening
from .deal_terms import MAX_REDEMPTION_CAP, REDEMPTION_WINDOW_DAYS, TDS_194R_THRESHOLD
from .growth import llm
from .revisions import FREE_ROUNDS, MAX_ROUNDS, MIN_FEE
from .trust import MIN_COMPLETED

MAX_TURNS = 12


def facts(commission_percent: float) -> str:
    """Everything the genie knows about Orange. Built from the same constants the app uses."""
    return f"""\
Orange is an Indian marketplace where local businesses (cafés, salons, gyms, shops) work with Instagram creators, and the money is protected until the work is done.

How a collaboration works:
1. A business sends a request to a creator (or a creator pitches a business). The other side accepts or declines.
2. The business pays into Orange. Orange holds the money; the creator can see it is there before starting.
3. Chat unlocks. The creator makes the content and submits the link (or, for video-only deals, the file).
4. The business reviews it. It can approve it or ask for changes.
5. On approval the business completes the collaboration and Orange releases the payout to the creator. Both sides rate each other.
Orange keeps a {commission_percent:g}% platform fee from the creator's fee. Payments outside Orange aren't protected, and chat flags phone numbers and emails.

Orange DNA (anonymous identity): every creator is known on Orange by an Orange name such as "Saffyloo" or "Glowrex", not their real name or Instagram handle. Creators pick it from generated names (based on up to 3 interests and 1-2 personality traits) or type their own: letters only, unique, not their Instagram handle, and not a brand name. The first name change is free, then one change every 30 days; old names stay reserved.
Before a reveal, businesses see the Orange name, niche, interests, city, language, followers, measured engagement, rates, portfolio, ratings, completed collaborations and TrustScore. Real name, Instagram, profile photo, email and phone stay hidden.
A reveal shares the creator's identity with that one business only, and only when BOTH are true: the business's payment (paid fee or barter fee) is verified by Orange's server, and the creator agrees. The creator can agree when accepting, or later, and chooses what a reveal shares (real name, Instagram, photo). If a creator declines the reveal after payment but before submitting content, the collaboration is cancelled and the business gets a full refund. If they decline after submitting content, the work continues anonymously with no refund. Other businesses still see the creator anonymously. Creators can see which businesses can view their identity and how often they looked.

Deal types:
- Paid: a fixed fee for a reel, story, post, carousel, bundle or UGC.
- Barter: the creator gets a product or service instead of money, sometimes with a small fee. Under Section 194R, a business that gives one person benefits worth more than Rs {TDS_194R_THRESHOLD:,} in a financial year must deduct TDS; Orange tracks this per creator.
- Pay per redemption: the creator earns a set amount for each customer who redeems their offer code, up to a cap of at most {MAX_REDEMPTION_CAP}. The business funds the maximum up front; redemptions count until {REDEMPTION_WINDOW_DAYS} days after the content is approved and anything not earned goes back to the business.
- Usage rights: creator's post only (no extra), brand may repost (+25%), run as an ad for 30 days (+30%) or 90 days (+50%). Partnership ads need the creator's ad code.
- Video only (UGC): the creator sends the video file and doesn't post it.
Every sponsored post must carry an ASCI disclosure label such as #ad or "Paid partnership"; Orange shows the creator what to write.

Revision rounds: the first {FREE_ROUNDS} rounds of changes are included. From round {FREE_ROUNDS + 1} each extra round costs 10% of the creator's fee (barter: of the product value), at least Rs {MIN_FEE}, paid to the creator. At most {MAX_ROUNDS} rounds; after that the business approves or reports a problem.

Tracking: every paid collaboration gets a coupon code, a short link and a QR code. Customers open the link to see the offer; the business types the code into "Redeem a customer's code" on its Home page. The collaboration shows link visits and codes redeemed.

TrustScore (0-100) is built only from completed work and shows "New" until {MIN_COMPLETED} collaborations are done. Creators: on-time delivery, rating, completion, fewer revision rounds, response time, repeat brands. Businesses: paying reliably, approving quickly, rating from creators, completion.

Growth Assistant (businesses): type a goal and a budget, get a plan and a shortlist of creators with the reason each one matched, then send requests to the ones you pick. Nothing is sent until you approve.

Creators can connect a Business or Creator Instagram account so businesses see real numbers (followers, engagement, reach, audience) in a media kit.

Collaboration statuses, in order: requested (waiting for the other side) -> accepted (business needs to pay) -> paid / in progress (creator is making the content) -> link submitted (business reviews it) -> revision requested (creator makes changes) -> link verified (approved) -> completed (payout released). It can also be declined, cancelled, expired or disputed.

Money and refunds: a business isn't charged until the creator accepts and the business chooses to pay. Payments go through Razorpay (card, UPI, netbanking). The money is held until the business approves the content, then released to the creator minus Orange's fee. If the creator cancels or doesn't deliver, or a dispute is decided for the business, the held amount is refunded to the original payment method, usually in 5 to 7 working days. Once content is approved and the payout released, it can't be refunded. Orange is a marketplace with an escrow-style hold, not a legal escrow service. Creator payouts go to their bank via Razorpay; until a creator's payout account is set up the collaboration shows "payout pending".

Getting started:
- Sign up with an email and pick Creator or Business. Creators set up their profile in 5 steps: basic info, social stats, rates (reel, story, post, carousel, bundle, UGC), profile photo and media gallery, and choose whether they accept paid and/or barter collabs. Businesses set up in 3 steps: brand info, social/website, media.
- Creator dashboard: Home (what needs you now), Opportunities (businesses looking for creators), Collaborations, Earnings, plus profile and TrustScore.
- Business dashboard: Home (including "Redeem a customer's code"), Growth Assistant, Find creators (filter by niche, city, followers, price, barter), Collaborations, My creators (people you've worked with, with Repeat campaign), Payments.

Chat: opens once a collaboration is paid. Messages with phone numbers, emails or payment details are flagged with a reminder that deals outside Orange aren't protected. Moving payments off Orange can get an account suspended.

Content ownership: creators keep ownership. By completing a collaboration the creator lets the business share the content on its own channels, unless both agree otherwise on Orange (usage rights above cover ads).

Privacy: Orange stores account details, profile details, Instagram stats if connected, collaboration records, and an anonymous visit code for offer links (not the IP). It shares data only with services it needs (hosting, database, Razorpay, Instagram, its AI provider) and never sells data. To delete an account, use /contact; the team replies within 2 working days.

Problems: either side can report a problem on a collaboration; an Orange admin reviews disputes and decides whether the money is released or refunded. Help pages: /terms, /privacy, /refunds, /contact.
"""


# ---- The signed-in person's own data, and an anonymous marketplace overview. ----

NEXT_STEP = {
    "creator": {
        "requested": "waiting for a reply (if the business sent it, the creator should accept or decline)",
        "accepted": "waiting for the business to pay",
        "paid": "make the content and submit the link", "in_progress": "make the content and submit the link",
        "link_submitted": "waiting for the business to review the content",
        "revision_requested": "make the requested changes and resubmit",
        "link_verified": "content approved; waiting for the business to complete and release the payout",
        "completed": "done; payout released or pending setup", "disputed": "an Orange admin is reviewing the dispute",
    },
    "business": {
        "requested": "waiting for a reply (if the creator pitched you, accept or decline)",
        "accepted": "pay to start; the money is held by Orange",
        "paid": "the creator is making the content", "in_progress": "the creator is making the content",
        "link_submitted": "review the submitted content: approve it or ask for changes",
        "revision_requested": "the creator is making your changes",
        "link_verified": "complete the collaboration to release the payout, then rate the creator",
        "completed": "done", "disputed": "an Orange admin is reviewing the dispute",
    },
}


def _money(x) -> str:
    try:
        return f"Rs {float(x):,.0f}"
    except (TypeError, ValueError):
        return "-"


async def account_context(db, user: dict) -> str:
    """Only the person's own records. The other side of each collaboration stays unnamed."""
    role, uid = user.get("role"), user["id"]
    lines: list[str] = []
    if role == "creator":
        p = await db.creator_profiles.find_one({"userId": uid}, {"_id": 0}) or {}
        if p:
            prices = ", ".join(f"{k.replace('Price', '')} {_money(p[k])}" for k in ("reelPrice", "storyPrice", "postPrice", "carouselPrice", "bundlePrice", "ugcPrice") if p.get(k))
            dna = await db.orange_identities.find_one({"userId": uid}, {"_id": 0, "username": 1}) or {}
            lines.append(f"Their Orange name: {dna.get('username') or 'not created yet (they can create their Orange DNA from the dashboard)'}.")
            lines.append(f"Their profile: {p.get('name', '')}, {p.get('niche') or ', '.join(p.get('niches') or [])} creator in {p.get('location') or 'no city set'}. Prices: {prices or 'not set'}. "
                         f"Paid collabs {'on' if p.get('paidCollabsEnabled', True) else 'off'}, barter {'on' if p.get('barterEnabled', True) else 'off'}. "
                         f"Instagram {'connected' if p.get('instagramVerified') else 'not connected'}. Rating {p.get('rating') or 'none yet'}.")
        else:
            lines.append("They haven't finished their creator profile yet.")
    elif role == "business":
        p = await db.brand_profiles.find_one({"userId": uid}, {"_id": 0}) or {}
        if p:
            lines.append(f"Their business: {p.get('brandName', '')}, {p.get('industry') or 'no category'} in {p.get('location') or 'no city set'}. "
                         f"Budget {p.get('budgetRange') or p.get('monthlyBudget') or 'not set'}. Barter {'on' if p.get('barterEnabled') else 'off'}. Rating {p.get('rating') or 'none yet'}.")
        else:
            lines.append("They haven't finished their business profile yet.")
    side = "creator" if role == "creator" else "business"
    other = "the business" if side == "creator" else "the creator"
    cs = await db.campaigns.find({"$or": [{"senderUserId": uid}, {"receiverUserId": uid}]}, {"_id": 0}).sort("createdAt", -1).to_list(20)
    if cs:
        lines.append(f"Their collaborations (newest first, {len(cs)} shown; the other side is never named here):")
        for c in cs:
            started_by = "they sent it" if c.get("senderUserId") == uid else f"{other} sent it"
            amount = _money(c.get("budget")) if c.get("campaignType") == "paid" else f"barter worth {_money(c.get('productValue'))}"
            bits = [f"#{str(c.get('id', ''))[:6]}", c.get("campaignType", ""), (c.get("deliverables") or "")[:80], amount,
                    f"status {c.get('status')}", started_by, f"created {str(c.get('createdAt', ''))[:10]}"]
            if c.get("paymentStatus"):
                bits.append(f"payment {c['paymentStatus']}")
            if side == "creator" and c.get("creatorPayout"):
                bits.append(f"their payout {_money(c['creatorPayout'])}" + (f" ({c['payoutStatus']})" if c.get("payoutStatus") else ""))
            if c.get("perRedemption"):
                bits.append(f"pay per redemption {_money(c['perRedemption'])} each, cap {c.get('redemptionCap')}")
            if c.get("revealState"):
                bits.append(f"identity reveal {c['revealState'].lower().replace('_', ' ')}")
            if side == "business" and c.get("creatorOrangeName"):
                bits.append(f"creator's Orange name {c['creatorOrangeName']}")
            if c.get("revisions"):
                bits.append(f"{len(c['revisions'])} revision round(s)")
            step = NEXT_STEP[side].get(c.get("status"))
            if step:
                bits.append(f"next: {step}")
            lines.append("- " + "; ".join(b for b in bits if b))
    else:
        lines.append("They have no collaborations yet.")
    return "\n".join(lines)


async def marketplace_context(db) -> str:
    """Counts only, like the Find creators page. No names, handles or ids."""
    q = {"isVisible": {"$ne": False}, "isBlacklisted": {"$ne": True}}
    creators = await db.creator_profiles.find(q, {"_id": 0, "location": 1, "niche": 1, "niches": 1, "reelPrice": 1, "barterEnabled": 1}).to_list(5000)
    brands = await db.brand_profiles.find({}, {"_id": 0, "industry": 1, "location": 1}).to_list(5000)

    def top(values, n=12):
        counts: dict[str, int] = {}
        for v in values:
            v = (v or "").strip()
            if v:
                counts[v] = counts.get(v, 0) + 1
        return ", ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])[:n]) or "none"

    reels = sorted(float(c["reelPrice"]) for c in creators if c.get("reelPrice"))
    reel = f"reel prices from {_money(reels[0])} to {_money(reels[-1])}, typical {_money(reels[len(reels) // 2])}" if reels else "no reel prices yet"
    return (f"Marketplace right now: {len(creators)} creators ({sum(1 for c in creators if c.get('barterEnabled', True))} open to barter), {reel}. "
            f"Creators by city: {top(c.get('location') for c in creators)}. "
            f"By niche: {top(n for c in creators for n in ((c.get('niches') or []) or [c.get('niche')]))}. "
            f"{len(brands)} businesses; by category: {top(b.get('industry') for b in brands)}.")


SYSTEM = """\
You are the Orange genie, a friendly helper inside the Orange app. People open you by tapping "Ask me anything".

Answer questions about using Orange, working with creators or businesses, and Instagram marketing for local businesses in India. Use the facts below; if something isn't covered, say you're not sure and point to /contact. Never invent prices, rules or features.

Keep answers short: two to five sentences, or a few bullets for steps. Plain words, no jargon, amounts in rupees (Rs). Use light markdown only (bold, bullets).

You also get the person's own account details (their profile and their collaborations, with the next step for each) and an anonymous overview of the marketplace. Use them to answer questions like "where is my payout?" or "are there food creators in Pune?". Refer to a collaboration by its deliverable and short reference (like #a1b2c3).

Privacy is strict. You are never given another person's name, handle, contact details or earnings, and you never guess at them. If someone asks who a creator really is, for a creator's real name, Instagram handle, photo, phone, email or earnings, or anything else private about another user, say kindly that Orange keeps that private and explain the reveal rule (payment verified and the creator agrees, then visible to that business only, inside the collaboration). Never guess at a real identity behind an Orange name. Don't help anyone contact people outside Orange or avoid Orange's payments.

{audience}

Facts about Orange:
{facts}"""

CONTEXT = """Live data for this conversation (private to this person; do not repeat it unless it helps answer):
{data}"""


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class Ask(BaseModel):
    messages: List[Turn] = Field(min_length=1, max_length=40)
    page: Optional[str] = Field(default=None, max_length=200)


# ---- Rules engine: used when no AI key is set, or when the AI call fails. ----

ANSWERS = [
    (("escrow", "safe", "protect", "held", "hold", "trust orange", "secure", "scam"),
     "When a business pays, **Orange holds the money** until the creator's content is approved. The creator can see it's there before starting, and the business only releases it once happy. Payments made outside Orange aren't protected."),
    (("fee", "commission", "charge", "cost", "cut", "percent"),
     "Orange keeps a **{commission}% platform fee** from the creator's fee. There's no fee to sign up or browse."),
    (("payout", "get paid", "withdraw", "release", "when will i", "earning", "money"),
     "The payout is released when the business approves your content and completes the collaboration. You can follow every payment under **Earnings** (creators) or **Payments** (businesses)."),
    (("revision", "changes", "redo", "edit", "round"),
     "The first **{free_rounds} rounds of changes are free**. After that each extra round costs 10% of the creator's fee (at least Rs {min_fee}), paid to the creator. There are at most {max_rounds} rounds."),
    (("barter", "free product", "product instead", "194r", "tds"),
     "In a **barter** deal the creator gets a product or service instead of money. If one person receives more than Rs {tds:,} of benefits from you in a financial year, Section 194R TDS applies, and Orange tracks that for you."),
    (("redemption", "redeem", "coupon", "code", "qr", "link visit", "tracking"),
     "Every paid collaboration gets a **coupon code, a link and a QR code**. Customers open the link to see your offer, and you type their code into **Redeem a customer's code** on Home. With pay per redemption, the creator earns a set amount for each redeemed code, up to a cap."),
    (("trustscore", "trust score", "rating", "reputation", "score"),
     "**TrustScore** (0 to 100) is built only from completed work: on-time delivery, ratings, completion, revision rounds, response time and repeat brands. It shows \"New\" until {min_completed} collaborations are done."),
    (("growth", "assistant", "plan", "find creator", "which creator", "shortlist", "recommend"),
     "Businesses can open the **Growth Assistant**, type a goal like \"more students visiting this month\" and a budget, and get a plan plus a shortlist of creators with why each one fits. Nothing is sent until you approve it."),
    (("identity", "who is", "real name", "anonymous", "handle", "phone", "contact", "email", "instagram id", "reveal", "orange name", "dna"),
     "Creators are known by an **Orange name** (their Orange DNA), so you choose on fit and numbers. A creator's real name and Instagram are shared with a business only after its payment is verified **and** the creator agrees, and only with that business. Orange never shares anyone's private details."),
    (("usage", "rights", "ad code", "partnership ad", "boost", "run as ad", "repost"),
     "You can add **usage rights**: brand may repost (+25%), or run the content as an ad for 30 days (+30%) or 90 days (+50%). For a partnership ad the creator adds an ad code from Instagram."),
    (("asci", "#ad", "disclos", "label", "paid partnership"),
     "Every sponsored post needs an **ASCI disclosure** such as #ad or Instagram's \"Paid partnership\" label. Orange shows the creator exactly what to write."),
    (("instagram", "connect", "media kit", "followers", "insights"),
     "Creators can **connect a Business or Creator Instagram account** from the dashboard so businesses see real numbers: followers, engagement, reach and audience. It's shown as a media kit."),
    (("dispute", "problem", "report", "not happy", "refund", "cancel"),
     "Open the collaboration and use **Report a problem**. An Orange admin reviews it. Refund rules are on the /refunds page, and you can reach us via /contact."),
    (("start", "how does", "how do i", "what is orange", "how it works", "begin", "first"),
     "Here's how Orange works:\n- A business sends a request (or a creator pitches).\n- The other side accepts, and the business pays into Orange.\n- The creator posts and submits the link.\n- The business approves, and Orange releases the payout."),
]

FALLBACK = "I'm not sure about that one yet. Try asking about payments, fees, revision rounds, barter, coupon codes, TrustScore or the Growth Assistant, or reach the team via /contact."
GREETING = re.compile(r"^\s*(hi|hello|hey|hii+|namaste|yo)\b[!. ]*$", re.I)


def rules_answer(question: str, commission_percent: float) -> str:
    q = question.lower()
    if GREETING.match(q):
        return "Hi! I'm the Orange genie. Ask me anything about payments, deals, creators or growing your business."
    best, best_hits = None, 0
    for keys, answer in ANSWERS:
        hits = sum(1 for k in keys if k in q)
        if hits > best_hits:
            best, best_hits = answer, hits
    if not best:
        return FALLBACK
    return best.format(
        commission=f"{commission_percent:g}", free_rounds=FREE_ROUNDS, max_rounds=MAX_ROUNDS,
        min_fee=MIN_FEE, tds=TDS_194R_THRESHOLD, min_completed=MIN_COMPLETED,
    )


MY_STUFF = re.compile(r"\b(my|mine|i)\b.*\b(collab\w*|campaign\w*|payout|payment|request\w*|status|money|order)", re.I)


async def my_collabs_answer(db, user: dict) -> Optional[str]:
    """Without AI: list the person's own open collaborations and what happens next."""
    side = "creator" if user.get("role") == "creator" else "business"
    uid = user["id"]
    cs = await db.campaigns.find({"$or": [{"senderUserId": uid}, {"receiverUserId": uid}], "status": {"$nin": ["declined", "cancelled", "expired"]}}, {"_id": 0}).sort("createdAt", -1).to_list(6)
    if not cs:
        return "You don't have any active collaborations yet."
    rows = []
    for c in cs:
        what = (c.get("deliverables") or c.get("campaignType") or "Collaboration")[:60]
        rows.append(f"- **{what}** (#{str(c.get('id', ''))[:6]}): {NEXT_STEP[side].get(c.get('status'), c.get('status'))}")
    return "Here's where your collaborations stand:\n" + "\n".join(rows)


def _audience(role: Optional[str], page: Optional[str]) -> str:
    who = {"creator": "The person is signed in as a creator.", "business": "The person is signed in as a business."}.get(role or "", "The person is not signed in; they may be a business or a creator deciding whether to join.")
    return f"{who} They are on the page {page!r}." if page else who


def _clean(turns: List[Turn]) -> list[dict]:
    """Last few turns, starting with the person and alternating, as the API expects."""
    msgs = [{"role": t.role, "content": t.content.strip()} for t in turns if t.content.strip()][-MAX_TURNS:]
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    merged: list[dict] = []
    for m in msgs:
        if merged and merged[-1]["role"] == m["role"]:
            merged[-1]["content"] += "\n\n" + m["content"]
        else:
            merged.append(m)
    return merged


def build_router(get_db: Callable, get_current_user: Callable, commission_percent: float) -> APIRouter:
    router = APIRouter(prefix="/genie")
    optional_bearer = HTTPBearer(auto_error=False)

    async def maybe_user(credentials: Optional[HTTPAuthorizationCredentials] = Depends(optional_bearer)) -> Optional[dict]:
        if not credentials:
            return None
        try:
            return await get_current_user(credentials)
        except HTTPException:
            return None

    @router.post("/ask", dependencies=[Depends(hardening.genie_limit)])
    async def ask(body: Ask, request: Request, user: Optional[dict] = Depends(maybe_user)):
        msgs = _clean(body.messages)
        if not msgs or msgs[-1]["role"] != "user":
            raise HTTPException(status_code=400, detail="Ask a question first")
        question = msgs[-1]["content"]
        role = (user or {}).get("role")
        if llm.configured():
            system = SYSTEM.format(audience=_audience(role, body.page), facts=facts(commission_percent))
            data = []
            try:
                if user:
                    data.append(await account_context(get_db(), user))
                    data.append(await marketplace_context(get_db()))
            except Exception:  # live data is a bonus; the rules alone still answer
                data = []
            # Live data goes in a mid-conversation system message so the long, stable
            # system prompt above stays cacheable.
            convo = msgs + ([{"role": "system", "content": CONTEXT.format(data="\n\n".join(data))}] if data else [])
            try:
                return {"answer": await llm.chat(system, convo), "engine": "ai"}
            except llm.LLMError:
                pass  # fall through to written answers rather than leave the person with nothing
        if user and MY_STUFF.search(question):
            try:
                mine = await my_collabs_answer(get_db(), user)
                if mine:
                    return {"answer": mine, "engine": "rules"}
            except Exception:
                pass
        return {"answer": rules_answer(question, commission_percent), "engine": "rules"}

    return router
