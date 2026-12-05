"""Run the Orange API against an in-memory MongoDB with demo seed data.

For local UI work and demos only. Nothing persists after the process exits.

    python dev_inmemory.py            # http://localhost:8000
"""
import asyncio
import os

os.environ.setdefault("MONGO_URL", "mongodb://in-memory")
os.environ.setdefault("DB_NAME", "orange_dev")
os.environ.setdefault("JWT_SECRET", "dev-only-secret")
os.environ.setdefault("PAYMENT_PROVIDER", "simulated")
os.environ.setdefault("FRONTEND_URL", "http://localhost:3000")
os.environ.setdefault("CORS_ORIGINS", "http://localhost:3000")

from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import server  # noqa: E402
import e2e_patch  # noqa: E402
from seed import build_seed_documents  # noqa: E402

server.db = AsyncMongoMockClient()[os.environ["DB_NAME"]]
if not getattr(server.app.state, "e2e_hardened", False):
    e2e_patch._patch_server(server)
app = server.app


async def _seed():
    users, creators, brands = build_seed_documents()
    await server.db.users.insert_many(users)
    await server.db.creator_profiles.insert_many(creators)
    await server.db.brand_profiles.insert_many(brands)
    await _orange_names(creators)


NICHE_TO_INTEREST = {"Fashion": "fashion", "Beauty": "beauty", "Fitness": "football", "Tech": "tech", "Food": "food",
                     "Travel": "travel", "Lifestyle": "food", "Music": "music", "Gaming": "gaming", "Art": "art"}


async def _orange_names(creators):
    """Give demo creators Orange names, so discovery shows what brands see in production."""
    from orange.dna import identity
    for i, c in enumerate(creators):
        user = await server.db.users.find_one({"id": c["userId"]}, {"_id": 0})
        choices = ([NICHE_TO_INTEREST.get(c.get("niche"), "food")], [["playful", "dreamy", "bold", "elegant", "quirky"][i % 5]])
        names = await identity.suggest(server.db, user, *choices)
        await identity.claim(server.db, user, names[0], *choices)


asyncio.new_event_loop().run_until_complete(_seed())

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
