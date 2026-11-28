"""Deal options that sit on top of a collaboration: usage rights, partnership ads,
UGC-only content, the ASCI label reminder and the Section 194R barter tracker.

Everything here is plain rules with no database writes, so it is easy to test
and easy to explain to a business or a creator.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

# Usage rights. `premium` is the percent added to the creator's fee. `days` is how
# long the brand may run the content as an ad, counted from when the brand approves it.
USAGE_RIGHTS = {
    "organic": {"label": "Creator's post only", "premium": 0, "days": None, "ads": False},
    "repost": {"label": "Brand may repost", "premium": 25, "days": None, "ads": False},
    "paid_ads_30": {"label": "Brand may run it as an ad for 30 days", "premium": 30, "days": 30, "ads": True},
    "paid_ads_90": {"label": "Brand may run it as an ad for 90 days", "premium": 50, "days": 90, "ads": True},
}
DELIVERABLE_FORMATS = {
    "post": "Creator posts on their Instagram",
    "ugc_only": "Creator makes the video and sends the file. They do not post it.",
}

# Section 194R of the Income Tax Act: a business giving benefits worth more than
# Rs 20,000 to one person in a financial year has to deduct TDS on them.
TDS_194R_THRESHOLD = 20000


class DealTermsError(ValueError):
    pass


def normalise(campaign_type: str, deliverable_format: str, usage_rights: str, partnership_ad: bool) -> tuple[str, str, bool]:
    """Check the combination and return the stored values. Raises DealTermsError with a plain message."""
    if deliverable_format not in DELIVERABLE_FORMATS:
        raise DealTermsError("Unknown content type")
    if usage_rights not in USAGE_RIGHTS:
        raise DealTermsError("Unknown usage rights option")
    if deliverable_format == "ugc_only" and usage_rights == "organic":
        # UGC is made for the brand to post, so posting rights come with it.
        usage_rights = "repost"
    if campaign_type != "paid" and USAGE_RIGHTS[usage_rights]["ads"]:
        raise DealTermsError("Ad rights need a paid collaboration, because the extra fee is held by Orange")
    if campaign_type != "paid" and usage_rights == "repost" and deliverable_format == "post":
        raise DealTermsError("Repost rights need a paid collaboration, because the extra fee is held by Orange")
    if partnership_ad and not USAGE_RIGHTS[usage_rights]["ads"]:
        raise DealTermsError("Partnership ads need the 30 or 90 day ad option")
    if partnership_ad and deliverable_format == "ugc_only":
        raise DealTermsError("Partnership ads run from the creator's own post, so they need a posted deliverable")
    return deliverable_format, usage_rights, bool(partnership_ad)


def premium_percent(deliverable_format: str, usage_rights: str) -> int:
    if deliverable_format == "ugc_only" and usage_rights == "repost":
        return 0  # included in a UGC fee
    return USAGE_RIGHTS[usage_rights]["premium"]


def usage_fee(base_fee: float, deliverable_format: str, usage_rights: str) -> float:
    return round(base_fee * premium_percent(deliverable_format, usage_rights) / 100, 2)


def usage_end(approved_at: datetime, usage_rights: str) -> Optional[str]:
    days = USAGE_RIGHTS[usage_rights]["days"]
    return (approved_at + timedelta(days=days)).isoformat() if days else None


def asci_label(campaign_type: str, deliverable_format: str) -> dict:
    """What the creator should write on the post, following ASCI's influencer guidelines."""
    if deliverable_format == "ugc_only":
        return {
            "required": False,
            "label": "",
            "text": "The creator does not post this video. If the business posts it with the creator's face or name, the business should mark it as an ad.",
        }
    if campaign_type == "paid":
        label = "#Ad"
        text = "Start the caption with #Ad (or #Sponsored) and switch on Instagram's Paid partnership label. ASCI requires this for every paid collaboration."
    else:
        label = "#FreeGift" if campaign_type == "barter_product" else "#Collaboration"
        text = f"Start the caption with {label} and switch on Instagram's Paid partnership label. ASCI counts barter as a paid collaboration too."
    return {"required": True, "label": label, "text": text + " Put the label where people see it without tapping 'more', and say it out loud in the video."}


