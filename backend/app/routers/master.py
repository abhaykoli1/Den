"""Master Admin SaaS panel: users, account subscriptions, seller plan catalog."""
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import require_master, subscription_state
from ..database import get_db
from ..mail import send_and_record, tpl_subscription
from ..models import (
    MasterSubscriptionPatchIn,
    MasterUserPatchIn,
    SellerPlanIn,
    SellerPlanPatchIn,
)
from ..services import PROJECTION
from ..utils import expiry_from_days, money, now_iso, parse_iso, uid

router = APIRouter(prefix="/master", tags=["master"],
                   dependencies=[Depends(require_master)])


# ---------------------------------------------------------------- overview

@router.get("/overview")
async def overview(db: AsyncIOMotorDatabase = Depends(get_db)):
    users = [u async for u in db.users.find({}, PROJECTION).sort("createdAt", -1)]
    clubs = [c async for c in db.clubs.find({}, PROJECTION).sort("createdAt", -1)]

    active_subs = 0
    mrr = 0.0
    for u in users:
        ok, _ = subscription_state(u)
        if ok:
            active_subs += 1
            sub = u.get("subscription") or {}
            price = money(sub.get("price"))
            mrr += price if sub.get("billingCycle") == "monthly" else price / 12.0

    stats = {
        "totalUsers": len(users),
        "activeUsers": sum(1 for u in users if u.get("active", True)),
        "totalClubs": len(clubs),
        "activeSubscriptions": active_subs,
        "monthlyRecurringRevenue": money(mrr),
    }
    return {"stats": stats, "users": users, "clubs": clubs}


# ------------------------------------------------------------------- users

async def _get_user(db: AsyncIOMotorDatabase, user_id: str) -> Dict[str, Any]:
    user = await db.users.find_one({"id": user_id}, PROJECTION)
    if not user:
        raise HTTPException(404, "User not found")
    return user


@router.get("/mailouts")
async def list_mailouts(db: AsyncIOMotorDatabase = Depends(get_db)):
    """Every email the system produced (dev: recorded-only; prod: sent ones
    flagged `sent: true`). Proof + audit trail for owners/masters."""
    cursor = db.mailouts.find({}, PROJECTION)
    docs = [d async for d in cursor.sort("createdAt", -1).limit(200)]
    for d in docs:
        d.pop("html", None)  # list view stays light; content lives server-side
    return docs


@router.patch("/users/{user_id}")
async def update_user(user_id: str, payload: MasterUserPatchIn,
                      db: AsyncIOMotorDatabase = Depends(get_db)):
    await _get_user(db, user_id)
    data = payload.model_dump(exclude_unset=True)
    updates: Dict[str, Any] = {}
    if "role" in data and data["role"]:
        updates["role"] = data["role"]
    if "active" in data:
        updates["active"] = bool(data["active"])
    if "clubIds" in data and data["clubIds"] is not None:
        updates["clubIds"] = list(dict.fromkeys(data["clubIds"]))
    if not updates:
        raise HTTPException(400, "Nothing to update")
    updates["updatedAt"] = now_iso()
    await db.users.update_one({"id": user_id}, {"$set": updates})
    return await _get_user(db, user_id)


# ---------------------------------------------------- account subscriptions

def _validate_iso(value: str, field: str) -> str:
    try:
        parse_iso(value)
    except Exception:
        raise HTTPException(400, f"{field} must be an ISO-8601 timestamp")
    return value


async def _apply_subscription_patch(
    db: AsyncIOMotorDatabase, user_id: str, payload: MasterSubscriptionPatchIn
) -> Dict[str, Any]:
    user = await _get_user(db, user_id)
    sub: Dict[str, Any] = dict(user.get("subscription") or {})
    old_status = sub.get("status")
    data = payload.model_dump(exclude_unset=True)

    if data.get("planId"):
        plan = await db.subscription_plans.find_one({"id": data["planId"]}, PROJECTION)
        if not plan:
            raise HTTPException(404, "Subscription plan not found")
        sub.update({
            "planId": plan["id"],
            "planName": plan.get("name"),
            "price": money(plan.get("price")),
            "billingCycle": plan.get("billingCycle", "monthly"),
            "durationDays": int(plan.get("durationDays") or 30),
            "maxClubs": int(plan.get("maxClubs") or 1),
        })

    for key in ("planName", "status", "billingCycle"):
        if key in data and data[key] is not None:
            sub[key] = data[key]
    for key in ("price", "durationDays", "maxClubs"):
        if key in data and data[key] is not None:
            sub[key] = money(data[key]) if key == "price" else int(data[key])
    for key in ("startsAt", "expiresAt"):
        if key in data:
            sub[key] = _validate_iso(data[key], key) if data[key] else None
    if "notes" in data:
        sub["notes"] = data["notes"]

    # Convenience: activating/trialing without an expiry computes one from duration.
    if sub.get("status") in ("active", "trial"):
        if not sub.get("startsAt"):
            sub["startsAt"] = now_iso()
        if not sub.get("expiresAt") and int(sub.get("durationDays") or 0) > 0:
            sub["expiresAt"] = expiry_from_days(int(sub["durationDays"]))

    sub["updatedAt"] = now_iso()
    await db.users.update_one(
        {"id": user_id}, {"$set": {"subscription": sub, "updatedAt": now_iso()}}
    )
    # Status change (pending→active, trial start, etc.) lands in the owner's
    # inbox automatically — the exact promise the app makes to sellers.
    new_status = sub.get("status")
    if new_status != old_status and new_status in ("trial", "active", "pending"):
        try:
            subject, html = tpl_subscription(user.get("name") or "Boss", sub)
            await send_and_record(
                db, to=user.get("email"), subject=subject, html=html,
                kind="subscription", user_id=user_id,
            )
        except Exception:
            pass  # email kabhi admin action nahi rokta
    return await _get_user(db, user_id)


