"""Authoritative billing engine: frame billing, settlements, winner reversal.

All monetary results are computed here on the server — clients only show
estimates. The rules implemented match the Rowdy's Den master spec:

* table amount        = max(minCharge, ceil(hourlyRate/60 * billedMinutes))
* winners never pay; wallet/premium/pass of winners never affect the bill
* paying-side monthly premium discounts table money only
* frame pass          = one full hourly table rate, capped by discounted table
                        bill, only for a loser with no pending due
* wallet of a loser is used first automatically; overflow becomes due
* external payment settles old due first, then the frame allocation
* frameAmount = max(0, table + items + winnerBonus - manualDiscount
                     - membershipDiscount - passTableCredit)
* totalAmount = frameAmount + oldDueAmount
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from .services import add_log, apply_member_balances
from .utils import (
    calc_table_amount,
    fmt_money,
    max_member_table_discount,
    money,
    now_iso,
    plan_still_valid,
    split_shares,
    uid,
)

PROJECTION = {"_id": 0}


def _bad(detail: str) -> None:
    raise HTTPException(400, detail)


# ------------------------------------------------------------------- helpers

def resolve_sides(
    players: List[Dict[str, Any]],
    match_mode: str,
    winning_team: Optional[str] = None,
    winner_player_ids: Optional[List[str]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Apply winner selection to players; return (players, winners, losers)."""
    players = [dict(p) for p in players]

    if match_mode == "2v2":
        if winning_team not in ("A", "B"):
            _bad("Select the winning team (A or B) for a 2v2 match.")
        if len(players) != 4:
            _bad("A 2v2 match requires exactly four players.")
        team_a = [p for p in players if p.get("team") == "A"]
        team_b = [p for p in players if p.get("team") == "B"]
        if len(team_a) != 2 or len(team_b) != 2:
            _bad("A 2v2 match needs two players in Team A and two in Team B.")
        for p in players:
            p["isWinner"] = p.get("team") == winning_team
    else:
        if winner_player_ids is not None:
            known = {p.get("id") for p in players}
            unknown = set(winner_player_ids) - known
            if unknown:
                _bad("Unknown player id in winner selection.")
            for p in players:
                p["isWinner"] = p.get("id") in set(winner_player_ids)

    winners = [p for p in players if p.get("isWinner")]
    losers = [p for p in players if not p.get("isWinner")]
    if not winners:
        _bad("Select at least one winner before billing.")
    if not losers:
        _bad("At least one player must be on the paying side.")

    member_ids = [p["memberId"] for p in players if p.get("memberId")]
    if len(set(member_ids)) != len(member_ids):
        _bad("The same member cannot occupy multiple player slots.")
    return players, winners, losers


async def load_members(
    db: AsyncIOMotorDatabase, club_id: str, member_ids: List[str]
) -> Dict[str, Dict[str, Any]]:
    members: Dict[str, Dict[str, Any]] = {}
    for mid in dict.fromkeys(mid for mid in member_ids if mid):
        m = await db.members.find_one({"clubId": club_id, "id": mid}, PROJECTION)
        if m:
            members[mid] = m
    return members


async def bill_items(
    db: AsyncIOMotorDatabase, club_id: str, items_payload: Any
) -> Tuple[List[Dict[str, Any]], float]:
    """Re-price line items from the menu collection (never trust client math).

    Also snapshots each item's purchase cost (for profit reporting) and
    decrements tracked stock atomically, rejecting overselling.
    """
    items: List[Dict[str, Any]] = []
    total = 0.0
    for line in items_payload or []:
        menu_item = await db.menu_items.find_one(
            {"clubId": club_id, "id": line.itemId}, PROJECTION
        )
        if not menu_item:
            _bad(f"Menu item not found: {line.itemId}")
        qty = int(line.qty)
        stock = menu_item.get("stockQty")  # None on legacy items = untracked
        if stock is not None:
            res = await db.menu_items.update_one(
                {"clubId": club_id, "id": menu_item["id"], "stockQty": {"$gte": qty}},
                {"$inc": {"stockQty": -qty}},
            )
            if res.matched_count == 0:
                _bad(
                    f"Not enough stock for {menu_item.get('name')} — only "
                    f"{int(stock)} left (restock it first)"
                )
        price = money(menu_item.get("price"))
        cost = money(menu_item.get("costPrice"))
        amount = money(qty * price)
        total = money(total + amount)
        items.append(
            {
                "itemId": menu_item["id"],
                "name": menu_item.get("name"),
                "qty": qty,
                "price": price,
                "amount": amount,
                "costPrice": cost,
                "costAmount": money(qty * cost),
            }
        )
    return items, money(total)


