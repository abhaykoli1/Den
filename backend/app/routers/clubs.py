"""Club CRUD, settings, consolidated data, stats and monthly revenue report."""
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import (
    deny_staff_admin,
    get_club_or_403,
    get_current_user,
    require_subscription,
)
from ..config import get_settings
from ..database import get_db
from ..models import ClubCreateIn, ClubSettingsIn, ClubUpdateIn
from ..services import PROJECTION, add_log, compute_stats, sweep_expired_memberships
from ..utils import money, month_bounds, now_iso, today_key, uid, valid_date_key
from datetime import datetime as _dt, timedelta as _td

router = APIRouter(prefix="/clubs", tags=["clubs"])

DEFAULT_SETTINGS = {
    "winnerBonus": 0,
    "dueLimit": 500,
    "defaultAdvance": 0,
    "currency": "INR",
    "currencySymbol": "₹",
    "monthlyTableDiscount": 0,
}

DEFAULT_TABLES = [
    {"name": "Snooker", "hourlyRate": 240, "minCharge": 20, "sortOrder": 1},
    {"name": "Pool", "hourlyRate": 180, "minCharge": 20, "sortOrder": 2},
]



@router.get("")
async def list_clubs(user: dict = Depends(get_current_user),
                     db: AsyncIOMotorDatabase = Depends(get_db)):
    if user.get("role") == "master":
        cursor = db.clubs.find({}, PROJECTION)
    else:
        cursor = db.clubs.find({"id": {"$in": user.get("clubIds") or []}}, PROJECTION)
    return [c async for c in cursor.sort("createdAt", 1)]


@router.post("", status_code=201)
async def create_club(payload: ClubCreateIn,
                      user: dict = Depends(require_subscription),
                      db: AsyncIOMotorDatabase = Depends(get_db)):
    # Enforce the account subscription maxClubs limit server-side.
    if user.get("role") != "master" and not user.get("authDisabled"):
        sub = user.get("subscription") or {}
        max_clubs = int(sub.get("maxClubs") or 1)
        current = len(user.get("clubIds") or [])
        if current >= max_clubs:
            raise HTTPException(
                400,
                f"Your plan allows up to {max_clubs} club(s) and you already have {current}.",
            )
    if user.get("role") == "staff":
        raise HTTPException(403, "Only owners can create clubs")

    now = now_iso()
    club = {
        "id": uid(),
        "name": payload.name.strip(),
        "logo": None,
        "ownerUserId": user.get("id"),
        "settings": dict(DEFAULT_SETTINGS),
        "createdAt": now,
    }
    await db.clubs.insert_one(dict(club))

    # Optional starter tables so a new club is usable immediately.
    for t in DEFAULT_TABLES:
        await db.tables.insert_one({
            "id": uid(),
            "clubId": club["id"],
            "name": t["name"],
            "active": True,
            "rate": {"hourlyRate": t["hourlyRate"], "ratesByPlayers": {}, "minCharge": t["minCharge"]},
            "sortOrder": t["sortOrder"],
        })

    if not user.get("authDisabled"):
        await db.users.update_one(
            {"id": user["id"]}, {"$addToSet": {"clubIds": club["id"]}}
        )
    await add_log(db, club["id"], "ADMIN",
                  f"Club created · {club['name']} · owner {user.get('email')}")
    return club


@router.get("/{club_id}")
async def get_club(club_id: str,
                   user: dict = Depends(get_current_user),
                   db: AsyncIOMotorDatabase = Depends(get_db)):
    return await get_club_or_403(db, club_id, user)


@router.patch("/{club_id}")
async def update_club(club_id: str, payload: ClubUpdateIn,
                      user: dict = Depends(require_subscription),
                      db: AsyncIOMotorDatabase = Depends(get_db)):
    club = await get_club_or_403(db, club_id, user)
    updates: Dict[str, Any] = {}
    if payload.name is not None:
        updates["name"] = payload.name.strip()
    if payload.logo is not None:
        if payload.logo == "":
            updates["logo"] = None
        else:
            settings = get_settings()
            if not payload.logo.startswith("data:image/"):
                raise HTTPException(400, "Logo must be an image (png, jpg, webp, gif)")
            if len(payload.logo) > settings.max_logo_bytes:
                raise HTTPException(400, "Logo is too large (max ~1 MB)")
            updates["logo"] = payload.logo
    if not updates:
        return club
    await db.clubs.update_one({"id": club_id}, {"$set": updates})
    club.update(updates)
    if "logo" in updates or "name" in updates:
        await add_log(db, club_id, "ADMIN",
                      f"Club profile updated · {club.get('name')}"
                      + (" · logo removed" if updates.get("logo") is None and "logo" in updates
                         else " · logo updated" if "logo" in updates else ""))
    return club


