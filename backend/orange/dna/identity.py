"""Orange identity: an Orange username that is separate from the user's immutable id and from Instagram.

Storage
  orange_identities   one per user. userId (unique), usernameLower (unique), interests, personality,
                      visibility (what a brand sees after an authorised reveal), previous names.
  users / creator_profiles / brand_profiles get a denormalised `orangeUsername` for display.

The user's `id` (a UUID set at signup) stays the immutable internal Orange id.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from pymongo.errors import DuplicateKeyError

from . import naming

SUGGESTION_COUNT = 5
USERNAME_CHANGE_COOLDOWN_DAYS = 30
DEFAULT_VISIBILITY = {"showRealName": True, "showInstagram": True, "showProfilePhoto": True}


class IdentityError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def ensure_indexes(db) -> None:
    await db.orange_identities.create_index("userId", unique=True)
    await db.orange_identities.create_index("usernameLower", unique=True)
    await db.orange_identities.create_index("previousUsernamesLower")
    await db.identity_reveal_audit.create_index([("campaignId", 1), ("at", 1)])
    await db.identity_reveal_audit.create_index([("creatorUserId", 1), ("at", -1)])
    await db.campaigns.create_index("revealState", sparse=True)


async def get(db, user_id: str) -> dict | None:
    return await db.orange_identities.find_one({"userId": user_id}, {"_id": 0})


async def username_for(db, user_id: str) -> str | None:
    doc = await db.orange_identities.find_one({"userId": user_id}, {"_id": 0, "username": 1})
    return (doc or {}).get("username")


async def usernames_for(db, user_ids: list[str]) -> dict[str, str]:
    docs = await db.orange_identities.find({"userId": {"$in": list(set(user_ids))}}, {"_id": 0, "userId": 1, "username": 1}).to_list(None)
    return {d["userId"]: d["username"] for d in docs}


async def availability(db, name: str, *, user: dict) -> tuple[bool, str | None]:
    """(available, reason). Case-insensitive across creators and brands, and never the user's own Instagram."""
    problem = naming.problem_with(name, instagram_handle=user.get("instagramUsername"))
    if problem:
        return False, problem
    low = name.lower()
    taken = await db.orange_identities.find_one(
        {"$or": [{"usernameLower": low}, {"previousUsernamesLower": low}], "userId": {"$ne": user["id"]}}, {"_id": 0, "userId": 1}
    )
    if taken:
        return False, "That name is taken."
    # Don't let a creator take a name that reads as an existing brand's name.
    # Match ignoring dots, underscores and spaces: "Third Wave Corner" and "third_wave.corner" both block "Thirdwavecorner".
    exact = {"$regex": "^[^a-z]*" + "[^a-z]*".join(re.escape(ch) for ch in low) + "[^a-z]*$", "$options": "i"}
    brand = await db.brand_profiles.find_one({"brandName": exact}, {"_id": 0, "userId": 1})
    if brand and brand.get("userId") != user["id"]:
        return False, "That name is taken."
    # Nobody else may use this as an Orange name if it is their connected Instagram username.
    ig_owner = await db.users.find_one({"instagramUsername": exact, "id": {"$ne": user["id"]}}, {"_id": 0, "id": 1})
    if ig_owner:
        return False, "That name is taken."
    return True, None


async def suggest(db, user: dict, interests: list[str], personality: list[str], *, round_no: int = 0,
                  custom_interest: str | None = None, count: int = SUGGESTION_COUNT) -> list[str]:
    """Five available names. If a candidate is taken, the next one from the pool is used instead."""
    problem = naming.validate_choices(interests, personality, custom_interest)
    if problem:
        raise IdentityError(problem)
    out: list[str] = []
    pool = naming.candidates(interests, personality, round_no=round_no, custom_interest=custom_interest)
    # Skip ahead by round so Regenerate shows a fresh set even when the shuffle overlaps.
    start = (round_no * count) % max(len(pool), 1)
    for name in pool[start:] + pool[:start]:
        ok, _ = await availability(db, name, user=user)
        if ok:
            out.append(name)
        if len(out) == count:
            break
    return out


def _clean_choices(interests, personality, custom_interest):
    custom = (custom_interest or "").strip() or None
    problem = naming.validate_choices(interests, personality, custom)
    if problem:
        raise IdentityError(problem)
    return list(interests), list(personality), custom


async def _mirror(db, user: dict, username: str | None) -> None:
    await db.users.update_one({"id": user["id"]}, {"$set": {"orangeUsername": username}})
    col = "creator_profiles" if user.get("role") == "creator" else "brand_profiles"
    await db[col].update_one({"userId": user["id"]}, {"$set": {"orangeUsername": username}})