async def restore_items_stock(
    db: AsyncIOMotorDatabase, club_id: str, items: List[Dict[str, Any]]
) -> None:
    """Put bill line quantities back into stock (used when a bill is deleted)."""
    for line in items or []:
        item_id = line.get("itemId")
        qty = int(line.get("qty") or 0)
        if not item_id or qty <= 0:
            continue
        current = await db.menu_items.find_one(
            {"clubId": club_id, "id": item_id}, PROJECTION
        )
        if current and current.get("stockQty") is not None:
            await db.menu_items.update_one(
                {"clubId": club_id, "id": item_id}, {"$inc": {"stockQty": qty}}
            )


def compute_frame_amounts(
    *,
    table_amount: float,
    items_total: float,
    winner_bonus: float,
    discount: float,
    hourly_rate: float,
    losing_members: List[Dict[str, Any]],
    club_settings: Dict[str, Any],
) -> Dict[str, Any]:
    """Pure frame maths: premium discount + pass credit + final frame amount."""
    pct, pct_name = max_member_table_discount(losing_members, club_settings)
    membership_discount = money(table_amount * pct / 100.0) if pct > 0 else 0.0

    pass_member: Optional[Dict[str, Any]] = None
    pass_credit = 0.0
    for m in losing_members:
        if int(m.get("passFramesLeft") or 0) < 1:
            continue
        if not plan_still_valid(m.get("planExpiresAt")):
            continue
        if money(m.get("dueAmount")) > 0:  # pending due blocks pass use
            continue
        credit = money(min(float(hourly_rate), money(table_amount - membership_discount)))
        if credit > 0:
            pass_member = m
            pass_credit = credit
            break  # exactly one pass is consumed per frame
    effective_discount = min(
        money(discount), money(table_amount + items_total + winner_bonus)
    )
    frame_amount = money(
        max(
            0.0,
            money(table_amount + items_total + winner_bonus)
            - effective_discount
            - membership_discount
            - pass_credit,
        )
    )
    return {
        "membershipDiscountPercent": pct,
        "membershipMemberName": pct_name if membership_discount > 0 else None,
        "membershipDiscount": membership_discount,
        "passMemberId": pass_member.get("id") if pass_member else None,
        "passMemberName": pass_member.get("name") if pass_member else None,
        "passTableCredit": pass_credit,
        "passFramesUsed": 1 if pass_credit > 0 else 0,
        "discount": effective_discount,
        "frameAmount": frame_amount,
    }


