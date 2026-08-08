"""DB-backed service helpers: logs, membership sales, balances, stats."""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from .utils import (
    expiry_from_days,
    fmt_money,
    member_type_from_balances,
    money,
    now_iso,
    today_key,
    uid,
)

PROJECTION = {"_id": 0}


# --------------------------------------------------------------------- logs

async def add_log(
    db: AsyncIOMotorDatabase,
    club_id: str,
    tag: str,
    message: str,
    *,
    member_id: Optional[str] = None,
    member_name: Optional[str] = None,
    type: Optional[str] = None,
    amount: Optional[float] = None,
    mode: Optional[str] = None,
    note: Optional[str] = None,
    ref_type: Optional[str] = None,
    ref_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Write a rich activity/payment log entry for a club."""
    doc = {
        "id": uid(),
        "clubId": club_id,
        "memberId": member_id,
        "memberName": member_name,
        "tag": tag,  # BILLING | PAYMENT | WARNING | ADMIN
        "message": message,
        "type": type,  # payment | due_add | wallet_topup | refund | adjustment
        "amount": money(amount) if amount is not None else None,
        "mode": mode,
        "note": note,
        "refType": ref_type,  # frame | item_bill | manual | membership
        "refId": ref_id,
        "createdAt": now_iso(),
    }
    await db.logs.insert_one(dict(doc))
    return doc


# -------------------------------------------------------- membership sales

async def record_membership_sale(
    db: AsyncIOMotorDatabase,
    club_id: str,
    member: Dict[str, Any],
    plan: Dict[str, Any],
    mode: str,
) -> Dict[str, Any]:
    """Persist a MembershipSale and the matching PAYMENT ledger entry."""
    sale = {
        "id": uid(),
        "clubId": club_id,
        "memberId": member["id"],
        "memberName": member.get("name"),
        "planId": plan["id"],
        "planName": plan.get("name"),
        "planType": plan.get("type"),
        "amount": money(plan.get("amount")),
        "value": money(plan.get("value")),
        "tableDiscountPercent": money(plan.get("tableDiscountPercent")),
        "mode": mode,
        "createdAt": now_iso(),
    }
    await db.membership_sales.insert_one(dict(sale))
    await add_log(
        db,
        club_id,
        "PAYMENT",
        f"Membership sold · {member.get('name')} · {plan.get('name')} · "
        f"collected {fmt_money(plan.get('amount'))} via {mode.upper()}",
        member_id=member["id"],
        member_name=member.get("name"),
        type="payment",
        amount=sale["amount"],
        mode=mode,
        ref_type="membership",
        ref_id=sale["id"],
    )
    return sale


def apply_plan_to_member_fields(member: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    """Apply plan benefits to a member dict (pure; caller persists).

    wallet  -> +plan.value wallet credit
    pass    -> +int(plan.value) pass frames
    monthly -> premium tableDiscountPercent
    Always records plan identity + expiry. Returns the mutated member dict.
    """
    member["planId"] = plan["id"]
    member["planName"] = plan.get("name")
    member["planType"] = plan.get("type")
    member["planExpiresAt"] = expiry_from_days(plan.get("days"))
    if plan.get("type") == "wallet":
        member["walletBalance"] = money(member.get("walletBalance", 0) + money(plan.get("value")))
    elif plan.get("type") == "pass":
        member["passFramesLeft"] = int(member.get("passFramesLeft", 0)) + int(plan.get("value") or 0)
    elif plan.get("type") == "monthly":
        member["tableDiscountPercent"] = money(plan.get("tableDiscountPercent"))
    member["type"] = member_type_from_balances(member)
    member["updatedAt"] = now_iso()
    return member


# ----------------------------------------------------------------- balances

async def apply_member_balances(
    db: AsyncIOMotorDatabase,
    club_id: str,
    member_id: str,
    *,
    wallet_delta: float = 0.0,
    due_delta: float = 0.0,
    pass_delta: int = 0,
) -> Dict[str, Any]:
    """Apply signed balance deltas to a member (never below zero)."""
    member = await db.members.find_one({"clubId": club_id, "id": member_id}, PROJECTION)
    if not member:
        raise HTTPException(404, "Member not found")
    member["walletBalance"] = max(0.0, money(member.get("walletBalance") + wallet_delta))
    member["dueAmount"] = max(0.0, money(member.get("dueAmount") + due_delta))
    member["passFramesLeft"] = max(0, int(member.get("passFramesLeft") or 0) + int(pass_delta))
    member["type"] = member_type_from_balances(member)
    member["updatedAt"] = now_iso()
    await db.members.update_one(
        {"clubId": club_id, "id": member_id},
        {"$set": {
            "walletBalance": member["walletBalance"],
            "dueAmount": member["dueAmount"],
            "passFramesLeft": member["passFramesLeft"],
            "type": member["type"],
            "updatedAt": member["updatedAt"],
        }},
    )
    return member


# -------------------------------------------------------------------- stats

async def compute_stats(db: AsyncIOMotorDatabase, club: Dict[str, Any]) -> Dict[str, Any]:
    """Compute live club stats: Total Due, Today Earnings, Due Limit, counts."""
    club_id = club["id"]
    settings = club.get("settings") or {}

    total_due = 0.0
    active_members = 0
    async for m in db.members.find(
        {"clubId": club_id, "active": {"$ne": False}},
        {"_id": 0, "dueAmount": 1},
    ):
        total_due += money(m.get("dueAmount"))
        active_members += 1

    # Today Earnings = PAYMENT ledger rows created today (money received).
    day_start = f"{today_key()}T00:00:00.000Z"
    today_earnings = 0.0
    async for log in db.logs.find(
        {"clubId": club_id, "tag": "PAYMENT", "createdAt": {"$gte": day_start}},
        {"_id": 0, "amount": 1},
    ):
        today_earnings += money(log.get("amount"))

    active_sessions = await db.sessions.count_documents({"clubId": club_id})

    return {
        "clubId": club_id,
        "totalDue": money(total_due),
        "todayEarnings": money(today_earnings),
        "dueLimit": money(settings.get("dueLimit")),
        "activeMembers": active_members,
        "activeSessions": active_sessions,
        "today": today_key(),
        "currency": settings.get("currency", "INR"),
        "currencySymbol": settings.get("currencySymbol", "₹"),
    }


# ------------------------------------------------- membership expiry sweep

async def sweep_expired_memberships(db, club: Dict[str, Any]) -> int:
    """Members whose plan date crossed: mail them (once), log it, flag it.

    Idempotent via `expiryMailSentAt`; runs on data loads so it works without
    a cron. Emails are recorded-and-sent by app/mail (never raises).
    """
    from .mail import send_and_record, tpl_plan_expired  # deferred: no import cycle

    count = 0
    cursor = db.members.find(
        {
            "clubId": club["id"],
            "planId": {"$ne": None},
            "planExpiresAt": {"$ne": None, "$lt": now_iso()},
            "expiryMailSentAt": None,
        },
        PROJECTION,
    )
    async for m in cursor:
        await db.members.update_one(
            {"id": m["id"]}, {"$set": {"expiryMailSentAt": now_iso()}}
        )
        subject, html = tpl_plan_expired(club.get("name") or "Club", m)
        doc = await send_and_record(
            db,
            to=m.get("email"),
            subject=subject,
            html=html,
            kind="plan_expired",
            club_id=club["id"],
            member_id=m["id"],
        )
        await add_log(
            db,
            club["id"],
            "WARNING",
            f"Membership expired · {m.get('name')} · {m.get('planName')}"
            + (" · expiry email sent" if m.get("email") and doc.get("sent")
               else " · email recorded (no SMTP)" if m.get("email")
               else " · no email on profile"),
            member_id=m["id"],
            member_name=m.get("name"),
        )
        count += 1
    return count