def financial_year(when: datetime) -> str:
    """Indian financial year, April to March, written as 2026-27."""
    start = when.year if when.month >= 4 else when.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def financial_year_bounds(fy: str) -> tuple[str, str]:
    start = int(fy[:4])
    lo = datetime(start, 4, 1, tzinfo=timezone.utc)
    hi = datetime(start + 1, 4, 1, tzinfo=timezone.utc)
    return lo.isoformat(), hi.isoformat()


def deal_fields(campaign: dict) -> dict:
    """Read the deal options from a stored campaign, with defaults for records made before they existed."""
    usage = campaign.get("usageRights") or "organic"
    fmt = campaign.get("deliverableFormat") or "post"
    info = USAGE_RIGHTS.get(usage, USAGE_RIGHTS["organic"])
    return {
        "usageRights": usage,
        "usageRightsLabel": "Brand may post it on its own page" if fmt == "ugc_only" and usage == "repost" else info["label"],
        "usageRightsDays": info["days"],
        "usageRightsFee": campaign.get("usageRightsFee") or 0,
        "usageRightsEndsAt": campaign.get("usageRightsEndsAt"),
        "deliverableFormat": fmt,
        "partnershipAd": bool(campaign.get("partnershipAd")),
        "adCode": campaign.get("adCode"),
        "adCodeAddedAt": campaign.get("adCodeAddedAt"),
        "asci": asci_label(campaign.get("campaignType", "paid"), fmt),
        "perRedemption": campaign.get("perRedemption") or 0,
        "redemptionCap": campaign.get("redemptionCap") or 0,
        "bonusPool": campaign.get("bonusPool") or 0,
        "bonusStatus": campaign.get("bonusStatus"),
        "bonusWindowEndsAt": campaign.get("bonusWindowEndsAt"),
        "bonusRedemptions": campaign.get("bonusRedemptions"),
        "bonusCreatorAmount": campaign.get("bonusCreatorAmount"),
        "bonusRefund": campaign.get("bonusRefund"),
        "bonusPayoutStatus": campaign.get("bonusPayoutStatus"),
    }


# Pay per redeemed offer. The business funds the most it could owe up front
# (amount per redemption x the cap), so Orange can pay the creator without chasing anyone.
# Redemptions count from payment until REDEMPTION_WINDOW_DAYS after the content is approved.
# Whatever isn't earned goes back to the business.
REDEMPTION_WINDOW_DAYS = 30
MAX_REDEMPTION_CAP = 500


def redemption_terms(deliverable_format: str, per_redemption: float, cap: int) -> tuple[float, int, float]:
    """Check the pay-per-redemption option. Returns (amount each, cap, pool held in escrow)."""
    per_redemption = round(float(per_redemption or 0), 2)
    cap = int(cap or 0)
    if per_redemption <= 0 and cap <= 0:
        return 0.0, 0, 0.0
    if per_redemption <= 0:
        raise DealTermsError("Set the amount the creator earns for each redeemed offer")
    if cap < 1 or cap > MAX_REDEMPTION_CAP:
        raise DealTermsError(f"Set the most redemptions you'll pay for, between 1 and {MAX_REDEMPTION_CAP}")
    if deliverable_format == "ugc_only":
        raise DealTermsError("Pay per redemption needs the creator to post and share the code, so it doesn't work with video only")
    return per_redemption, cap, round(per_redemption * cap, 2)


def redemption_window_end(approved_at: datetime) -> str:
    return (approved_at + timedelta(days=REDEMPTION_WINDOW_DAYS)).isoformat()


def bonus_split(redemptions: int, per_redemption: float, cap: int, pool: float, commission_percent: float) -> dict:
    counted = min(int(redemptions), int(cap))
    earned = round(counted * per_redemption, 2)
    commission = round(earned * commission_percent / 100, 2)
    return {"counted": counted, "earned": earned, "commission": commission, "creatorAmount": round(earned - commission, 2), "refund": round(pool - earned, 2)}
