"""Member CRUD, membership-plan assignment/sales and due payments."""
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import get_club_or_403, get_current_user, require_subscription
from ..database import get_db
from ..mail import send_and_record, tpl_balance_notify, tpl_plan_sold
from ..models import MemberIn, MemberNotifyIn, MemberPatchIn, PaymentIn
from ..services import (
    PROJECTION,
    add_log,
    apply_plan_to_member_fields,
    record_membership_sale,
)
from ..utils import (
    fmt_money,
    member_type_from_balances,
    money,
    now_iso,
    uid,
)

router = APIRouter(prefix="/clubs/{club_id}/members", tags=["members"])


def _clear_plan(member: Dict[str, Any]) -> None:
    member["planId"] = None
    member["planName"] = None
    member["planType"] = None
    member["planExpiresAt"] = None
    member["tableDiscountPercent"] = 0


def _norm_expiry_iso(value: str) -> Optional[str]:
    """Accept 'YYYY-MM-DD' or full ISO; store normalized like now_iso() ('...Z')
    so lexicographic '$lt' sweeps stay sound. Returns None when blank."""
    v = value.strip()
    if not v:
        return None
    try:
        dtv = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(400, "planExpiresAt must be an ISO date (e.g. 2026-09-01 or a full timestamp)")
    if dtv.tzinfo is None:
        dtv = dtv.replace(tzinfo=timezone.utc)
    return dtv.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


async def _get_plan(db: AsyncIOMotorDatabase, club_id: str, plan_id: str) -> Dict[str, Any]:
    plan = await db.plans.find_one({"clubId": club_id, "id": plan_id}, PROJECTION)
    if not plan:
        raise HTTPException(404, "Membership plan not found")
    if not plan.get("active", True):
        raise HTTPException(400, "Membership plan is disabled")
    return plan


async def _sell_plan(
    db: AsyncIOMotorDatabase,
    club_id: str,
    member: Dict[str, Any],
    plan: Dict[str, Any],
    mode: str,
    club: Optional[Dict[str, Any]] = None,
) -> None:
    """Apply plan benefits, create the MembershipSale and PAYMENT log.

    The member's own email id gets a welcome/update mail for the plan
    (wallet credit, pass frames, validity) — recorded even without SMTP.
    """
    apply_plan_to_member_fields(member, plan)
    member["type"] = plan.get("type")  # wallet plan -> wallet, etc.
    member.pop("expiryMailSentAt", None)  # fresh plan → fresh expiry cycle
    await record_membership_sale(db, club_id, member, plan, mode)
    try:
        subject, html = tpl_plan_sold((club or {}).get("name") or "Club", member, plan)
        await send_and_record(
            db,
            to=member.get("email"),
            subject=subject,
            html=html,
            kind="plan_sold",
            club_id=club_id,
            member_id=member["id"],
        )
    except Exception:
        pass  # email kabhi sale nahi rokta