async def claim(db, user: dict, username: str, interests: list[str], personality: list[str], custom_interest: str | None = None) -> dict:
    """Create the user's identity, or change their username if policy allows."""
    interests, personality, custom = _clean_choices(interests, personality, custom_interest)
    username = (username or "").strip()
    ok, reason = await availability(db, username, user=user)
    existing = await get(db, user["id"])
    if existing and existing["usernameLower"] == username.lower():
        ok, reason = True, None  # keeping your own name (perhaps with new capitalisation)
    if not ok:
        raise IdentityError(reason or "That name is not available.", 409 if reason == "That name is taken." else 400)
    now = _now()
    if not existing:
        doc = {
            "userId": user["id"], "role": user.get("role"), "username": username, "usernameLower": username.lower(),
            "interests": interests, "customInterest": custom, "personality": personality,
            "visibility": dict(DEFAULT_VISIBILITY), "previousUsernames": [], "previousUsernamesLower": [],
            "usernameChangedAt": None, "createdAt": now.isoformat(), "updatedAt": now.isoformat(),
        }
        try:
            await db.orange_identities.insert_one(doc)
        except DuplicateKeyError:
            raise IdentityError("That name was just taken. Pick another.", 409)
        doc.pop("_id", None)
        await _mirror(db, user, username)
        return doc

    update = {"interests": interests, "customInterest": custom, "personality": personality, "updatedAt": now.isoformat()}
    push = None
    if existing["usernameLower"] != username.lower():
        last = existing.get("usernameChangedAt") or existing.get("createdAt")
        # The first change after claiming is free; later ones wait out the cooldown.
        if existing.get("usernameChangedAt") and last:
            wait_until = datetime.fromisoformat(last) + timedelta(days=USERNAME_CHANGE_COOLDOWN_DAYS)
            if now < wait_until:
                raise IdentityError(f"You can change your Orange name again on {wait_until.date().isoformat()}.", 429)
        update.update({"username": username, "usernameLower": username.lower(), "usernameChangedAt": now.isoformat()})
        push = {"previousUsernames": existing["username"], "previousUsernamesLower": existing["usernameLower"]}
    elif existing["username"] != username:
        update["username"] = username
    try:
        await db.orange_identities.update_one({"userId": user["id"]}, {"$set": update, **({"$push": push} if push else {})})
    except DuplicateKeyError:
        raise IdentityError("That name was just taken. Pick another.", 409)
    await _mirror(db, user, update.get("username", existing["username"]))
    return await get(db, user["id"])


async def update_traits(db, user: dict, interests, personality, custom_interest=None) -> dict:
    existing = await get(db, user["id"])
    if not existing:
        raise IdentityError("Pick your Orange name first.", 404)
    interests, personality, custom = _clean_choices(interests, personality, custom_interest)
    await db.orange_identities.update_one({"userId": user["id"]}, {"$set": {
        "interests": interests, "personality": personality, "customInterest": custom, "updatedAt": _now().isoformat()}})
    return await get(db, user["id"])


async def set_visibility(db, user: dict, visibility: dict) -> dict:
    existing = await get(db, user["id"])
    if not existing:
        raise IdentityError("Pick your Orange name first.", 404)
    clean = {k: bool(visibility.get(k, existing.get("visibility", DEFAULT_VISIBILITY).get(k, True))) for k in DEFAULT_VISIBILITY}
    await db.orange_identities.update_one({"userId": user["id"]}, {"$set": {"visibility": clean, "updatedAt": _now().isoformat()}})
    return await get(db, user["id"])


def can_change_on(identity: dict) -> str | None:
    if not identity or not identity.get("usernameChangedAt"):
        return None
    return (datetime.fromisoformat(identity["usernameChangedAt"]) + timedelta(days=USERNAME_CHANGE_COOLDOWN_DAYS)).date().isoformat()


def public_view(identity: dict | None) -> dict | None:
    """What the owner sees about their own identity."""
    if not identity:
        return None
    return {
        "username": identity["username"],
        "interests": identity.get("interests", []),
        "interestLabels": [naming.INTERESTS[i] for i in identity.get("interests", []) if i in naming.INTERESTS],
        "customInterest": identity.get("customInterest"),
        "personality": identity.get("personality", []),
        "visibility": identity.get("visibility", DEFAULT_VISIBILITY),
        "canChangeUsernameOn": can_change_on(identity),
        "createdAt": identity.get("createdAt"),
    }
