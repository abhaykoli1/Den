"""Club membership plans (wallet / pass / monthly) CRUD + enable/disable."""
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import get_club_or_403, get_current_user, require_subscription
from ..database import get_db
from ..models import PlanIn, PlanPatchIn
from ..services import PROJECTION, add_log
from ..utils import money, now_iso, uid

router = APIRouter(prefix="/clubs/{club_id}/plans", tags=["plans"])


def _plan_doc(club_id: str, payload: PlanIn) -> Dict[str, Any]:
    return {
        "id": uid(),
        "clubId": club_id,
        "name": payload.name.strip(),
        "type": payload.type,
        "amount": money(payload.amount),
        "value": money(payload.value),
        "days": int(payload.days),
        "tableDiscountPercent": money(payload.tableDiscountPercent),
        "isDefault": bool(payload.isDefault),
        "active": bool(payload.active),
        "description": payload.description,
        "createdAt": now_iso(),
    }


@router.get("")
async def list_plans(club_id: str,
                     user: dict = Depends(get_current_user),
                     db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    cursor = db.plans.find({"clubId": club_id}, PROJECTION)
    return [p async for p in cursor.sort("createdAt", 1)]


@router.post("", status_code=201)
async def create_plan(club_id: str, payload: PlanIn,
                      user: dict = Depends(require_subscription),
                      db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    if payload.isDefault:
        await db.plans.update_many({"clubId": club_id}, {"$set": {"isDefault": False}})
    plan = _plan_doc(club_id, payload)
    await db.plans.insert_one(dict(plan))
    await add_log(db, club_id, "ADMIN", f"Membership plan added · {plan['name']} ({plan['type']})")
    return plan


async def _get_plan(db: AsyncIOMotorDatabase, club_id: str, plan_id: str) -> Dict[str, Any]:
    plan = await db.plans.find_one({"clubId": club_id, "id": plan_id}, PROJECTION)
    if not plan:
        raise HTTPException(404, "Membership plan not found")
    return plan


@router.patch("/{plan_id}")
async def update_plan(club_id: str, plan_id: str, payload: PlanPatchIn,
                      user: dict = Depends(require_subscription),
                      db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    plan = await _get_plan(db, club_id, plan_id)
    data = payload.model_dump(exclude_unset=True)
    if data.pop("isDefault", False):
        await db.plans.update_many(
            {"clubId": club_id, "id": {"$ne": plan_id}}, {"$set": {"isDefault": False}}
        )
        data["isDefault"] = True
    updates: Dict[str, Any] = {}
    for key in ("name", "type", "amount", "value", "days",
                "tableDiscountPercent", "isDefault", "active", "description"):
        if key in data and data[key] is not None:
            updates[key] = data[key]
    if updates:
        for key in ("amount", "value", "tableDiscountPercent"):
            if key in updates:
                updates[key] = money(updates[key])
        await db.plans.update_one({"clubId": club_id, "id": plan_id}, {"$set": updates})
        await add_log(db, club_id, "ADMIN", f"Membership plan updated · {plan['name']}")
    return await _get_plan(db, club_id, plan_id)


@router.post("/{plan_id}/toggle-active")
async def toggle_plan(club_id: str, plan_id: str,
                      user: dict = Depends(require_subscription),
                      db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    plan = await _get_plan(db, club_id, plan_id)
    new_state = not plan.get("active", True)
    await db.plans.update_one({"clubId": club_id, "id": plan_id},
                              {"$set": {"active": new_state}})
    await add_log(db, club_id, "ADMIN",
                  f"Membership plan {'enabled' if new_state else 'disabled'} · {plan['name']}")
    return await _get_plan(db, club_id, plan_id)


@router.delete("/{plan_id}")
async def delete_plan(club_id: str, plan_id: str,
                      user: dict = Depends(require_subscription),
                      db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    plan = await _get_plan(db, club_id, plan_id)
    assigned = await db.members.find_one(
        {"clubId": club_id, "planId": plan_id, "active": {"$ne": False}}, {"_id": 1}
    )
    if assigned:
        raise HTTPException(
            400, "Plan is assigned to an active member — remove it from members first"
        )
    await db.plans.delete_one({"clubId": club_id, "id": plan_id})
    await add_log(db, club_id, "ADMIN", f"Membership plan deleted · {plan['name']}")
    return {"ok": True, "deleted": plan_id}
