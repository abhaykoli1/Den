"""Motor (async MongoDB) client, database handle and index setup."""
import json
import os
from pathlib import Path
from typing import Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from .config import get_settings

_client: Optional[AsyncIOMotorClient] = None


def is_dev_db() -> bool:
    """True when running on the in-memory mongomock shim (local dev/test)."""
    return get_settings().mongodb_uri.startswith("mongomock://")


_SNAPSHOT_PATH = Path(__file__).resolve().parents[1] / ".devdata" / "snapshot.json"
_SNAPSHOT_COLLECTIONS = [
    "users",
    "subscription_plans",
    "clubs",
    "tables",
    "members",
    "plans",
    "sessions",
    "frames",
    "menu_items",
    "item_bills",
    "membership_sales",
    "expenses",
    "tournaments",
    "logs",
    "mailouts",
    "platform_config",
]


async def load_snapshot(db: AsyncIOMotorDatabase) -> int:
    """Rehydrate the in-memory dev DB from the JSON snapshot (if present)."""
    if not _SNAPSHOT_PATH.exists():
        return 0
    try:
        data = json.loads(_SNAPSHOT_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # corrupt snapshot — start clean rather than crash
        print(f"[rowdys-den] WARNING: dev snapshot unreadable ({exc}); starting fresh")
        return 0
    restored = 0
    for name in _SNAPSHOT_COLLECTIONS:
        docs = data.get(name)
        if not isinstance(docs, list) or not docs:
            continue
        try:
            await db[name].insert_many(
                [{k: v for k, v in doc.items() if k != "_id"} for doc in docs],
                ordered=False,
            )
            restored += len(docs)
        except Exception:
            pass  # best effort — dupes etc.
    print(f"[rowdys-den] dev snapshot restored · {restored} documents")
    return restored


async def dump_snapshot(db: AsyncIOMotorDatabase) -> int:
    """Persist the whole in-memory dev DB to disk (survives restarts)."""
    data = {}
    total = 0
    for name in _SNAPSHOT_COLLECTIONS:
        docs = [doc async for doc in db[name].find({}, {"_id": 0})]
        data[name] = docs
        total += len(docs)
    _SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = _SNAPSHOT_PATH.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _SNAPSHOT_PATH)  # atomic swap — never a half-written file
    except Exception as exc:
        print(f"[rowdys-den] WARNING: dev snapshot dump failed: {exc}")
    return total


def get_client():
    """Return a process-wide client (safe to reuse across requests).

    Dev/test escape hatch: MONGODB_URI=mongomock://anything uses an in-memory
    mongomock database so the stack runs without a Mongo server (dev only).
    """
    global _client
    if _client is None:
        settings = get_settings()
        if settings.mongodb_uri.startswith("mongomock://"):
            try:
                from mongomock_motor import AsyncMongoMockClient
            except ImportError as exc:  # pragma: no cover - dev only
                raise RuntimeError(
                    "mongomock-motor is required for mongomock:// URIs (dev/test only)"
                ) from exc
            print("[rowdys-den] WARNING: using in-memory mongomock database (dev/test only)")
            _client = AsyncMongoMockClient()
        else:
            _client = AsyncIOMotorClient(
                settings.mongodb_uri,
                maxPoolSize=50,
                serverSelectionTimeoutMS=5000,
            )
    return _client


def get_db() -> AsyncIOMotorDatabase:
    """FastAPI dependency: returns the configured database handle."""
    return get_client()[get_settings().mongodb_db]


async def _try_index(db: AsyncIOMotorDatabase, coll: str, keys, **opts) -> None:
    """Create one index; warn + continue on failure.

    The dev/test mongomock shim ignores `sparse`/`partialFilterExpression`, so
    unique indexes over nullable fields (e.g. users.googleSub) raise E11000
    there. One bad index must never abort the rest of startup.
    """
    try:
        await db[coll].create_index(keys, **opts)
    except Exception as exc:
        print(f"[rowdys-den] WARNING: index skipped {coll}({keys}): {exc}")


async def ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    """Create all required indexes (idempotent). Called during app lifespan."""
    await _try_index(db, "users", "id", unique=True)
    await _try_index(db, "users", "email", unique=True)
    await _try_index(db, "users", "googleSub", unique=True, sparse=True)
    await _try_index(db, "subscription_plans", "id", unique=True)
    await _try_index(db, "clubs", "id", unique=True)

    club_owned = [
        "tables",
        "members",
        "plans",
        "sessions",
        "frames",
        "menu_items",
        "item_bills",
        "membership_sales",
        "expenses",
        "tournaments",
    ]
    for name in club_owned:
        await _try_index(db, name, "clubId")
        await _try_index(db, name, [("clubId", 1), ("id", 1)], unique=True)

    await _try_index(db, "expenses", [("clubId", 1), ("date", -1)])

    await _try_index(db, "logs", "clubId")
    await _try_index(db, "frames", [("clubId", 1), ("createdAt", -1)])
    await _try_index(db, "logs", [("clubId", 1), ("createdAt", -1)])
    await _try_index(db, "membership_sales", [("clubId", 1), ("createdAt", -1)])


async def close_client() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None
