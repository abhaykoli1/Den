"""Live table sessions: start, stop, resume, confirm (bill), cancel."""
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import get_club_or_403, get_current_user, require_subscription
from ..billing import (  # noqa: F401 (re-export)
    bill_items,
    confirm_session_billing,
    resolve_sides,
    restore_items_stock,
)
from ..database import get_db
from ..models import (
    SessionAdvanceIn,
    SessionConfirmIn,
    SessionGloveIn,
    SessionItemsIn,
    SessionMoveIn,
    SessionNoteIn,
    SessionStartIn,
)
from ..services import PROJECTION, add_log
from ..utils import fmt_money, money, now_iso, resolve_hourly, uid


def _merge_items(existing: List[Dict[str, Any]], new_lines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge priced bill lines by itemId (qty/amount/cost accumulate)."""
    merged: Dict[str, Dict[str, Any]] = {}
    for line in (existing or []) + (new_lines or []):
        key = line.get("itemId") or line.get("name")
        if key in merged:
            row = merged[key]
            row["qty"] = int(row.get("qty") or 0) + int(line.get("qty") or 0)
            row["amount"] = money(money(row.get("amount")) + money(line.get("amount")))
            row["costAmount"] = money(money(row.get("costAmount")) + money(line.get("costAmount")))
        else:
            merged[key] = dict(line)
    return list(merged.values())

router = APIRouter(prefix="/clubs/{club_id}/sessions", tags=["sessions"])


async def _get_session(db: AsyncIOMotorDatabase, club_id: str, session_id: str) -> Dict[str, Any]:
    session = await db.sessions.find_one({"clubId": club_id, "id": session_id}, PROJECTION)
    if not session:
        raise HTTPException(404, "Session not found")
    return session


@router.get("")
async def list_sessions(club_id: str,
                        user: dict = Depends(get_current_user),
                        db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    cursor = db.sessions.find({"clubId": club_id}, PROJECTION)
    return [s async for s in cursor.sort("startedAt", -1)]


@router.post("", status_code=201)
async def start_session(club_id: str, payload: SessionStartIn,
                        user: dict = Depends(require_subscription),
                        db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    table = await db.tables.find_one({"clubId": club_id, "id": payload.tableId}, PROJECTION)
    if not table:
        raise HTTPException(404, "Table not found")
    if not table.get("active", True):
        raise HTTPException(400, "Table is disabled")
    existing = await db.sessions.find_one(
        {"clubId": club_id, "tableId": payload.tableId}, {"_id": 1}
    )
    if existing:
        raise HTTPException(400, "Table already has an active session")

    players: List[Dict[str, Any]] = []
    for i, p in enumerate(payload.players):
        label = p.label.strip()
        member_id = p.memberId or None
        if p.type == "member":
            if not member_id:
                raise HTTPException(400, f"Player {i + 1}: member selection required")
            member = await db.members.find_one(
                {"clubId": club_id, "id": member_id}, PROJECTION
            )
            if not member:
                raise HTTPException(400, f"Player {i + 1}: member not found")
            if not label:
                label = member.get("name")
        players.append({
            "id": uid(),
            "slot": p.slot or f"P{i + 1}",
            "label": label or f"Player {i + 1}",
            "type": p.type,
            "memberId": member_id,
            "isWinner": False,
            "team": p.team if payload.matchMode == "2v2" else None,
        })

    member_ids = [p["memberId"] for p in players if p.get("memberId")]
    if len(set(member_ids)) != len(member_ids):
        raise HTTPException(400, "The same member cannot occupy multiple player slots")

    player_count = len(players)
    if player_count < 2 or player_count > 4:
        raise HTTPException(400, "Sessions need between 2 and 4 players")
    if payload.matchMode == "2v2":
        resolve_sides(players, "2v2", winning_team="A")  # validates 2+2 teams

    rate = table.get("rate") or {}
    hourly_rate, is_peak = resolve_hourly(rate, player_count)

    # Gloves issued from the counter — price is STAMPED from the table at
    # start time so a later price change never rewrites running sessions.
    glove_unit = money(rate.get("glovePrice"))
    glove_seats = sorted({i for i in (payload.gloveSeatIndexes or []) if isinstance(i, int)})
    gloves = [
        {
            "playerId": players[i]["id"],
            "label": players[i]["label"],
            "memberId": players[i].get("memberId"),
            "price": glove_unit,
            "returned": False,
        }
        for i in glove_seats
        if 0 <= i < len(players)
    ] if glove_unit > 0 else []

    session = {
        "id": uid(),
        "tableId": table["id"],
        "tableName": table.get("name"),
        "clubId": club_id,
        "startedAt": now_iso(),
        "endedAt": None,
        "players": players,
        "playerCount": player_count,
        "hourlyRate": money(hourly_rate),
        "peak": bool(is_peak),
        "minCharge": money(rate.get("minCharge")),
        "matchMode": payload.matchMode,
        "itemsTotal": 0,
        "items": [],
        "discount": 0,
        "advancePaid": 0,
        "notes": payload.notes,
        "gloves": gloves,
        "billingLock": False,
    }
    await db.sessions.insert_one(dict(session))
    names = ", ".join(p["label"] for p in players)
    await add_log(db, club_id, "BILLING",
                  f"Session started · {table.get('name')} · {names}"
                  + (f" · 2v2" if payload.matchMode == "2v2" else "")
                  + (f" · peak rate" if is_peak else "")
                  + (f" · gloves out: {len(gloves)} × {fmt_money(glove_unit)}" if gloves else ""))
    return session


@router.post("/{session_id}/advance", status_code=200)
async def add_session_advance(club_id: str, session_id: str, payload: SessionAdvanceIn,
                              user: dict = Depends(require_subscription),
                              db: AsyncIOMotorDatabase = Depends(get_db)):
    """Counter quick-action: collect extra advance while the timer is running."""
    await get_club_or_403(db, club_id, user)
    session = await _get_session(db, club_id, session_id)
    if session.get("endedAt"):
        raise HTTPException(400, "Session is stopped — handle payment on the final bill")
    amount = money(payload.amount)
    session["advancePaid"] = money(money(session.get("advancePaid")) + amount)
    await db.sessions.update_one(
        {"clubId": club_id, "id": session_id},
        {"$set": {"advancePaid": session["advancePaid"]}},
    )
    await add_log(db, club_id, "BILLING",
                  f"Advance added · {session.get('tableName')} · +{fmt_money(amount)}"
                  f" (total {fmt_money(session['advancePaid'])})")
    # Money-in-hand NOW — the PAYMENT ledger entry belongs to the day (and
    # hour) it was collected; the final frame bill logs only the remainder.
    await add_log(db, club_id, "PAYMENT",
                  f"Advance received · {fmt_money(amount)} via {payload.mode.upper()} · "
                  f"Live session · {session.get('tableName')}",
                  type="payment", amount=amount, mode=payload.mode,
                  ref_type="frame", ref_id=None)
    return session


@router.patch("/{session_id}", status_code=200)
async def update_session_note(club_id: str, session_id: str, payload: SessionNoteIn,
                              user: dict = Depends(require_subscription),
                              db: AsyncIOMotorDatabase = Depends(get_db)):
    """Counter quick-action: attach/edit a note on the live session."""
    await get_club_or_403(db, club_id, user)
    session = await _get_session(db, club_id, session_id)
    if session.get("endedAt"):
        raise HTTPException(400, "Session is stopped")
    session["notes"] = payload.notes.strip() or None
    await db.sessions.update_one(
        {"clubId": club_id, "id": session_id},
        {"$set": {"notes": session["notes"]}},
    )
    return session


@router.post("/{session_id}/gloves/return", status_code=200)
async def set_glove_returned(club_id: str, session_id: str, payload: SessionGloveIn,
                             user: dict = Depends(require_subscription),
                             db: AsyncIOMotorDatabase = Depends(get_db)):
    """Counter quick-action: mark a player's glove returned / back out again.

    Only UNreturned gloves are charged at billing. Allowed while the session
    is running or stopped-but-unbilled; never after the bill is locked.
    """
    await get_club_or_403(db, club_id, user)
    session = await _get_session(db, club_id, session_id)
    if session.get("billingLock"):
        raise HTTPException(400, "Bill is already locked — glove status cannot change now")
    gloves = session.get("gloves") or []
    glove = next((g for g in gloves if g.get("playerId") == payload.playerId), None)
    if not glove:
        raise HTTPException(404, "No glove assigned to that player on this session")
    if bool(glove.get("returned")) == bool(payload.returned):
        return session  # nothing to change; stay idempotent
    await db.sessions.update_one(
        {"clubId": club_id, "id": session_id, "gloves.playerId": payload.playerId},
        {"$set": {"gloves.$.returned": bool(payload.returned)}},
    )
    if payload.returned:
        await add_log(db, club_id, "BILLING",
                      f"Glove returned · {glove.get('label')} · {session.get('tableName')}"
                      f" (no charge of {fmt_money(glove.get('price'))})")
    else:
        await add_log(db, club_id, "WARNING",
                      f"Glove back out again · {glove.get('label')} · {session.get('tableName')}"
                      f" — {fmt_money(glove.get('price'))} will be charged if not returned")
    return await _get_session(db, club_id, session_id)


@router.post("/{session_id}/move", status_code=200)
async def move_session_table(club_id: str, session_id: str, payload: SessionMoveIn,
                             user: dict = Depends(require_subscription),
                             db: AsyncIOMotorDatabase = Depends(get_db)):
    """Counter quick-action: shift the running session to a free table.

    Rate is re-resolved from the target table (per-player rate + peak window);
    the timer keeps running from the original startedAt.
    """
    await get_club_or_403(db, club_id, user)
    session = await _get_session(db, club_id, session_id)
    if session.get("endedAt"):
        raise HTTPException(400, "Session is stopped — resume it before moving")
    target = await db.tables.find_one({"clubId": club_id, "id": payload.tableId}, PROJECTION)
    if not target:
        raise HTTPException(404, "Target table not found")
    if not target.get("active", True):
        raise HTTPException(400, "Target table is disabled")
    if target["id"] == session.get("tableId"):
        raise HTTPException(400, "Session is already on this table")
    busy = await db.sessions.find_one(
        {"clubId": club_id, "tableId": payload.tableId, "id": {"$ne": session_id}}, {"_id": 1}
    )
    if busy:
        raise HTTPException(400, f"{target.get('name')} already has an active session")

    rate = target.get("rate") or {}
    hourly_rate, is_peak = resolve_hourly(rate, int(session.get("playerCount") or 2))
    updates = {
        "tableId": target["id"],
        "tableName": target.get("name"),
        "hourlyRate": money(hourly_rate),
        "peak": bool(is_peak),
        "minCharge": money(rate.get("minCharge")),
    }
    session.update(updates)
    await db.sessions.update_one(
        {"clubId": club_id, "id": session_id}, {"$set": updates}
    )
    await add_log(db, club_id, "BILLING",
                  f"Session moved · {session.get('tableName')} (rate {fmt_money(hourly_rate)}/hr"
                  + (f" · peak" if is_peak else "") + ")")
    return session


@router.post("/{session_id}/items", status_code=201)
async def add_session_items(club_id: str, session_id: str, payload: SessionItemsIn,
                            user: dict = Depends(require_subscription),
                            db: AsyncIOMotorDatabase = Depends(get_db)):
    """Attach priced items to a live session (stock moves now; billed at confirm)."""
    await get_club_or_403(db, club_id, user)
    session = await _get_session(db, club_id, session_id)
    if session.get("endedAt"):
        raise HTTPException(400, "Session is stopped — add items on the final bill instead")
    priced, total = await bill_items(db, club_id, payload.items)
    session["items"] = _merge_items(session.get("items"), priced)
    session["itemsTotal"] = money(sum(money(l.get("amount")) for l in session["items"]))
    await db.sessions.update_one(
        {"clubId": club_id, "id": session_id},
        {"$set": {"items": session["items"], "itemsTotal": session["itemsTotal"]}},
    )
    summary = ", ".join(f"{l.get('name')} x{l.get('qty')}" for l in priced)
    await add_log(db, club_id, "BILLING",
                  f"Items added to session · {session.get('tableName')} · {summary} · {fmt_money(total)}")
    return session


@router.post("/{session_id}/stop")
async def stop_session(club_id: str, session_id: str,
                       user: dict = Depends(require_subscription),
                       db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    session = await _get_session(db, club_id, session_id)
    if session.get("endedAt"):
        raise HTTPException(400, "Session is already stopped")
    session["endedAt"] = now_iso()
    await db.sessions.update_one(
        {"clubId": club_id, "id": session_id}, {"$set": {"endedAt": session["endedAt"]}}
    )
    await add_log(db, club_id, "BILLING",
                  f"Session stopped · {session.get('tableName')} · final bill ready")
    return session


@router.post("/{session_id}/resume")
async def resume_session(club_id: str, session_id: str,
                         user: dict = Depends(require_subscription),
                         db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    session = await _get_session(db, club_id, session_id)
    if not session.get("endedAt"):
        raise HTTPException(400, "Session is not stopped")
    session["endedAt"] = None
    session["billingLock"] = False
    await db.sessions.update_one(
        {"clubId": club_id, "id": session_id},
        {"$set": {"endedAt": None, "billingLock": False}},
    )
    await add_log(db, club_id, "BILLING", f"Session resumed · {session.get('tableName')}")
    return session


@router.post("/{session_id}/confirm", status_code=201)
async def confirm_session(club_id: str, session_id: str, payload: SessionConfirmIn,
                          user: dict = Depends(require_subscription),
                          db: AsyncIOMotorDatabase = Depends(get_db)):
    club = await get_club_or_403(db, club_id, user)
    session = await _get_session(db, club_id, session_id)
    return await confirm_session_billing(db, club, session, payload)


@router.delete("/{session_id}")
async def cancel_session(club_id: str, session_id: str,
                         user: dict = Depends(require_subscription),
                         db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    session = await _get_session(db, club_id, session_id)
    await restore_items_stock(db, club_id, session.get("items"))
    stocked = len(session.get("items") or [])
    advance = money(session.get("advancePaid"))
    await db.sessions.delete_one({"clubId": club_id, "id": session_id})
    names = ", ".join(p.get("label") for p in session.get("players") or [])
    await add_log(db, club_id, "WARNING",
                  f"Session cancelled · {session.get('tableName')} · {names} · no bill created"
                  + (f" · {stocked} attached item(s) returned to stock" if stocked else "")
                  + (f" · advance {fmt_money(advance)} already received (in ledger) — refund manually if needed"
                     if advance > 0 else ""))
    return {"ok": True, "deleted": session_id}