@router.get("")
async def list_members(club_id: str,
                       user: dict = Depends(get_current_user),
                       db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    cursor = db.members.find({"clubId": club_id}, PROJECTION)
    return [m async for m in cursor.sort("name", 1)]


@router.post("", status_code=201)
async def create_member(club_id: str, payload: MemberIn,
                        user: dict = Depends(require_subscription),
                        db: AsyncIOMotorDatabase = Depends(get_db)):
    club = await get_club_or_403(db, club_id, user)
    now = now_iso()
    member: Dict[str, Any] = {
        "id": uid(),
        "clubId": club_id,
        "name": payload.name.strip(),
        "phone": (payload.phone or "").strip(),
        "email": payload.email,
        "type": "regular",
        "walletBalance": money(payload.walletBalance),
        "dueAmount": money(payload.dueAmount),
        "passFramesLeft": int(payload.passFramesLeft),
        "planId": None,
        "planName": None,
        "planType": None,
        "planExpiresAt": None,
        "tableDiscountPercent": money(payload.tableDiscountPercent),
        "active": bool(payload.active),
        "notes": payload.notes,
        "createdAt": now,
        "updatedAt": now,
    }
    if payload.planId:
        plan = await _get_plan(db, club_id, payload.planId)
        await _sell_plan(db, club_id, member, plan, payload.planPaymentMode, club)
    if not member.get("planId"):
        member["type"] = member_type_from_balances(member)
    await db.members.insert_one(dict(member))
    await add_log(db, club_id, "ADMIN", f"Member added · {member['name']}",
                  member_id=member["id"], member_name=member["name"])
    return member


async def _get_member(db: AsyncIOMotorDatabase, club_id: str, member_id: str) -> Dict[str, Any]:
    member = await db.members.find_one({"clubId": club_id, "id": member_id}, PROJECTION)
    if not member:
        raise HTTPException(404, "Member not found")
    return member


@router.patch("/{member_id}")
async def update_member(club_id: str, member_id: str, payload: MemberPatchIn,
                        user: dict = Depends(require_subscription),
                        db: AsyncIOMotorDatabase = Depends(get_db)):
    club = await get_club_or_403(db, club_id, user)
    member = await _get_member(db, club_id, member_id)
    data = payload.model_dump(exclude_unset=True)

    if "name" in data:
        member["name"] = data["name"].strip()
    if "phone" in data:
        member["phone"] = (data["phone"] or "").strip()
    if "email" in data:
        member["email"] = data["email"]
    if "notes" in data:
        member["notes"] = data["notes"]
    if "active" in data:
        member["active"] = bool(data["active"])
    if "walletBalance" in data:
        member["walletBalance"] = money(data["walletBalance"])
    if "dueAmount" in data:
        member["dueAmount"] = money(data["dueAmount"])
    if "passFramesLeft" in data:
        member["passFramesLeft"] = int(data["passFramesLeft"])
    if "tableDiscountPercent" in data:
        member["tableDiscountPercent"] = money(data["tableDiscountPercent"])
    if "planExpiresAt" in data:
        member["planExpiresAt"] = _norm_expiry_iso(data["planExpiresAt"] or "")
        # Admin moved the date — re-arm the one-shot expiry mailer so the member
        # gets one fresh mail whenever the plan truly runs out again.
        member.pop("expiryMailSentAt", None)

    # Membership plan handling: sell only on a *new/different* plan selection;
    # re-saving the same plan is "Already assigned" and never charges twice.
    if "planId" in data:
        wanted: Optional[str] = data["planId"] or None
        current: Optional[str] = member.get("planId")
        if wanted is None and current is not None:
            _clear_plan(member)
        elif wanted is not None and wanted != current:
            plan = await _get_plan(db, club_id, wanted)
            await _sell_plan(db, club_id, member, plan, payload.planPaymentMode, club)
        # wanted == current -> Already assigned: no benefits, no sale.

    member["type"] = member_type_from_balances(member)
    member["updatedAt"] = now_iso()
    await db.members.replace_one({"clubId": club_id, "id": member_id}, member)
    await add_log(db, club_id, "ADMIN", f"Member updated · {member['name']}",
                  member_id=member_id, member_name=member["name"])
    return member


@router.post("/{member_id}/notify")
async def notify_member_balance(club_id: str, member_id: str, payload: MemberNotifyIn,
                                user: dict = Depends(require_subscription),
                                db: AsyncIOMotorDatabase = Depends(get_db)):
    """Player card → one-tap balance/pass update to the member's email id."""
    club = await get_club_or_403(db, club_id, user)
    member = await _get_member(db, club_id, member_id)
    email_addr = member.get("email")
    if not email_addr:
        raise HTTPException(400, "No email on this member — add the email id on the player card first.")
    subject, html = tpl_balance_notify(club.get("name") or "Club", member)
    doc = await send_and_record(
        db,
        to=email_addr,
        subject=subject,
        html=html,
        kind="balance_notify",
        club_id=club_id,
        member_id=member_id,
    )
    await add_log(
        db, club_id, "ADMIN",
        f"Balance notification sent · {member.get('name')} · {email_addr}"
        + ("" if doc.get("sent") else " (recorded — SMTP not configured)"),
        member_id=member_id, member_name=member.get("name"),
    )
    return {"ok": True, "email": email_addr, "sent": bool(doc.get("sent"))}


@router.delete("/{member_id}")
async def delete_member(club_id: str, member_id: str,
                        user: dict = Depends(require_subscription),
                        db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    member = await _get_member(db, club_id, member_id)
    in_session = await db.sessions.find_one(
        {"clubId": club_id, "players.memberId": member_id}, {"_id": 1}
    )
    if in_session:
        raise HTTPException(
            400, "Member is in an active session — finish or cancel the table first"
        )
    await db.members.delete_one({"clubId": club_id, "id": member_id})
    await add_log(db, club_id, "ADMIN", f"Member deleted · {member['name']}",
                  member_id=member_id, member_name=member["name"])
    return {"ok": True, "deleted": member_id}


@router.post("/{member_id}/payments", status_code=201)
async def record_payment(club_id: str, member_id: str, payload: PaymentIn,
                         user: dict = Depends(require_subscription),
                         db: AsyncIOMotorDatabase = Depends(get_db)):
    """Manual due payment (Due Desk). Partial payments allowed."""
    await get_club_or_403(db, club_id, user)
    member = await _get_member(db, club_id, member_id)
    amount = money(payload.amount)
    current_due = money(member.get("dueAmount"))
    if current_due <= 0:
        raise HTTPException(400, "Member has no pending due")
    if amount > current_due:
        raise HTTPException(
            400, f"Amount exceeds pending due ({fmt_money(current_due)})"
        )
    member["dueAmount"] = money(current_due - amount)
    member["type"] = member_type_from_balances(member)
    member["updatedAt"] = now_iso()
    await db.members.update_one(
        {"clubId": club_id, "id": member_id},
        {"$set": {"dueAmount": member["dueAmount"], "type": member["type"],
                  "updatedAt": member["updatedAt"]}},
    )
    log = await add_log(
        db, club_id, "PAYMENT",
        f"Due payment received · {member['name']} · {fmt_money(amount)} via "
        f"{payload.mode.upper()} · due left {fmt_money(member['dueAmount'])}",
        member_id=member_id,
        member_name=member["name"],
        type="payment",
        amount=amount,
        mode=payload.mode,
        note=payload.note,
        ref_type="manual",
    )
    return {"member": member, "log": log}
