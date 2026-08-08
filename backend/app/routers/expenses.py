"""Club expenses (stock purchases, rent, bills...) and the monthly finance report.

The finance report answers three owner questions for any month:
  1. P&L        — how much came in vs how much went out, and the net profit.
  2. Stock      — how much of each stock item was sold, at what profit.
  3. Balance    — what the club is owed (receivables + inventory) minus what
                  it owes (member wallet balances).
"""
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import deny_staff_admin, get_club_or_403, get_current_user, require_owner_billing
from ..database import get_db
from ..models import ExpenseIn
from ..services import PROJECTION, add_log
from ..utils import fmt_money, money, month_bounds, now_iso, today_key, uid, valid_date_key

router = APIRouter(prefix="/clubs/{club_id}", tags=["expenses & finance"])


def _norm_category(value: str | None) -> str:
    cat = (value or "misc").strip().lower()
    return cat or "misc"


# --------------------------------------------------------------- expenses


@router.get("/expenses")
async def list_expenses(club_id: str,
                        month: str = Query(default=None, description="YYYY-MM"),
                        user: dict = Depends(get_current_user),
                        db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    deny_staff_admin(user)  # staff never reads the expense book
    query: Dict[str, Any] = {"clubId": club_id}
    if month:
        try:
            start, end = month_bounds(month)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        query["date"] = {"$gte": start[:10], "$lt": end[:10]}
    cursor = db.expenses.find(query, PROJECTION)
    return [e async for e in cursor.sort([("date", -1), ("createdAt", -1)]).limit(1000)]


@router.post("/expenses", status_code=201)
async def create_expense(club_id: str, payload: ExpenseIn,
                         user: dict = Depends(require_owner_billing),
                         db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    deny_staff_admin(user)  # staff never writes expenses
    date_key = (payload.date or "").strip() or today_key()
    if not valid_date_key(date_key):
        raise HTTPException(400, "date must be a valid YYYY-MM-DD date")
    expense = {
        "id": uid(),
        "clubId": club_id,
        "title": payload.title.strip(),
        "category": _norm_category(payload.category),
        "amount": money(payload.amount),
        "date": date_key,
        "note": (payload.note or "").strip() or None,
        "refType": None,
        "refId": None,
        "createdAt": now_iso(),
    }
    await db.expenses.insert_one(dict(expense))
    await add_log(db, club_id, "ADMIN",
                  f"Expense added · {expense['title']} · {fmt_money(expense['amount'])}")
    return expense


@router.delete("/expenses/{expense_id}")
async def delete_expense(club_id: str, expense_id: str,
                         user: dict = Depends(require_owner_billing),
                         db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    deny_staff_admin(user)  # staff never deletes expenses
    expense = await db.expenses.find_one({"clubId": club_id, "id": expense_id}, PROJECTION)
    if not expense:
        raise HTTPException(404, "Expense not found")
    await db.expenses.delete_one({"clubId": club_id, "id": expense_id})
    note = " (stock already added stays)" if expense.get("refType") == "menu_item" else ""
    await add_log(db, club_id, "WARNING",
                  f"Expense deleted · {expense.get('title')} · {fmt_money(expense.get('amount'))}{note}",
                  type="adjustment", ref_type="expense", ref_id=expense_id)
    return {"ok": True, "deleted": expense_id}


# --------------------------------------------------------------- finance report


_SOURCE_KEYS = {
    "frame": ("frames", "Frame"),
    "item_bill": ("items", "Item Bill"),
    "membership": ("memberships", "Membership"),
    "manual": ("dueCollections", "Due Payment"),
    "tournament": ("tournaments", "Tournament"),
}


@router.get("/reports/finance")
async def finance_report(club_id: str,
                         month: str = Query(..., description="YYYY-MM"),
                         user: dict = Depends(get_current_user),
                         db: AsyncIOMotorDatabase = Depends(get_db)):
    """P&L + stock profit + balance sheet for a month.

    Income is cash-basis from the PAYMENT ledger (same source as the monthly
    revenue sheet); expenses are matched by their entry date; stock profit is
    accrual-basis from item bills created in the month.
    """
    await get_club_or_403(db, club_id, user)
    deny_staff_admin(user)  # staff never reads finance reports
    try:
        start, end = month_bounds(month)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    day_start, day_end = start[:10], end[:10]

    # ---- income: cash received this month (payment ledger) ---------------
    income = {"frames": 0.0, "items": 0.0, "memberships": 0.0, "dueCollections": 0.0, "tournaments": 0.0}
    counts = {"frames": 0, "itemBills": 0, "memberships": 0, "duePayments": 0, "tournaments": 0}
    count_keys = {"frame": "frames", "item_bill": "itemBills",
                  "membership": "memberships", "manual": "duePayments",
                  "tournament": "tournaments"}
    daily: Dict[str, Dict[str, float]] = {}

    cursor = db.logs.find(
        {"clubId": club_id, "tag": "PAYMENT",
         "createdAt": {"$gte": start, "$lt": end}}, PROJECTION,
    )
    async for log in cursor:
        ref = log.get("refType") if log.get("refType") in _SOURCE_KEYS else "frame"
        key, _label = _SOURCE_KEYS[ref]
        amount = money(log.get("amount"))
        income[key] = money(income[key] + amount)
        counts[count_keys[ref]] += 1
        day = str(log.get("createdAt", ""))[:10]
        d = daily.setdefault(day, {"date": day, "income": 0.0, "expenses": 0.0})
        d["income"] = money(d["income"] + amount)
    income_total = money(sum(income.values()))

    # ---- expenses ---------------------------------------------------------
    by_category: Dict[str, Dict[str, Any]] = {}
    expense_rows = []
    expense_total = 0.0
    cursor = db.expenses.find(
        {"clubId": club_id, "date": {"$gte": day_start, "$lt": day_end}}, PROJECTION,
    ).sort([("date", -1), ("createdAt", -1)])
    async for e in cursor:
        amount = money(e.get("amount"))
        cat = _norm_category(e.get("category"))
        expense_total = money(expense_total + amount)
        bucket = by_category.setdefault(cat, {"category": cat, "amount": 0.0, "count": 0})
        bucket["amount"] = money(bucket["amount"] + amount)
        bucket["count"] += 1
        d = daily.setdefault(e.get("date"), {"date": e.get("date"), "income": 0.0, "expenses": 0.0})
        d["expenses"] = money(d["expenses"] + amount)
        expense_rows.append(e)

    # ---- stock / item sales (accrual, this month's bills) -----------------
    menu_by_id = {}
    async for item in db.menu_items.find({"clubId": club_id}, PROJECTION):
        menu_by_id[item["id"]] = item

    per_item: Dict[str, Dict[str, Any]] = {}
    cursor = db.item_bills.find(
        {"clubId": club_id, "createdAt": {"$gte": start, "$lt": end}}, PROJECTION,
    )
    async for bill in cursor:
        for line in bill.get("items") or []:
            item_id = line.get("itemId") or line.get("name")
            qty = int(line.get("qty") or 0)
            revenue = money(line.get("amount"))
            if line.get("costAmount") is not None:
                cogs = money(line.get("costAmount"))
            else:  # legacy bill line without a cost snapshot
                cogs = money(qty * money((menu_by_id.get(line.get("itemId")) or {}).get("costPrice")))
            row = per_item.setdefault(item_id, {
                "itemId": line.get("itemId"),
                "name": line.get("name") or "Item",
                "category": (menu_by_id.get(line.get("itemId")) or {}).get("category") or "General",
                "qtySold": 0, "revenue": 0.0, "cogs": 0.0, "profit": 0.0,
            })
            row["qtySold"] += qty
            row["revenue"] = money(row["revenue"] + revenue)
            row["cogs"] = money(row["cogs"] + cogs)
            row["profit"] = money(row["revenue"] - row["cogs"])

    item_rows = sorted(per_item.values(), key=lambda r: (-r["profit"], r["name"]))
    stock_revenue = money(sum(r["revenue"] for r in item_rows))
    stock_cogs = money(sum(r["cogs"] for r in item_rows))

    # ---- balance sheet (current position, not just this month) ------------
    receivables = wallet_liability = 0.0
    async for m in db.members.find({"clubId": club_id, "active": {"$ne": False}}, PROJECTION):
        receivables = money(receivables + max(0.0, money(m.get("dueAmount"))))
        wallet_liability = money(wallet_liability + max(0.0, money(m.get("walletBalance"))))
    inventory_value = money(sum(
        max(0, int(i.get("stockQty") or 0)) * money(i.get("costPrice"))
        for i in menu_by_id.values()
        if i.get("active") is not False and i.get("stockQty") is not None
    ))

    # ---- daily sheet with running balance (cash basis) --------------------
    running = 0.0
    daily_rows = []
    for day in sorted(daily):
        row = daily[day]
        net = money(row["income"] - row["expenses"])
        running = money(running + net)
        daily_rows.append({**row, "net": net, "balance": running})

    return {
        "month": month,
        "income": {**income, "total": income_total, "counts": counts},
        "expenses": {
            "total": expense_total,
            "byCategory": sorted(by_category.values(), key=lambda b: -b["amount"]),
            "rows": expense_rows,
        },
        "stock": {
            "items": item_rows,
            "totalRevenue": stock_revenue,
            "totalCogs": stock_cogs,
            "totalProfit": money(stock_revenue - stock_cogs),
        },
        "pnl": {
            "incomeTotal": income_total,
            "expenseTotal": expense_total,
            "netProfit": money(income_total - expense_total),
        },
        "balanceSheet": {
            "assets": {"receivables": receivables, "inventory": inventory_value},
            "liabilities": {"memberWallets": wallet_liability},
            "netPosition": money(receivables + inventory_value - wallet_liability),
        },
        "daily": daily_rows,
    }