def compute_settlements(
    *,
    losers: List[Dict[str, Any]],
    member_map: Dict[str, Dict[str, Any]],
    frame_amount: float,
    old_dues: Dict[str, float],
    cash_pool: float,
    wallet_first: bool,
) -> Dict[str, Any]:
    """Split the frame amount over losing seats and settle.

    Order: (1) external cash clears old dues, (2) losing member wallet covers
    their frame share automatically (unless wallet_first=False, i.e. Add-to-Due),
    (3) remaining external cash, (4) whatever is left becomes due.
    Guest shares have no member — unpaid guest cash stays on the frame as due.
    """
    shares = split_shares(frame_amount, len(losers))
    settlements: List[Dict[str, Any]] = []
    ops: Dict[str, Dict[str, float]] = {}
    old_due_paid: Dict[str, float] = {}
    guest_unpaid = 0.0
    pool = money(cash_pool)
    starting_pool = pool

    # 1. old dues first
    if pool > 0:
        for seat in losers:
            mid = seat.get("memberId")
            if not mid:
                continue
            od = money(old_dues.get(mid, 0))
            if od <= 0:
                continue
            pay = money(min(pool, od))
            old_due_paid[mid] = money(old_due_paid.get(mid, 0) + pay)
            pool = money(pool - pay)

    # 2-4. frame shares
    for seat, share in zip(losers, shares):
        share = money(share)
        mid = seat.get("memberId")
        member = member_map.get(mid) if mid else None
        if member:
            wallet_part = 0.0
            if wallet_first:
                wallet_part = money(min(money(member.get("walletBalance")), share))
            rest = money(share - wallet_part)
            cash_part_frame = money(min(pool, rest))
            pool = money(pool - cash_part_frame)
            due_part = money(rest - cash_part_frame)
            cash_total = money(cash_part_frame + old_due_paid.get(mid, 0.0))
            settlements.append(
                {
                    "memberId": mid,
                    "memberName": member.get("name"),
                    "amount": share,
                    "kind": "wallet" if wallet_part > 0 else "due",
                    "walletPart": wallet_part,
                    "duePart": due_part,
                    "cashPart": cash_total,
                }
            )
            op = ops.setdefault(mid, {"wallet": 0.0, "due": 0.0, "cash": 0.0})
            op["wallet"] = money(op["wallet"] - wallet_part)
            op["due"] = money(op["due"] + due_part - old_due_paid.get(mid, 0.0))
            op["cash"] = money(op["cash"] + cash_total)
        else:
            pay = money(min(pool, share))
            pool = money(pool - pay)
            guest_unpaid = money(guest_unpaid + money(share - pay))

    return {
        "settlements": settlements,
        "ops": ops,
        "oldDuePaid": old_due_paid,
        "guestUnpaid": guest_unpaid,
        "cashUsed": money(starting_pool - pool),
    }


def _charged_label(s: Dict[str, Any]) -> str:
    bits: List[str] = []
    if money(s.get("walletPart")) > 0:
        bits.append(f"wallet -{fmt_money(s['walletPart'])}")
    if money(s.get("cashPart")) > 0:
        bits.append(f"cash {fmt_money(s['cashPart'])}")
    if money(s.get("duePart")) > 0:
        bits.append(f"due +{fmt_money(s['duePart'])}")
    return f"{s.get('memberName')} ({' + '.join(bits) if bits else 'no charge'})"


def _effective_mode(
    requested: str, settlements: List[Dict[str, Any]], cash_used: float, due_amount: float
) -> str:
    sources = set()
    if any(money(s.get("walletPart")) > 0 for s in settlements):
        sources.add("wallet")
    if cash_used > 0:
        sources.add(requested if requested in ("cash", "upi", "card") else "cash")
    if due_amount > 0:
        sources.add("due")
    if not sources:
        return requested
    if len(sources) == 1:
        return next(iter(sources))
    return "mixed"


def _frame_message(
    *,
    table_name: str,
    minutes: int,
    players: List[Dict[str, Any]],
    winners: List[Dict[str, Any]],
    losers: List[Dict[str, Any]],
    match_mode: str,
    winning_team: Optional[str],
    table_amount: float,
    items: List[Dict[str, Any]],
    items_total: float,
    winner_bonus: float,
    gloves_missing: List[Dict[str, Any]],
    glove_charges: float,
    amt: Dict[str, Any],
    old_due_amount: float,
    total_amount: float,
    paid_total: float,
    due_total: float,
    cash_used: float,
    mode: str,
    guest_unpaid: float,
    settlements: List[Dict[str, Any]],
) -> str:
    def names(pl: List[Dict[str, Any]]) -> str:
        return ", ".join(p.get("label") or "?" for p in pl)

    parts = [f"Frame · {table_name} · {minutes}m", f"Players: {names(players)}"]
    if match_mode == "2v2":
        parts.append(f"Winner: Team {winning_team} ({names(winners)})")
        parts.append(f"Pays: Team {'B' if winning_team == 'A' else 'A'} ({names(losers)})")
    else:
        parts.append(f"Winner: {names(winners)}")
        parts.append(f"Loser: {names(losers)}")
    parts.append(f"Table {fmt_money(table_amount)}")
    if items_total > 0:
        parts.append(f"Items {fmt_money(items_total)} ({len(items)})")
    if winner_bonus > 0:
        parts.append(f"Bonus +{fmt_money(winner_bonus)}")
    if glove_charges > 0:
        gnames = ", ".join(g.get("label") or "?" for g in gloves_missing)
        parts.append(f"Gloves not returned +{fmt_money(glove_charges)} ({gnames})")
    if amt["membershipDiscount"] > 0:
        parts.append(
            f"Premium -{fmt_money(amt['membershipDiscount'])}"
            f" ({amt.get('membershipMemberName') or 'member'} {amt['membershipDiscountPercent']:g}%)"
        )
    if amt["passTableCredit"] > 0:
        parts.append(
            f"Pass -{fmt_money(amt['passTableCredit'])}"
            f" ({amt.get('passMemberName')} · -1 frame)"
        )
    if amt["discount"] > 0:
        parts.append(f"Discount -{fmt_money(amt['discount'])}")
    if old_due_amount > 0:
        parts.append(f"Old due {fmt_money(old_due_amount)}")
    parts.append(f"Total {fmt_money(total_amount)}")
    parts.append(f"Paid {fmt_money(paid_total)} ({mode})")
    if due_total > 0:
        parts.append(f"Due left {fmt_money(due_total)}")
    for s in settlements:
        parts.append(f"Charged: {_charged_label(s)}")
    if guest_unpaid > 0:
        parts.append(f"Guest share unpaid {fmt_money(guest_unpaid)}")
    _ = cash_used
    return " · ".join(parts)