@router.delete("/{club_id}")
async def delete_club(club_id: str,
                      user: dict = Depends(require_subscription),
                      db: AsyncIOMotorDatabase = Depends(get_db)):
    club = await get_club_or_403(db, club_id, user)
    if user.get("role") not in ("master",) and club.get("ownerUserId") not in (
        None, user.get("id")
    ):
        raise HTTPException(403, "Only the club owner or Master Admin can delete a club")
    for name in ("tables", "members", "plans", "sessions", "frames",
                 "menu_items", "item_bills", "membership_sales", "logs"):
        await db[name].delete_many({"clubId": club_id})
    await db.clubs.delete_one({"id": club_id})
    await db.users.update_many({}, {"$pull": {"clubIds": club_id}})
    return {"ok": True, "deleted": club_id}


@router.patch("/{club_id}/settings")
async def update_settings(club_id: str, payload: ClubSettingsIn,
                          user: dict = Depends(require_subscription),
                          db: AsyncIOMotorDatabase = Depends(get_db)):
    club = await get_club_or_403(db, club_id, user)
    updates = {f"settings.{k}": v for k, v in payload.model_dump(exclude_none=True).items()}
    if updates:
        await db.clubs.update_one({"id": club_id}, {"$set": updates})
        for k, v in payload.model_dump(exclude_none=True).items():
            club.setdefault("settings", {})[k] = v
        await add_log(db, club_id, "ADMIN", "Club billing settings saved")
    return club


async def _collect(db: AsyncIOMotorDatabase, name: str, club_id: str, sort, limit: int = 1000):
    cursor = db[name].find({"clubId": club_id}, PROJECTION)
    if sort:
        cursor = cursor.sort(sort)
    return [doc async for doc in cursor.limit(limit)]


@router.get("/{club_id}/data")
async def club_data(club_id: str,
                    user: dict = Depends(get_current_user),
                    db: AsyncIOMotorDatabase = Depends(get_db)):
    club = await get_club_or_403(db, club_id, user)
    # Expired memberships mail themselves home on every data load (idempotent).
    try:
        await sweep_expired_memberships(db, club)
    except Exception:
        pass
    tables = await _collect(db, "tables", club_id, [("sortOrder", 1), ("name", 1)])
    members = await _collect(db, "members", club_id, [("name", 1)])
    plans = await _collect(db, "plans", club_id, [("createdAt", 1)])
    sessions = await _collect(db, "sessions", club_id, [("startedAt", -1)])
    frames = await _collect(db, "frames", club_id, [("createdAt", -1)], 300)
    menu_items = await _collect(db, "menu_items", club_id, [("category", 1), ("name", 1)])
    item_bills = await _collect(db, "item_bills", club_id, [("createdAt", -1)], 300)
    expenses = await _collect(db, "expenses", club_id, [("date", -1), ("createdAt", -1)], 500)
    membership_sales = await _collect(db, "membership_sales", club_id, [("createdAt", -1)], 300)
    logs = await _collect(db, "logs", club_id, [("createdAt", -1)], 200)
    stats = await compute_stats(db, club)
    return {
        "club": club,
        "tables": tables,
        "members": members,
        "plans": plans,
        "sessions": sessions,
        "frames": frames,
        "menuItems": menu_items,
        "itemBills": item_bills,
        "expenses": expenses,
        "membershipSales": membership_sales,
        "logs": logs,
        "stats": stats,
    }


@router.get("/{club_id}/stats")
async def club_stats(club_id: str,
                     user: dict = Depends(get_current_user),
                     db: AsyncIOMotorDatabase = Depends(get_db)):
    club = await get_club_or_403(db, club_id, user)
    return await compute_stats(db, club)


_SOURCE_KEYS = {
    "frame": ("frames", "Frame"),
    "item_bill": ("items", "Item Bill"),
    "membership": ("memberships", "Membership"),
    "manual": ("dueCollections", "Due Payment"),
    "tournament": ("tournaments", "Tournament"),
}


