"""Menu items CRUD and counter item billing."""
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import get_club_or_403, get_current_user, require_subscription
from ..billing import bill_items, restore_items_stock
from ..database import get_db
from ..models import (
    ItemBillIn,
    ItemBillPatchIn,
    MarkPaidIn,
    MenuItemIn,
    MenuItemPatchIn,
    RestockIn,
)
from ..services import PROJECTION, add_log, apply_member_balances
from ..utils import fmt_money, money, now_iso, today_key, uid

router = APIRouter(prefix="/clubs/{club_id}", tags=["items"])


# --------------------------------------------------------------- menu items

@router.get("/menu-items")
async def list_menu_items(club_id: str,
                          user: dict = Depends(get_current_user),
                          db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    cursor = db.menu_items.find({"clubId": club_id}, PROJECTION)
    return [i async for i in cursor.sort([("category", 1), ("name", 1)])]


@router.post("/menu-items", status_code=201)
async def create_menu_item(club_id: str, payload: MenuItemIn,
                           user: dict = Depends(require_subscription),
                           db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    item = {
        "id": uid(),
        "clubId": club_id,
        "name": payload.name.strip(),
        "category": (payload.category or "General").strip() or "General",
        "price": money(payload.price),
        "costPrice": money(payload.costPrice),
        "stockQty": max(0, int(payload.stockQty or 0)),
        "active": bool(payload.active),
        "unit": payload.unit,
        "reorderLevel": max(0, int(payload.reorderLevel if payload.reorderLevel is not None else 5)),
    }
    await db.menu_items.insert_one(dict(item))
    await add_log(db, club_id, "ADMIN",
                  f"Menu item added · {item['name']} · {fmt_money(item['price'])}")
    return item


async def _get_menu_item(db: AsyncIOMotorDatabase, club_id: str, item_id: str) -> Dict[str, Any]:
    item = await db.menu_items.find_one({"clubId": club_id, "id": item_id}, PROJECTION)
    if not item:
        raise HTTPException(404, "Menu item not found")
    return item


@router.patch("/menu-items/{item_id}")
async def update_menu_item(club_id: str, item_id: str, payload: MenuItemPatchIn,
                           user: dict = Depends(require_subscription),
                           db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    item = await _get_menu_item(db, club_id, item_id)
    data = payload.model_dump(exclude_unset=True)
    updates = {k: v for k, v in data.items() if v is not None}
    if "price" in updates:
        updates["price"] = money(updates["price"])
    if "costPrice" in updates:
        updates["costPrice"] = money(updates["costPrice"])
    if "reorderLevel" in updates:
        updates["reorderLevel"] = max(0, int(updates["reorderLevel"]))
    if updates:
        await db.menu_items.update_one({"clubId": club_id, "id": item_id}, {"$set": updates})
        await add_log(db, club_id, "ADMIN", f"Menu item updated · {item['name']}")
    return await _get_menu_item(db, club_id, item_id)


@router.post("/menu-items/{item_id}/restock", status_code=201)
async def restock_menu_item(club_id: str, item_id: str, payload: RestockIn,
                            user: dict = Depends(require_subscription),
                            db: AsyncIOMotorDatabase = Depends(get_db)):
    """Add stock to an item — the purchase is auto-recorded as an expense."""
    await get_club_or_403(db, club_id, user)
    item = await _get_menu_item(db, club_id, item_id)
    qty = int(payload.qty)
    unit_cost = money(payload.unitCost) if payload.unitCost is not None else money(item.get("costPrice"))
    if payload.unitCost is not None and money(payload.unitCost) != money(item.get("costPrice")):
        await db.menu_items.update_one(
            {"clubId": club_id, "id": item_id}, {"$set": {"costPrice": unit_cost}}
        )
    await db.menu_items.update_one(
        {"clubId": club_id, "id": item_id}, {"$inc": {"stockQty": qty}}
    )
    amount = money(qty * unit_cost)
    now = now_iso()
    expense = {
        "id": uid(),
        "clubId": club_id,
        "title": f"Stock purchase · {item['name']} ×{qty}",
        "category": "stock",
        "amount": amount,
        "date": today_key(),
        "note": f"{qty} pcs @ {fmt_money(unit_cost)}",
        "refType": "menu_item",
        "refId": item_id,
        "createdAt": now,
    }
    await db.expenses.insert_one(dict(expense))
    await add_log(
        db, club_id, "ADMIN",
        f"Stock added · {item['name']} +{qty} pcs @ {fmt_money(unit_cost)}"
        + (f" · expense {fmt_money(amount)}" if amount else ""),
    )
    item["stockQty"] = (item.get("stockQty") or 0) + qty
    item["costPrice"] = unit_cost
    return {"item": item, "expense": expense}


@router.delete("/menu-items/{item_id}")
async def delete_menu_item(club_id: str, item_id: str,
                           user: dict = Depends(require_subscription),
                           db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    item = await _get_menu_item(db, club_id, item_id)
    await db.menu_items.delete_one({"clubId": club_id, "id": item_id})
    await add_log(db, club_id, "ADMIN", f"Menu item deleted · {item['name']}")
    return {"ok": True, "deleted": item_id}


# --------------------------------------------------------------- item bills

async def _get_bill(db: AsyncIOMotorDatabase, club_id: str, bill_id: str) -> Dict[str, Any]:
    bill = await db.item_bills.find_one({"clubId": club_id, "id": bill_id}, PROJECTION)
    if not bill:
        raise HTTPException(404, "Item bill not found")
    return bill


def _status(paid: float, due: float) -> str:
    if due <= 0:
        return "paid"
    return "unpaid" if paid <= 0 else "partial"


def _items_summary(items) -> str:
    return ", ".join(f"{i.get('name')} x{i.get('qty')}" for i in items or [])


@router.get("/item-bills")
async def list_item_bills(club_id: str,
                          user: dict = Depends(get_current_user),
                          db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    cursor = db.item_bills.find({"clubId": club_id}, PROJECTION)
    return [b async for b in cursor.sort("createdAt", -1).limit(500)]


@router.post("/item-bills", status_code=201)
async def create_item_bill(club_id: str, payload: ItemBillIn,
                           user: dict = Depends(require_subscription),
                           db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)

    member = None
    if payload.memberId:
        member = await db.members.find_one(
            {"clubId": club_id, "id": payload.memberId}, PROJECTION
        )
        if not member:
            raise HTTPException(400, "Selected member not found")

    items, subtotal = await bill_items(db, club_id, payload.items)
    if money(payload.discount) > subtotal:
        raise HTTPException(400, "Discount cannot exceed the subtotal")
    discount = money(payload.discount)
    total = money(max(0.0, subtotal - discount))

    mode = payload.paymentMode
    if mode in ("wallet", "due") and not member:
        raise HTTPException(400, "A member is required for wallet or due bills")

    paid = due = wallet_part = due_part = external = 0.0
    if mode == "wallet":
        wallet_part = money(min(money(member.get("walletBalance")), total))
        due_part = money(total - wallet_part)
        paid, due = wallet_part, due_part
    elif mode == "due":
        due_part = total
        due = total
    else:  # cash / upi / card / mixed
        if payload.paidAmount is None:
            external = total
        else:
            external = money(min(money(payload.paidAmount), total))
        paid = external
        due = money(total - external)
        if member:
            due_part = due

    if member and (wallet_part or due_part):
        await apply_member_balances(
            db, club_id, member["id"], wallet_delta=-wallet_part, due_delta=due_part
        )

    now = now_iso()
    bill = {
        "id": uid(),
        "clubId": club_id,
        "customerName": payload.customerName.strip(),
        "memberId": member["id"] if member else None,
        "memberName": member.get("name") if member else None,
        "items": items,
        "subtotal": subtotal,
        "discount": discount,
        "total": total,
        "paidAmount": paid,
        "dueAmount": due,
        "walletPart": wallet_part,
        "duePart": due_part,
        "paymentMode": mode,
        "status": _status(paid, due),
        "notes": payload.notes,
        "createdAt": now,
        "updatedAt": now,
    }
    await db.item_bills.insert_one(dict(bill))

    summary = _items_summary(items)
    await add_log(
        db, club_id, "BILLING",
        f"Item bill · {bill['customerName']} · {summary} · Total {fmt_money(total)}"
        + (f" · Discount -{fmt_money(discount)}" if discount else "")
        + f" · Paid {fmt_money(paid)} ({mode.upper()})"
        + (f" · Due {fmt_money(due)}" if due else ""),
        member_id=bill["memberId"], member_name=bill["memberName"],
        amount=total, mode=mode, ref_type="item_bill", ref_id=bill["id"],
    )
    if external > 0:
        log_mode = mode if mode in ("cash", "upi", "card") else "cash"
        await add_log(
            db, club_id, "PAYMENT",
            f"Payment received · {fmt_money(external)} via {log_mode.upper()} · "
            f"Item bill · {bill['customerName']}",
            member_id=bill["memberId"], member_name=bill["memberName"],
            type="payment", amount=external, mode=log_mode,
            ref_type="item_bill", ref_id=bill["id"],
        )
    return bill


@router.patch("/item-bills/{bill_id}")
async def update_item_bill(club_id: str, bill_id: str, payload: ItemBillPatchIn,
                           user: dict = Depends(require_subscription),
                           db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    bill = await _get_bill(db, club_id, bill_id)
    updates = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    if updates:
        updates["updatedAt"] = now_iso()
        await db.item_bills.update_one({"clubId": club_id, "id": bill_id}, {"$set": updates})
    bill.update(updates)
    return bill


@router.post("/item-bills/{bill_id}/mark-paid")
async def mark_item_bill_paid(club_id: str, bill_id: str, payload: MarkPaidIn,
                              user: dict = Depends(require_subscription),
                              db: AsyncIOMotorDatabase = Depends(get_db)):
    """Record a later payment — the ledger entry lands in *this* month."""
    await get_club_or_403(db, club_id, user)
    bill = await _get_bill(db, club_id, bill_id)
    outstanding = money(bill.get("dueAmount"))
    amount = money(payload.amount)
    if outstanding <= 0:
        raise HTTPException(400, "Bill is already fully paid")
    if amount > outstanding:
        raise HTTPException(400, f"Amount exceeds outstanding ({fmt_money(outstanding)})")

    bill["paidAmount"] = money(bill.get("paidAmount") + amount)
    bill["dueAmount"] = money(outstanding - amount)
    if bill.get("memberId") and money(bill.get("duePart")) > 0:
        reduce = money(min(amount, bill["duePart"]))
        bill["duePart"] = money(bill["duePart"] - reduce)
        await apply_member_balances(db, club_id, bill["memberId"], due_delta=-reduce)
    bill["paymentMode"] = payload.mode
    bill["status"] = _status(bill["paidAmount"], bill["dueAmount"])
    bill["updatedAt"] = now_iso()
    await db.item_bills.update_one(
        {"clubId": club_id, "id": bill_id},
        {"$set": {k: bill[k] for k in ("paidAmount", "dueAmount", "duePart",
                                       "paymentMode", "status", "updatedAt")}},
    )
    await add_log(
        db, club_id, "PAYMENT",
        f"Item bill payment · {bill['customerName']} · {fmt_money(amount)} via "
        f"{payload.mode.upper()} · due left {fmt_money(bill['dueAmount'])}",
        member_id=bill.get("memberId"), member_name=bill.get("memberName"),
        type="payment", amount=amount, mode=payload.mode,
        ref_type="item_bill", ref_id=bill["id"],
    )
    return bill


@router.delete("/item-bills/{bill_id}")
async def delete_item_bill(club_id: str, bill_id: str,
                           user: dict = Depends(require_subscription),
                           db: AsyncIOMotorDatabase = Depends(get_db)):
    """Delete a bill and reverse its stored wallet/due balance effects."""
    await get_club_or_403(db, club_id, user)
    bill = await _get_bill(db, club_id, bill_id)
    if bill.get("memberId"):
        wallet_back = money(bill.get("walletPart"))
        due_back = money(bill.get("duePart"))
        if wallet_back or due_back:
            await apply_member_balances(
                db, club_id, bill["memberId"],
                wallet_delta=wallet_back, due_delta=-due_back,
            )
    await restore_items_stock(db, club_id, bill.get("items"))
    await db.item_bills.delete_one({"clubId": club_id, "id": bill_id})
    await add_log(
        db, club_id, "WARNING",
        f"Item bill deleted · {bill['customerName']} · total {fmt_money(bill.get('total'))}"
        + (f" · wallet restored {fmt_money(bill['walletPart'])}" if money(bill.get("walletPart")) else "")
        + (f" · due reversed {fmt_money(bill['duePart'])}" if money(bill.get("duePart")) else ""),
        member_id=bill.get("memberId"), member_name=bill.get("memberName"),
        type="adjustment", ref_type="item_bill", ref_id=bill_id,
    )
    return {"ok": True, "deleted": bill_id}