# -------------------------------------------------------------- frame billing

async def confirm_session_billing(
    db: AsyncIOMotorDatabase,
    club: Dict[str, Any],
    session: Dict[str, Any],
    payload: Any,
) -> Dict[str, Any]:
    """Atomically bill a stopped session into a FrameRecord."""
    club_id = club["id"]

    if not session.get("endedAt"):
        _bad("Stop the session before confirming the bill.")

    # Pure validations FIRST — a 400 here must never brick the session.
    match_mode = session.get("matchMode", "solo")
    players, winners, losers = resolve_sides(
        session.get("players") or [], match_mode, payload.winningTeam, payload.winnerPlayerIds
    )
    members = await load_members(
        db, club_id, [p.get("memberId") for p in players if p.get("memberId")]
    )
    for p in players:
        if p.get("type") == "member" and p.get("memberId") and p["memberId"] not in members:
            _bad(f"Player member not found: {p.get('label')}")

    # Atomic billing lock — a second concurrent confirm gets no document and
    # fails. Everything after this point uses the doc frozen at lock time.
    locked = await db.sessions.find_one_and_update(
        {"clubId": club_id, "id": session["id"], "billingLock": {"$ne": True}},
        {"$set": {"billingLock": True}},
    )
    if not locked:
        _bad("This session was already billed or no longer exists.")
    if not locked.get("endedAt"):  # it was resumed between the read and the lock
        await db.sessions.update_one(
            {"clubId": club_id, "id": session["id"]}, {"$set": {"billingLock": False}}
        )
        _bad("Session was resumed — stop it again before billing.")
    session = locked

    ad_hoc_items, ad_hoc_total = await bill_items(db, club_id, payload.items)
    attached = session.get("items") or []  # priced & stock-decremented when attached
    items = attached + ad_hoc_items
    items_total = money(
        sum(money(l.get("amount")) for l in attached) + ad_hoc_total
    )
    table_amount, minutes = calc_table_amount(
        session["startedAt"],
        session["endedAt"],
        session["hourlyRate"],
        session.get("minCharge") or 0,
    )
    settings = club.get("settings") or {}
    winner_bonus = money(settings.get("winnerBonus"))
    losing_members = [
        members[p["memberId"]] for p in losers if p.get("memberId") in members
    ]

    amt = compute_frame_amounts(
        table_amount=table_amount,
        items_total=items_total,
        winner_bonus=winner_bonus,
        discount=payload.discount,
        hourly_rate=session["hourlyRate"],
        losing_members=losing_members,
        club_settings=settings,
    )

    # Gloves issued at start: only UNreturned gloves roll into the frame money
    # (added AFTER discounts — a glove charge is never discountable).
    gloves = list(session.get("gloves") or [])
    gloves_missing = [g for g in gloves if not g.get("returned")]
    glove_charges = money(sum(money(g.get("price")) for g in gloves_missing))
    if glove_charges > 0:
        amt["frameAmount"] = money(amt["frameAmount"] + glove_charges)

    old_dues = {
        m["id"]: money(m.get("dueAmount")) for m in losing_members if money(m.get("dueAmount")) > 0
    }
    old_due_amount = money(sum(old_dues.values()))
    total_amount = money(amt["frameAmount"] + old_due_amount)

    # Advance already collected mid-session counts toward this bill. Its own
    # PAYMENT ledger row was written when the money arrived; here it joins the
    # cash pool so member-level dues/ledger stay consistent.
    advance = money(session.get("advancePaid"))
    mode = payload.paymentMode
    if mode == "due":
        paid_in = 0.0
    elif payload.paidAmount is None:
        # assume the remaining balance (after the advance) is fully paid now
        paid_in = 0.0 if mode == "wallet" else max(0.0, money(total_amount - advance))
    else:
        paid_in = money(payload.paidAmount)

    st = compute_settlements(
        losers=losers,
        member_map=members,
        frame_amount=amt["frameAmount"],
        old_dues=old_dues,
        cash_pool=money(paid_in + advance),
        wallet_first=(mode != "due"),
    )

    pass_member_id = amt["passMemberId"]
    for mid, op in st["ops"].items():
        await apply_member_balances(
            db,
            club_id,
            mid,
            wallet_delta=op["wallet"],
            due_delta=op["due"],
            pass_delta=-1 if pass_member_id == mid and amt["passFramesUsed"] else 0,
        )

    settlements = st["settlements"]
    wallet_paid = money(sum(money(s.get("walletPart")) for s in settlements))
    # cashUsed spans money already banked (advance) + money collected now —
    # split them so the ledger never double-counts the advance.
    advance_used = min(advance, st["cashUsed"])
    cash_now = money(max(0.0, money(st["cashUsed"] - advance_used)))
    paid_total = money(wallet_paid + st["cashUsed"])
    due_total = money(max(0.0, total_amount - paid_total))
    status = "paid" if due_total <= 0 else ("unpaid" if paid_total <= 0 else "partial")
    eff_mode = _effective_mode(mode, settlements, st["cashUsed"], due_total)

    frame_doc: Dict[str, Any] = {
        "id": uid(),
        "clubId": club_id,
        "tableId": session.get("tableId"),
        "tableName": session.get("tableName"),
        "sessionId": session["id"],
        "startedAt": session.get("startedAt"),
        "endedAt": session.get("endedAt"),
        "durationMinutes": minutes,
        "players": players,
        "winners": [p.get("label") for p in winners],
        "winnerPlayerIds": [p.get("id") for p in winners],
        "losers": [p.get("label") for p in losers],
        "loserPlayerIds": [p.get("id") for p in losers],
        "tableAmount": money(table_amount),
        "itemsAmount": items_total,
        "items": items,
        "hourlyRate": money(session.get("hourlyRate")),
        "minCharge": money(session.get("minCharge")),
        "winnerBonus": winner_bonus,
        "discount": amt["discount"],
        "membershipDiscount": amt["membershipDiscount"],
        "membershipDiscountPercent": amt["membershipDiscountPercent"],
        "membershipMemberName": amt["membershipMemberName"],
        "passTableCredit": amt["passTableCredit"],
        "passFramesUsed": amt["passFramesUsed"],
        "passMemberId": amt["passMemberId"],
        "passMemberName": amt["passMemberName"],
        "oldDueAmount": old_due_amount,
        "oldDueBefore": old_dues,
        "oldDuePaid": st["oldDuePaid"],
        "frameAmount": amt["frameAmount"],
        "gloves": [
            {"playerId": g.get("playerId"), "label": g.get("label"),
             "memberId": g.get("memberId"), "price": money(g.get("price")),
             "returned": bool(g.get("returned"))}
            for g in gloves
        ],
        "gloveCharges": glove_charges,
        "totalAmount": total_amount,
        "advancePaid": advance_used if advance_used > 0 else (advance if advance > 0 else 0.0),
        "paidRequested": money(payload.paidAmount) if payload.paidAmount is not None else None,
        "paidAmount": paid_total,
        "dueAmount": due_total,
        "paymentMode": eff_mode,
        "requestedPaymentMode": mode,
        "status": status,
        "matchMode": match_mode,
        "winningTeam": payload.winningTeam if match_mode == "2v2" else None,
        "settlements": settlements,
        "notes": payload.notes or session.get("notes"),
        "createdAt": now_iso(),
    }
    await db.frames.insert_one(dict(frame_doc))
    await db.sessions.delete_one({"clubId": club_id, "id": session["id"]})

    message = _frame_message(
        table_name=session.get("tableName") or "Table",
        minutes=minutes,
        players=players,
        winners=winners,
        losers=losers,
        match_mode=match_mode,
        winning_team=frame_doc["winningTeam"],
        table_amount=table_amount,
        items=items,
        items_total=items_total,
        winner_bonus=winner_bonus,
        gloves_missing=gloves_missing,
        glove_charges=glove_charges,
        amt=amt,
        old_due_amount=old_due_amount,
        total_amount=total_amount,
        paid_total=paid_total,
        due_total=due_total,
        cash_used=st["cashUsed"],
        mode=mode.upper(),
        guest_unpaid=st["guestUnpaid"],
        settlements=settlements,
    )
    if advance_used > 0:
        message += (
            f" · mid-session advance {fmt_money(advance_used)} applied"
            + (f" (extra {fmt_money(money(advance - advance_used))} held — refund manually)"
               if money(advance - advance_used) > 0 else "")
        )
    primary_member = settlements[0] if settlements else {}
    await add_log(
        db,
        club_id,
        "BILLING",
        message,
        member_id=primary_member.get("memberId"),
        member_name=primary_member.get("memberName"),
        amount=total_amount,
        mode=eff_mode,
        ref_type="frame",
        ref_id=frame_doc["id"],
    )
    if cash_now > 0:
        pay_mode = mode if mode in ("cash", "upi", "card") else "cash"
        await add_log(
            db,
            club_id,
            "PAYMENT",
            f"Payment received · {fmt_money(cash_now)} via {pay_mode.upper()} · "
            f"Frame · {session.get('tableName')}",
            member_id=primary_member.get("memberId"),
            member_name=primary_member.get("memberName"),
            type="payment",
            amount=cash_now,
            mode=pay_mode,
            ref_type="frame",
            ref_id=frame_doc["id"],
        )
    return frame_doc