@router.patch("/users/{user_id}/subscription")
async def update_user_subscription(user_id: str, payload: MasterSubscriptionPatchIn,
                                   db: AsyncIOMotorDatabase = Depends(get_db)):
    return await _apply_subscription_patch(db, user_id, payload)


@router.delete("/users/{user_id}/subscription")
async def delete_user_subscription(user_id: str,
                                   db: AsyncIOMotorDatabase = Depends(get_db)):
    await _get_user(db, user_id)
    await db.users.update_one(
        {"id": user_id}, {"$set": {"subscription": None, "updatedAt": now_iso()}}
    )
    return await _get_user(db, user_id)


@router.patch("/clubs/{club_id}/subscription")
async def update_club_subscription(club_id: str, payload: MasterSubscriptionPatchIn,
                                   db: AsyncIOMotorDatabase = Depends(get_db)):
    """Backward-compatible helper for migrated data: edits the owner's subscription."""
    club = await db.clubs.find_one({"id": club_id}, PROJECTION)
    if not club:
        raise HTTPException(404, "Club not found")
    owner = club.get("ownerUserId")
    if not owner:
        raise HTTPException(404, "Club has no owner account")
    return await _apply_subscription_patch(db, owner, payload)


# ---------------------------------------------------------- seller plans

@router.post("/subscription-plans", status_code=201)
async def create_seller_plan(payload: SellerPlanIn,
                             db: AsyncIOMotorDatabase = Depends(get_db)):
    plan = {
        "id": uid(),
        "name": payload.name.strip(),
        "description": payload.description,
        "price": money(payload.price),
        "billingCycle": payload.billingCycle,
        "durationDays": int(payload.durationDays),
        "trialDays": int(payload.trialDays),
        "maxClubs": int(payload.maxClubs),
        "features": list(payload.features or []),
        "active": bool(payload.active),
        "recommended": bool(payload.recommended),
        "sortOrder": int(payload.sortOrder),
        "createdAt": now_iso(),
        "updatedAt": now_iso(),
    }
    await db.subscription_plans.insert_one(dict(plan))
    return plan


async def _get_seller_plan(db: AsyncIOMotorDatabase, plan_id: str) -> Dict[str, Any]:
    plan = await db.subscription_plans.find_one({"id": plan_id}, PROJECTION)
    if not plan:
        raise HTTPException(404, "Subscription plan not found")
    return plan


@router.patch("/subscription-plans/{plan_id}")
async def update_seller_plan(plan_id: str, payload: SellerPlanPatchIn,
                             db: AsyncIOMotorDatabase = Depends(get_db)):
    await _get_seller_plan(db, plan_id)
    data = payload.model_dump(exclude_unset=True)
    updates = {k: v for k, v in data.items() if v is not None}
    for key in ("price",):
        if key in updates:
            updates[key] = money(updates[key])
    for key in ("durationDays", "trialDays", "maxClubs", "sortOrder"):
        if key in updates:
            updates[key] = int(updates[key])
    if updates:
        updates["updatedAt"] = now_iso()
        await db.subscription_plans.update_one({"id": plan_id}, {"$set": updates})
    return await _get_seller_plan(db, plan_id)


@router.post("/subscription-plans/{plan_id}/toggle-active")
async def toggle_seller_plan(plan_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    plan = await _get_seller_plan(db, plan_id)
    new_state = not plan.get("active", True)
    await db.subscription_plans.update_one(
        {"id": plan_id}, {"$set": {"active": new_state, "updatedAt": now_iso()}}
    )
    return await _get_seller_plan(db, plan_id)


@router.delete("/subscription-plans/{plan_id}")
async def delete_seller_plan(plan_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    await _get_seller_plan(db, plan_id)
    await db.subscription_plans.delete_one({"id": plan_id})
    return {"ok": True, "deleted": plan_id}
