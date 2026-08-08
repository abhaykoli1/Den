"""Table CRUD + enable/disable."""
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import get_club_or_403, get_current_user, require_subscription
from ..database import get_db
from ..models import TableIn, TablePatchIn
from ..services import PROJECTION, add_log
from ..utils import money, uid

router = APIRouter(prefix="/clubs/{club_id}/tables", tags=["tables"])


def _clean_rates(raw: Dict[str, float] | None) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for key, value in (raw or {}).items():
        if str(key) not in ("2", "3", "4"):
            continue
        v = money(value)
        if v > 0:
            out[str(key)] = v
    return out


@router.get("")
async def list_tables(club_id: str,
                      user: dict = Depends(get_current_user),
                      db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    cursor = db.tables.find({"clubId": club_id}, PROJECTION)
    return [t async for t in cursor.sort([("sortOrder", 1), ("name", 1)])]


@router.post("", status_code=201)
async def create_table(club_id: str, payload: TableIn,
                       user: dict = Depends(require_subscription),
                       db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    table = {
        "id": uid(),
        "clubId": club_id,
        "name": payload.name.strip(),
        "active": bool(payload.active),
        "rate": {
            "hourlyRate": money(payload.hourlyRate),
            "ratesByPlayers": _clean_rates(payload.ratesByPlayers),
            "minCharge": money(payload.minCharge),
            "peakHourlyRate": money(payload.peakHourlyRate) if payload.peakHourlyRate else None,
            "peakStartHour": payload.peakStartHour,
            "peakEndHour": payload.peakEndHour,
            "glovePrice": money(payload.glovePrice),
        },
        "sortOrder": int(payload.sortOrder),
    }
    await db.tables.insert_one(dict(table))
    await add_log(db, club_id, "ADMIN", f"Table added · {table['name']}")
    return table


async def _get_table(db: AsyncIOMotorDatabase, club_id: str, table_id: str) -> Dict[str, Any]:
    table = await db.tables.find_one({"clubId": club_id, "id": table_id}, PROJECTION)
    if not table:
        raise HTTPException(404, "Table not found")
    return table


@router.patch("/{table_id}")
async def update_table(club_id: str, table_id: str, payload: TablePatchIn,
                       user: dict = Depends(require_subscription),
                       db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    table = await _get_table(db, club_id, table_id)
    data = payload.model_dump(exclude_unset=True)
    updates: Dict[str, Any] = {}
    if "name" in data:
        updates["name"] = data["name"].strip()
    if "active" in data:
        updates["active"] = bool(data["active"])
    if "sortOrder" in data:
        updates["sortOrder"] = int(data["sortOrder"])
    if "hourlyRate" in data:
        updates["rate.hourlyRate"] = money(data["hourlyRate"])
    if "peakHourlyRate" in data:
        updates["rate.peakHourlyRate"] = money(data["peakHourlyRate"]) if data["peakHourlyRate"] else None
    if "peakStartHour" in data:
        updates["rate.peakStartHour"] = data["peakStartHour"]
    if "peakEndHour" in data:
        updates["rate.peakEndHour"] = data["peakEndHour"]
    if "minCharge" in data:
        updates["rate.minCharge"] = money(data["minCharge"])
    if "ratesByPlayers" in data:
        updates["rate.ratesByPlayers"] = _clean_rates(data["ratesByPlayers"])
    if "glovePrice" in data:
        updates["rate.glovePrice"] = money(data["glovePrice"])
    if updates:
        await db.tables.update_one({"clubId": club_id, "id": table_id}, {"$set": updates})
        await add_log(db, club_id, "ADMIN", f"Table updated · {table['name']}")
    return await _get_table(db, club_id, table_id)


@router.post("/{table_id}/toggle-active")
async def toggle_table(club_id: str, table_id: str,
                       user: dict = Depends(require_subscription),
                       db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    table = await _get_table(db, club_id, table_id)
    new_state = not table.get("active", True)
    await db.tables.update_one(
        {"clubId": club_id, "id": table_id}, {"$set": {"active": new_state}}
    )
    await add_log(
        db, club_id, "ADMIN",
        f"Table {'enabled' if new_state else 'disabled'} · {table['name']}",
    )
    return await _get_table(db, club_id, table_id)


@router.delete("/{table_id}")
async def delete_table(club_id: str, table_id: str,
                       user: dict = Depends(require_subscription),
                       db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    table = await _get_table(db, club_id, table_id)
    session = await db.sessions.find_one({"clubId": club_id, "tableId": table_id}, {"_id": 1})
    if session:
        raise HTTPException(400, "Table has an active session — stop or cancel it first")
    await db.tables.delete_one({"clubId": club_id, "id": table_id})
    await add_log(db, club_id, "ADMIN", f"Table deleted · {table['name']}")
    return {"ok": True, "deleted": table_id}
