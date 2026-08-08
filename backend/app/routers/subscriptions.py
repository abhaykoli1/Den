"""Account-facing subscription routes (usable even while club APIs are locked)."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import get_current_user
from ..database import get_db
from ..mail import send_and_record, tpl_subscription
from ..models import SubscriptionSelectIn
from ..services import PROJECTION
from ..utils import expiry_from_days, now_iso, money

router = APIRouter(tags=["subscriptions"])


@router.get("/subscription-plans")
async def list_seller_plans(user: dict = Depends(get_current_user),
                            db: AsyncIOMotorDatabase = Depends(get_db)):
    """Active seller plans shown during onboarding."""
    plans = []
    cursor = db.subscription_plans.find({"active": {"$ne": False}}, PROJECTION)
    async for p in cursor.sort([("sortOrder", 1), ("price", 1)]):
        plans.append(p)
    return plans


@router.get("/account/subscription")
async def get_account_subscription(user: dict = Depends(get_current_user)):
    return {"subscription": user.get("subscription")}


@router.post("/account/subscription/select", status_code=200)
async def select_subscription(payload: SubscriptionSelectIn,
                              user: dict = Depends(get_current_user),
                              db: AsyncIOMotorDatabase = Depends(get_db)):
    if user.get("authDisabled"):
        raise HTTPException(400, "Subscriptions are not used when auth is disabled")
    plan = await db.subscription_plans.find_one(
        {"id": payload.planId, "active": {"$ne": False}}, PROJECTION
    )
    if not plan:
        raise HTTPException(404, "Subscription plan not found or inactive")

    now = now_iso()
    sub = {
        "planId": plan["id"],
        "planName": plan.get("name"),
        "price": money(plan.get("price")),
        "billingCycle": plan.get("billingCycle", "monthly"),
        "durationDays": int(plan.get("durationDays") or 30),
        "maxClubs": int(plan.get("maxClubs") or 1),
        "selectedAt": now,
        "updatedAt": now,
        "notes": None,
    }
    trial_days = int(plan.get("trialDays") or 0)
    if trial_days > 0:
        # Trial plans open immediately.
        sub["status"] = "trial"
        sub["startsAt"] = now
        sub["expiresAt"] = expiry_from_days(trial_days)
    else:
        # Paid/manual plans wait for Master Admin activation.
        sub["status"] = "pending"
        sub["startsAt"] = None
        sub["expiresAt"] = None

    await db.users.update_one(
        {"id": user["id"]}, {"$set": {"subscription": sub, "updatedAt": now}}
    )
    user = dict(user)
    user["subscription"] = sub

    # Welcome email — trial active ho ya activation pending, status ka poora
    # hisaab member ke inbox me (recorded even without SMTP in dev).
    try:
        subject, html = tpl_subscription(user.get("name") or "Boss", sub)
        await send_and_record(
            db, to=user.get("email"), subject=subject, html=html,
            kind="subscription", user_id=user["id"],
        )
    except Exception:
        pass  # email kabhi business flow nahi rokta
    return {"user": user, "subscription": sub}