# --------------------------------------------------------- winner correction

async def change_frame_winners(
    db: AsyncIOMotorDatabase,
    club: Dict[str, Any],
    frame: Dict[str, Any],
    payload: Any,
) -> Dict[str, Any]:
    """Reverse the old settlement and re-bill the frame to the new paying side.

    Reversal: wallet parts are refunded, newly-added due parts are removed
    (never below zero), and consumed pass frames are restored. External cash
    already collected is not refunded — it is re-applied to the new bill.
    Old-due settlement from the original bill is preserved.
    """
    club_id = club["id"]
    match_mode = frame.get("matchMode", "solo")
    if match_mode == "2v2":
        players, winners, losers = resolve_sides(
            frame.get("players") or [], "2v2", payload.winningTeam, None
        )
    else:
        if not payload.winnerPlayerIds:
            _bad("Select the new winner(s) before saving.")
        players, winners, losers = resolve_sides(
            frame.get("players") or [], "solo", None, payload.winnerPlayerIds
        )

    member_ids = {p.get("memberId") for p in players if p.get("memberId")}
    member_ids |= {s.get("memberId") for s in frame.get("settlements") or []}
    if frame.get("passMemberId"):
        member_ids.add(frame["passMemberId"])
    member_ids.discard(None)
    members = await load_members(db, club_id, list(member_ids))

    # ---- 1. reverse old settlement ----
    refund_wallet = 0.0
    reversed_due = 0.0
    old_wallet_parts = 0.0
    for s in frame.get("settlements") or []:
        mid = s.get("memberId")
        if not mid or mid not in members:
            continue
        refund_wallet += money(s.get("walletPart"))
        reversed_due += money(s.get("duePart"))
        old_wallet_parts += money(s.get("walletPart"))
        members[mid] = await apply_member_balances(
            db,
            club_id,
            mid,
            wallet_delta=money(s.get("walletPart")),
            due_delta=-money(s.get("duePart")),
        )
    restored_frames = 0
    if frame.get("passMemberId") and int(frame.get("passFramesUsed") or 0) > 0:
        pmid = frame["passMemberId"]
        if pmid in members:
            restored_frames = int(frame["passFramesUsed"])
            members[pmid] = await apply_member_balances(
                db, club_id, pmid, pass_delta=restored_frames
            )

    # ---- 2. recompute for the new paying side ----
    settings = club.get("settings") or {}
    losing_members = [
        members[p["memberId"]] for p in losers if p.get("memberId") in members
    ]
    amt = compute_frame_amounts(
        table_amount=frame["tableAmount"],
        items_total=frame["itemsAmount"],
        winner_bonus=frame["winnerBonus"],
        discount=frame["discount"],
        hourly_rate=frame["hourlyRate"],
        losing_members=losing_members,
        club_settings=settings,
    )
    # Keep the original bill's glove charge alive across the winner correction
    # (old frames without gloves simply add nothing).
    glove_charges = money(sum(money(g.get("price")) for g in (frame.get("gloves") or []) if not g.get("returned")))
    if glove_charges > 0:
        amt["frameAmount"] = money(amt["frameAmount"] + glove_charges)

    external_cash = money(money(frame.get("paidAmount")) - old_wallet_parts)
    old_due_paid_total = money(
        sum(money(v) for v in (frame.get("oldDuePaid") or {}).values())
    )
    cash_pool = money(max(0.0, external_cash - old_due_paid_total))

    st = compute_settlements(
        losers=losers,
        member_map=members,
        frame_amount=amt["frameAmount"],
        old_dues={},  # old due settlement from the original bill is preserved
        cash_pool=cash_pool,
        wallet_first=True,
    )
    new_pass_member = amt["passMemberId"]
    for mid, op in st["ops"].items():
        await apply_member_balances(
            db,
            club_id,
            mid,
            wallet_delta=op["wallet"],
            due_delta=op["due"],
            pass_delta=-1 if new_pass_member == mid and amt["passFramesUsed"] else 0,
        )

    settlements = st["settlements"]
    old_due_amount = money(frame.get("oldDueAmount"))
    total_amount = money(amt["frameAmount"] + old_due_amount)
    new_wallet_paid = money(sum(money(s.get("walletPart")) for s in settlements))
    paid_total = money(old_due_paid_total + st["cashUsed"] + new_wallet_paid)
    due_total = money(max(0.0, total_amount - paid_total))
    status = "paid" if due_total <= 0 else ("unpaid" if paid_total <= 0 else "partial")
    eff_mode = _effective_mode(
        frame.get("requestedPaymentMode") or "cash", settlements, st["cashUsed"], due_total
    )

    updates = {
        "players": players,
        "winners": [p.get("label") for p in winners],
        "winnerPlayerIds": [p.get("id") for p in winners],
        "losers": [p.get("label") for p in losers],
        "loserPlayerIds": [p.get("id") for p in losers],
        "winningTeam": payload.winningTeam if match_mode == "2v2" else None,
        "settlements": settlements,
        "membershipDiscount": amt["membershipDiscount"],
        "membershipDiscountPercent": amt["membershipDiscountPercent"],
        "membershipMemberName": amt["membershipMemberName"],
        "passTableCredit": amt["passTableCredit"],
        "passFramesUsed": amt["passFramesUsed"],
        "passMemberId": amt["passMemberId"],
        "passMemberName": amt["passMemberName"],
        "frameAmount": amt["frameAmount"],
        "totalAmount": total_amount,
        "paidAmount": paid_total,
        "dueAmount": due_total,
        "status": status,
        "paymentMode": eff_mode,
        "updatedAt": now_iso(),
    }
    await db.frames.update_one({"clubId": club_id, "id": frame["id"]}, {"$set": updates})
    frame.update(updates)

    old_winners = ", ".join(frame.get("winners") or [])
    charged = "; ".join(_charged_label(s) for s in settlements) or "no member charge"
    await add_log(
        db,
        club_id,
        "ADMIN",
        f"Winner correction · {frame.get('tableName')} · {old_winners or '—'} → "
        f"{', '.join(frame.get('winners') or [])} · refunded wallet {fmt_money(refund_wallet)} · "
        f"reversed due {fmt_money(reversed_due)} · pass restored +{restored_frames} · "
        f"recharged: {charged} · new total {fmt_money(total_amount)}",
        type="adjustment",
        amount=total_amount,
        ref_type="frame",
        ref_id=frame["id"],
        note="Winner change reversed the old settlement and re-billed the new paying side.",
    )
    return frame