@router.get("/{club_id}/reports/monthly")
async def monthly_report(club_id: str,
                         month: str = Query(..., description="YYYY-MM"),
                         user: dict = Depends(get_current_user),
                         db: AsyncIOMotorDatabase = Depends(get_db)):
    """Monthly revenue sheet built from the PAYMENT ledger.

    Money belongs to the month it was *received*: late item-bill payments and
    manual due collections appear in the payment month; membership sales in
    the sale month.
    """
    club = await get_club_or_403(db, club_id, user)
    deny_staff_admin(user)  # staff never reads the revenue sheet
    try:
        start, end = month_bounds(month)
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    source_totals = {"frames": 0.0, "items": 0.0, "memberships": 0.0, "dueCollections": 0.0, "tournaments": 0.0}
    counts = {"frames": 0, "itemBills": 0, "memberships": 0, "duePayments": 0, "tournaments": 0}
    count_keys = {"frame": "frames", "item_bill": "itemBills",
                  "membership": "memberships", "manual": "duePayments",
                  "tournament": "tournaments"}
    daily: Dict[str, Dict[str, float]] = {}
    rows = []

    cursor = db.logs.find(
        {"clubId": club_id, "tag": "PAYMENT",
         "createdAt": {"$gte": start, "$lt": end}},
        PROJECTION,
    ).sort("createdAt", 1)
    async for log in cursor:
        ref = log.get("refType") if log.get("refType") in _SOURCE_KEYS else "frame"
        key, label = _SOURCE_KEYS[ref]
        amount = money(log.get("amount"))
        source_totals[key] = money(source_totals[key] + amount)
        counts[count_keys[ref]] += 1
        day = str(log.get("createdAt", ""))[:10]
        d = daily.setdefault(day, {"date": day, "frames": 0.0, "items": 0.0,
                                   "memberships": 0.0, "dueCollections": 0.0, "tournaments": 0.0, "total": 0.0})
        d[key] = money(d[key] + amount)
        d["total"] = money(d["total"] + amount)
        rows.append({
            "createdAt": log.get("createdAt"),
            "source": label,
            "label": log.get("message"),
            "amount": amount,
            "mode": log.get("mode") or "-",
        })

    total_earnings = money(sum(source_totals.values()))
    return {
        "month": month,
        "sourceTotals": source_totals,
        "totalEarnings": total_earnings,
        "counts": counts,
        "daily": [daily[k] for k in sorted(daily)],
        "rows": rows,
    }


# ---------------------------------------------------------- day-close report


_MODES = ("cash", "upi", "card", "wallet", "mixed", "due")


