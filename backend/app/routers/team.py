"""Team overview — who manages each club (owner + staff), per club.

Owner-facing admin surface: masters are NEVER listed here (they run the
platform, not the club). Staff are blocked by the admin-area guard.
"""
from typing import Any, Dict, List

from fastapi import APIRouter, Depends
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import deny_staff_admin, get_current_user
from ..database import get_db
from ..services import PROJECTION

router = APIRouter(prefix="/team", tags=["team"])


@router.get("")
async def team_overview(user: dict = Depends(get_current_user),
                        db: AsyncIOMotorDatabase = Depends(get_db)) -> List[Dict[str, Any]]:
    """Clubs the caller owns (or all clubs for masters), each with its handlers.

    Response: [{club:{id,name}, staff:[{id,name,email,role,picture,active,
    lastLoginAt,isOwner}]}] — one row per club, masters excluded everywhere.
    """
    deny_staff_admin(user)

    if user.get("role") == "master":
        clubs = [c async for c in db.clubs.find({}, PROJECTION).sort("name", 1)]
    else:
        clubs = [
            c async for c in db.clubs.find(
                {"$or": [{"ownerUserId": user["id"]}, {"id": {"$in": user.get("clubIds") or []}}]},
                PROJECTION,
            ).sort("name", 1)
        ]

    club_ids = [c["id"] for c in clubs]
    if not club_ids:
        return []

    owner_ids = [c.get("ownerUserId") for c in clubs if c.get("ownerUserId")]
    handlers = [
        u async for u in db.users.find(
            {"role": {"$ne": "master"},
             "$or": [{"clubIds": {"$in": club_ids}}, {"id": {"$in": owner_ids}}]},
            PROJECTION,
        )
    ]
    by_id = {u["id"]: u for u in handlers}

    def entry(u: Dict[str, Any], club: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": u.get("id"),
            "name": u.get("name"),
            "email": u.get("email"),
            "role": u.get("role"),
            "picture": u.get("picture"),
            "active": u.get("active", True),
            "lastLoginAt": u.get("lastLoginAt"),
            "isOwner": club.get("ownerUserId") == u.get("id"),
        }

    out: List[Dict[str, Any]] = []
    for club in clubs:
        staff = [entry(u, club) for u in handlers if club["id"] in (u.get("clubIds") or [])]
        owner_id = club.get("ownerUserId")
        if owner_id and owner_id not in [s["id"] for s in staff] and owner_id in by_id:
            staff.append(entry(by_id[owner_id], club))
        staff.sort(key=lambda s: (not s["isOwner"], (s["name"] or "").lower()))
        out.append({"club": {"id": club["id"], "name": club.get("name")}, "staff": staff})
    return out
