"""Orange DNA naming engine.

Deterministic: the same interests, personality and round always give the same
candidates, so results are testable and nothing depends on an AI key. Names are
built from a curated citrus vocabulary, interest-flavoured syllables and
personality suffixes, then filtered by phonetic and safety rules.

No digits, no imported handles, no franchise, team or brand names.
"""
from __future__ import annotations

import hashlib
import random
import re

INTERESTS = {
    "motorsport": "Formula 1 and motorsports",
    "football": "Football and sports",
    "fantasy": "Disney and fantasy",
    "music": "Music",
    "fashion": "Fashion and streetwear",
    "movies": "Movies and entertainment",
    "art": "Art and design",
    "gaming": "Gaming",
    "tech": "Technology",
    "food": "Food and lifestyle",
    "travel": "Travel",
    "beauty": "Beauty",
}

PERSONALITIES = {
    "playful": "Playful",
    "bold": "Bold",
    "quirky": "Quirky",
    "dreamy": "Dreamy",
    "minimalist": "Minimalist",
    "adventurous": "Adventurous",
    "elegant": "Elegant",
    "edgy": "Edgy",
}

MAX_INTERESTS = 3
MAX_PERSONALITIES = 2

# A. Orange vocabulary.
CITRUS_SHORT = ["Zest", "Peel", "Tang", "Pom", "Pulp"]
CITRUS = ["Zest", "Peel", "Pulp", "Tang", "Citri", "Pom", "Juzi", "Ora", "Clemi", "Yuzo"]

# B. Suffixes, grouped by the personality they suit.
SUFFIXES = {
    "playful": ["bie", "sy", "loo", "boo", "zy", "pop"],
    "bold": ["ra", "ka", "rex", "ion", "ox"],
    "quirky": ["loo", "bop", "kin", "zle", "doodle"],
    "dreamy": ["ella", "ora", "ina", "lune", "mira"],
    "minimalist": ["o", "a", "en", "i"],
    "adventurous": ["ora", "ix", "go", "ro", "ventura"],
    "elegant": ["belle", "ette", "elle", "ora", "ine"],
    "edgy": ["vex", "rax", "ka", "zor", "nyx"],
}
DEFAULT_SUFFIXES = ["ella", "bie", "sy", "ora", "ina", "belle", "loo", "ette"]

# C. Interest-inspired syllables. Generic words only: never a franchise, team or brand.
FLAVOURS = {
    "motorsport": ["Vroo", "Turbo", "Revv", "Zoom", "Apex"],
    "football": ["Kiki", "Goala", "Volli", "Stri", "Dribbi"],
    "fantasy": ["Fae", "Lumi", "Wisha", "Starla", "Pixie"],
    "music": ["Melo", "Lyra", "Rhy", "Tuni", "Bassi"],
    "fashion": ["Luxe", "Silka", "Vogi", "Stitchy", "Drapa"],
    "movies": ["Reel", "Cine", "Scena", "Popco", "Flick"],
    "art": ["Hue", "Inka", "Sketcha", "Palo", "Doodla"],
    "gaming": ["Pixa", "Questa", "Lvla", "Bitsy", "Combo"],
    "tech": ["Byte", "Nano", "Gizmo", "Volt", "Chipa"],
    "food": ["Munch", "Crumb", "Saffy", "Spice", "Masala"],
    "travel": ["Roam", "Nomi", "Voya", "Compa", "Trekka"],
    "beauty": ["Glow", "Blush", "Gloss", "Luma", "Dewy"],
}

# Never generate or accept these (case-insensitive substring match).
BLOCKED_TERMS = [
    # franchises, characters, studios
    "disney", "marvel", "pixar", "mickey", "minnie", "elsa", "frozen", "potter", "hogwarts", "pokemon", "pikachu",
    "nintendo", "mario", "zelda", "barbie", "starwars", "jedi", "batman", "superman", "avenger", "hulk", "spidey",
    # teams, drivers, players, leagues
    "ferrari", "mercedes", "redbull", "mclaren", "hamilton", "verstappen", "leclerc", "barca", "madrid", "chelsea",
    "arsenal", "liverpool", "messi", "ronaldo", "neymar", "fifa", "uefa", "ipl", "dhoni", "kohli",
    # brands and platforms
    "nike", "adidas", "puma", "gucci", "prada", "chanel", "dior", "zara", "apple", "google", "netflix", "spotify",
    "tesla", "sony", "xbox", "playstation", "instagram", "insta", "facebook", "meta", "tiktok", "youtube", "whatsapp",
    "sephora", "nykaa", "loreal", "maybelline", "zomato", "swiggy",
    # impersonation
    "admin", "support", "official", "orangeteam", "moderator", "staff", "help",
    # profanity (small list; extend as needed)
    "fuck", "shit", "bitch", "slut", "dick", "cock", "porn", "sexy", "nazi", "chut", "lund", "gand", "rand",
]

# Endings and words that make a name read like a business rather than a person.
BUSINESS_PATTERNS = re.compile(
    r"(cafe|store|shop|mart|ltd|pvt|llp|inc|corp|studio|studios|agency|official|foods|media|traders|enterprises|"
    r"solutions|services|company|brand|boutique|salon|kitchen|bistro|restaurant|clinic|academy)$",
    re.I,
)

NAME_RE = re.compile(r"^[A-Za-z]{4,16}$")


def _letters(value: str) -> str:
    return re.sub(r"[^a-z]", "", (value or "").lower())