@router.get("/{club_id}/reports/day-close")
async def day_close_report(club_id: str,
                           date: str = Query(default=None, description="YYYY-MM-DD"),
                           user: dict = Depends(get_current_user),
                           db: AsyncIOMotorDatabase = Depends(get_db)):
    """One-click counter closing for a single day (drawer match).

    All money collected that day split by payment mode + source, expenses
    booked on that date, net in-hand, and the top-selling counter items.
    """
    club = await get_club_or_403(db, club_id, user)
    deny_staff_admin(user)
    day = (date or today_key()).strip()[:10]
    if not valid_date_key(day):
        raise HTTPException(400, "date must be a valid YYYY-MM-DD date")
    nxt = (_dt.strptime(day, "%Y-%m-%d") + _td(days=1)).strftime("%Y-%m-%d")
    lo, hi = f"{day}T", f"{nxt}T"

    by_mode = {m: 0.0 for m in _MODES}
    by_source = {"frames": 0.0, "items": 0.0, "memberships": 0.0,
                 "dueCollections": 0.0, "tournaments": 0.0}
    counts = {"payments": 0, "frames": 0, "itemBills": 0, "memberships": 0,
              "duePayments": 0, "tournaments": 0}
    count_keys = {"frame": "frames", "item_bill": "itemBills", "membership": "memberships",
                  "manual": "duePayments", "tournament": "tournaments"}
    cursor = db.logs.find(
        {"clubId": club_id, "tag": "PAYMENT", "createdAt": {"$gte": lo, "$lt": hi}},
        PROJECTION,
    )
    async for log in cursor:
        amount = money(log.get("amount"))
        mode = str(log.get("mode") or "cash").lower()
        if mode not in by_mode:
            mode = "cash"
        ref = log.get("refType") if log.get("refType") in _SOURCE_KEYS else "frame"
        key, _label = _SOURCE_KEYS[ref]
        by_mode[mode] = money(by_mode[mode] + amount)
        by_source[key] = money(by_source[key] + amount)
        counts["payments"] += 1
        counts[count_keys[ref]] += 1

    exp_rows = [e async for e in db.expenses.find(
        {"clubId": club_id, "date": day}, PROJECTION)]
    exp_total = money(sum(money(e.get("amount")) for e in exp_rows))
    exp_by_cat: Dict[str, float] = {}
    for e in exp_rows:
        cat = e.get("category") or "misc"
        exp_by_cat[cat] = money(exp_by_cat.get(cat, 0.0) + money(e.get("amount")))

    # top counter items sold that day (accrual from item bills created)
    sold: Dict[str, Dict[str, float]] = {}
    async for bill in db.item_bills.find(
        {"clubId": club_id, "createdAt": {"$gte": lo, "$lt": hi}}, PROJECTION
    ):
        for line in bill.get("items") or []:
            row = sold.setdefault(line.get("name") or "Item",
                                  {"name": line.get("name") or "Item", "qty": 0,
                                   "revenue": 0.0, "profit": 0.0})
            row["qty"] += int(line.get("qty") or 0)
            row["revenue"] = money(row["revenue"] + money(line.get("amount")))
            row["profit"] = money(row["profit"]
                                  + money(line.get("amount")) - money(line.get("costAmount")))
    top_items = sorted(sold.values(), key=lambda r: -r["revenue"])[:5]

    # frames finished that day
    frame_stats = {"count": 0, "tableAmount": 0.0, "itemsAmount": 0.0}
    async for fr in db.frames.find(
        {"clubId": club_id, "createdAt": {"$gte": lo, "$lt": hi}}, PROJECTION
    ):
        frame_stats["count"] += 1
        frame_stats["tableAmount"] = money(frame_stats["tableAmount"] + money(fr.get("tableAmount")))
        frame_stats["itemsAmount"] = money(frame_stats["itemsAmount"] + money(fr.get("itemsAmount")))

    live_sessions = await db.sessions.count_documents(
        {"clubId": club_id, "endedAt": None})
    due_now = 0.0
    async for m in db.members.find({"clubId": club_id, "active": True}, PROJECTION):
        due_now = money(due_now + money(m.get("dueAmount")))

    collected = money(sum(by_mode.values()))
    return {
        "date": day,
        "clubName": club.get("name"),
        "byMode": by_mode,
        "bySource": by_source,
        "collected": collected,
        "counts": counts,
        "expenses": {
            "total": exp_total,
            "count": len(exp_rows),
            "byCategory": [
                {"category": c, "amount": a} for c, a in
                sorted(exp_by_cat.items(), key=lambda kv: -kv[1])
            ],
        },
        "net": money(collected - exp_total),
        "frames": frame_stats,
        "topItems": top_items,
        "liveSessions": live_sessions,
        "totalDueNow": due_now,
    }


# ------------------------------------------------------ table utilisation


@router.get("/{club_id}/reports/utilisation")
async def table_utilisation(club_id: str,
                            month: str = Query(..., description="YYYY-MM"),
                            user: dict = Depends(get_current_user),
                            db: AsyncIOMotorDatabase = Depends(get_db)):
    """Per-table hours/revenue for the month + hour-of-day peak analysis."""
    club = await get_club_or_403(db, club_id, user)
    deny_staff_admin(user)
    try:
        start, end = month_bounds(month)
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    per_table: Dict[str, Dict[str, Any]] = {}
    hours = [{"hour": h, "frames": 0, "minutes": 0} for h in range(24)]
    async for fr in db.frames.find(
        {"clubId": club_id, "createdAt": {"$gte": start, "$lt": end}}, PROJECTION
    ):
        key = str(fr.get("tableId"))
        row = per_table.setdefault(key, {
            "tableId": key, "tableName": fr.get("tableName") or "Table",
            "frames": 0, "minutes": 0, "revenue": 0.0,
        })
        mins = int(fr.get("durationMinutes") or 0)
        row["frames"] += 1
        row["minutes"] += mins
        row["revenue"] = money(row["revenue"] + money(fr.get("tableAmount")))
        try:
            hr = _dt.fromisoformat(str(fr.get("startedAt", "")).replace("Z", "+00:00")).hour
            hours[hr]["frames"] += 1
            hours[hr]["minutes"] += mins
        except Exception:
            pass

    tables = sorted(per_table.values(), key=lambda r: -r["minutes"])
    peak = max(hours, key=lambda h: h["minutes"]) if any(h["minutes"] for h in hours) else None
    return {
        "month": month,
        "clubName": club.get("name"),
        "tables": tables,
        "hours": hours,
        "peakHour": peak["hour"] if peak else None,
        "totalMinutes": sum(t["minutes"] for t in tables),
        "totalRevenue": money(sum(t["revenue"] for t in tables)),
    }