def normalise_instagram(handle: str | None) -> str:
    """Instagram handles can hold dots, underscores and digits. Compare on letters only."""
    return _letters((handle or "").lstrip("@"))


def problem_with(name: str, *, instagram_handle: str | None = None) -> str | None:
    """Why this name can't be used, or None when it is fine. Availability is checked separately."""
    if not name or not NAME_RE.match(name):
        return "Use 4 to 16 letters, with no numbers, spaces or symbols."
    low = name.lower()
    if re.search(r"(.)\1\1", low):
        return "Avoid the same letter three times in a row."
    if any(term in low for term in BLOCKED_TERMS):
        return "That name is reserved or refers to a brand, team or character."
    if BUSINESS_PATTERNS.search(low):
        return "That sounds like a business name. Pick something more personal."
    ig = normalise_instagram(instagram_handle)
    if ig and (low == ig or (len(ig) >= 4 and (ig in low or low in ig))):
        return "Your Orange name can't match your Instagram username. It keeps you anonymous until you choose to reveal."
    return None


def _join(head: str, tail: str) -> str:
    """Glue two parts so they read as one word: drop a doubled letter or a clashing vowel at the joint."""
    head, tail = head.strip(), tail.strip().lower()
    if not tail:
        return head.capitalize()
    if head[-1].lower() == tail[0]:
        tail = tail[1:]
    elif head[-1].lower() in "aeiou" and tail[0] in "aeiou":
        head = head[:-1]
    return (head + tail).capitalize()


_CLUSTER = re.compile(r"[bcdfghjklmnpqrstvwxz]{3,}")
_OK_CLUSTERS = ("str", "nst", "ngl", "mpl", "lpb")


def reads_well(name: str) -> bool:
    """Reject joints that are hard to say, such as Revvpulp or Apexox."""
    low = name.lower()
    for m in _CLUSTER.finditer(low):
        if m.group(0) not in _OK_CLUSTERS:
            return False
    return not re.search(r"(x[aeiou]?x|vv|zz|kk)", low[1:])


def _seed(*parts) -> int:
    return int(hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:12], 16)


def candidates(interests: list[str], personality: list[str], *, round_no: int = 0, custom_interest: str | None = None) -> list[str]:
    """A shuffled, de-duplicated pool of name candidates for these choices. Same input, same output."""
    interests = [i for i in interests if i in FLAVOURS][:MAX_INTERESTS]
    personality = [p for p in personality if p in SUFFIXES][:MAX_PERSONALITIES]
    suffixes = [s for p in personality for s in SUFFIXES[p]] or DEFAULT_SUFFIXES
    flavours = [f for i in interests for f in FLAVOURS[i]]
    rng = random.Random(_seed(sorted(interests), sorted(personality), (custom_interest or "").lower(), round_no))

    pool: list[str] = []
    # 1. citrus + personality suffix: Zestella, Peelbie, Tangsy
    pool += [_join(c, s) for c in CITRUS for s in suffixes]
    # 2. citrus + citrus-style suffix for broad variety: Pulpina, Citribelle
    pool += [_join(c, s) for c in CITRUS for s in DEFAULT_SUFFIXES]
    if flavours:
        # 3. short interest flavour + short citrus root: Glowzest, Lumipeel, Reeltang
        pool += [_join(f, c.lower()) for f in flavours if len(f) <= 5 for c in CITRUS_SHORT]
        # 4. interest flavour + personality suffix with a citrus nod: Lumiora, Melobelle
        pool += [_join(f, s) for f in flavours for s in suffixes]
    if custom_interest:
        word = re.sub(r"[^A-Za-z]", "", custom_interest)[:4]
        if len(word) >= 3:
            pool += [_join(word, c.lower()) for c in CITRUS] + [_join(c, word.lower()) for c in CITRUS[:4]]

    seen, unique = set(), []
    for name in pool:
        low = name.lower()
        if low not in seen and 5 <= len(name) <= 11 and reads_well(name) and problem_with(name) is None:
            seen.add(low)
            unique.append(name)
    rng.shuffle(unique)
    # Keep the interest-flavoured names visible near the top so choices feel personal.
    if flavours:
        flavoured = [n for n in unique if any(n.lower().startswith(f.lower()[:3]) for f in flavours)]
        rest = [n for n in unique if n not in flavoured]
        mixed = []
        while flavoured or rest:
            if flavoured:
                mixed.append(flavoured.pop(0))
            if rest:
                mixed.append(rest.pop(0))
            if rest and len(mixed) % 3 == 2:
                mixed.append(rest.pop(0))
        unique = mixed
    return unique


def validate_choices(interests: list[str], personality: list[str], custom_interest: str | None) -> str | None:
    if not interests and not (custom_interest or "").strip():
        return "Pick at least one interest."
    if len(interests) > MAX_INTERESTS or len(set(interests)) != len(interests):
        return f"Pick up to {MAX_INTERESTS} different interests."
    if any(i not in INTERESTS for i in interests):
        return "Unknown interest."
    if not personality or len(personality) > MAX_PERSONALITIES or len(set(personality)) != len(personality):
        return f"Pick 1 or {MAX_PERSONALITIES} personality traits."
    if any(p not in PERSONALITIES for p in personality):
        return "Unknown personality trait."
    if custom_interest and (len(custom_interest) > 30 or not re.match(r"^[A-Za-z &'-]+$", custom_interest)):
        return "Keep the custom interest to 30 letters."
    return None
