"""Seed rich demo data for local development through the running API.

Creates: master account + seller plan, owner account + club, stock items
(with restock purchases recorded as expenses), expenses across the month,
members (incl. one membership sale), item bills (paid / partial / due),
a couple of billed frames and due collections.

Usage:
    python3 scripts/seed_demo.py            # against http://localhost:8000
    BASE=http://localhost:5173 python3 scripts/seed_demo.py   # via vite proxy
"""
import os
import sys
import time

import httpx

BASE = os.environ.get("BASE", "http://localhost:8000").rstrip("/")
MONTH = os.environ.get("SEED_MONTH")  # e.g. "2026-08"; defaults to current month


def fail(msg: str) -> None:
    print(f"SEED ERROR: {msg}")
    sys.exit(1)


def api(client: httpx.Client, method: str, path: str, token: str | None = None, **kw):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    r = client.request(method, f"{BASE}/api{path}", headers=headers, timeout=30, **kw)
    if r.status_code >= 400:
        fail(f"{method} {path} -> {r.status_code}: {r.text[:200]}")
    return r.json()


def main() -> None:
    from datetime import datetime
    today = datetime.now()
    month = MONTH or today.strftime("%Y-%m")
    day = today.strftime("%Y-%m-%d")
    d = lambda n: f"{month}-{n:02d}"  # noqa: E731

    with httpx.Client() as c:
        # ---------------- master + seller plan ----------------
        m = api(c, "POST", "/auth/dev", json={"email": "master@rowdys.dev", "name": "Master Boss"})
        mt = m["token"]
        plans = api(c, "GET", "/subscription-plans", token=mt)
        if not plans:
            api(c, "POST", "/master/subscription-plans", token=mt, json={
                "name": "Starter Trial", "description": "14-day free trial",
                "price": 499, "billingCycle": "monthly", "durationDays": 30,
                "trialDays": 14, "maxClubs": 2,
                "features": ["2 clubs", "Full billing", "Reports"],
                "recommended": True, "sortOrder": 1,
            })
        print("master + seller plan ok")

        # ---------------- owner + club ----------------
        o = api(c, "POST", "/auth/dev", json={"email": "owner@rowdys.dev", "name": "Raju Bhai"})
        ot = o["token"]
        user = o["user"]
        if not user.get("clubIds"):
            visible = api(c, "GET", "/subscription-plans", token=ot)
            plan_id = visible[0]["id"] if visible else None
            if plan_id:
                api(c, "POST", "/account/subscription/select", token=ot, json={"planId": plan_id})
            club = api(c, "POST", "/clubs", token=ot, json={"name": "Rowdy's Den"})
        else:
            clubs = api(c, "GET", "/clubs", token=ot)
            club = clubs[0]
        cid = club["id"]
        print(f"owner + club ok ({club['name']} · {cid})")

        tables = api(c, "GET", f"/clubs/{cid}/tables", token=ot)
        if not tables:
            fail("club has no tables (defaults missing)")
        print(f"tables: {[t['name'] for t in tables]}")

        # ---------------- stock items + restock (auto expenses) ----------------
        stock_items = [
            ("Cold Drink", "Drinks", 40, 15, 100, "bottle"),
            ("Chai / Coffee", "Cafe", 25, 8, 100, "cup"),
            ("Water Bottle", "Drinks", 20, 10, 60, "bottle"),
            ("Maggi", "Snacks", 60, 18, 40, "plate"),
            ("Energy Drink", "Drinks", 120, 65, 30, "can"),
            ("Sandwich", "Snacks", 80, 30, 25, "plate"),
            ("Chips", "Snacks", 30, 12, 40, "packet"),
        ]
        items = {}
        for name, cat, price, cost, qty, unit in stock_items:
            it = api(c, "POST", f"/clubs/{cid}/menu-items", token=ot, json={
                "name": name, "category": cat, "price": price, "costPrice": cost,
                "stockQty": 0, "unit": unit, "active": True,
            })
            api(c, "POST", f"/clubs/{cid}/menu-items/{it['id']}/restock", token=ot,
                json={"qty": qty, "unitCost": cost})
            items[name] = it["id"]
        print(f"stock items ok ({len(items)} items, restock expenses recorded)")

        # ---------------- manual expenses (spread across the month) ----------------
        expenses = [
            ("Hall Rent - August", "rent", 15000, d(1), "monthly hall rent"),
            ("Staff Salary - Chottu", "salary", 8000, d(1), "table boy monthly"),
            ("Electricity Bill", "electricity", 2200, d(3), "board meter"),
            ("Table Cloth Brush + Chalks", "maintenance", 600, d(4), "cue tips, chalks, brush"),
            ("Cleaning & Phenyl", "misc", 300, day, ""),
        ]
        for title, cat, amt, dt, note in expenses:
            if dt <= day:
                api(c, "POST", f"/clubs/{cid}/expenses", token=ot,
                    json={"title": title, "category": cat, "amount": amt, "date": dt, "note": note or None})
        print("manual expenses ok")

        # ---------------- membership plan + members ----------------
        plans = api(c, "GET", f"/clubs/{cid}/plans", token=ot)
        wallet_plan = next((p for p in plans if p["type"] == "wallet"), None)
        if not wallet_plan:
            wallet_plan = api(c, "POST", f"/clubs/{cid}/plans", token=ot, json={
                "name": "₹500 Wallet (₹600 value)", "type": "wallet",
                "amount": 500, "value": 600, "days": 90, "active": True,
                "description": "Top-up wallet with bonus credit",
            })
        ravi = api(c, "POST", f"/clubs/{cid}/members", token=ot, json={
            "name": "Ravi Kumar", "phone": "9829012345", "planId": wallet_plan["id"],
            "planPaymentMode": "cash",
        })
        imran = api(c, "POST", f"/clubs/{cid}/members", token=ot, json={
            "name": "Imran Khan", "phone": "9829054321", "dueAmount": 120,
        })
        honey = api(c, "POST", f"/clubs/{cid}/members", token=ot, json={
            "name": "Honey Singh", "phone": "9829099999",
        })
        print(f"members ok (Ravi ₹500 wallet plan sold, Imran ₹120 old due)")

        # ---------------- item bills ----------------
        def bill(customer, lines, mode="cash", paid=None, member=None, discount=0):
            body = {
                "customerName": customer,
                "memberId": member,
                "items": [{"itemId": items[n], "qty": q} for n, q in lines],
                "discount": discount,
                "paymentMode": mode,
            }
            if paid is not None:
                body["paidAmount"] = paid
            return api(c, "POST", f"/clubs/{cid}/item-bills", token=ot, json=body)

        bill("Guest · Suresh", [("Cold Drink", 2), ("Chips", 1)])
        bill("Guest · Vikram", [("Energy Drink", 1), ("Sandwich", 1)], mode="upi")
        bill("Guest · Banti", [("Maggi", 2), ("Chai / Coffee", 2)])
        bill("Guest · Pooja", [("Water Bottle", 2)], mode="card")
        bill("Guest · Monty", [("Sandwich", 1), ("Cold Drink", 1)], discount=10)
        partial = bill("Guest · Raja", [("Maggi", 1), ("Chai / Coffee", 2)], paid=50)  # due 60
        bill("Ravi Kumar", [("Cold Drink", 2), ("Chips", 1)], mode="wallet", member=ravi["id"])
        bill("Imran Khan", [("Cold Drink", 3), ("Chips", 2)], mode="due", member=imran["id"])
        bill("Honey Singh", [("Energy Drink", 1)], mode="wallet", member=honey["id"])
        bill("Guest · Farhan", [("Chai / Coffee", 4)], mode="upi")
        bill("Guest · Deepak", [("Chips", 2), ("Water Bottle", 1)], discount=5)
        print("item bills ok (10 paid + 1 partial + wallet/due member bills)")

        # pay off the partial bill next (shows as a collection)
        due_left = partial.get("dueAmount") or 0
        if due_left > 0:
            api(c, "POST", f"/clubs/{cid}/item-bills/{partial['id']}/mark-paid", token=ot,
                json={"amount": due_left, "mode": "cash"})

        # due collection from Imran (old due ₹120 -> pay ₹70, ₹50 left)
        api(c, "POST", f"/clubs/{cid}/members/{imran['id']}/payments", token=ot,
            json={"amount": 70, "mode": "upi", "note": "old due part payment"})

        # ---------------- frames ----------------
        def frame(table_name, players, winners, paid=None):
            t = next(t for t in tables if t["name"].lower().startswith(table_name.lower()))
            s = api(c, "POST", f"/clubs/{cid}/sessions", token=ot, json={
                "tableId": t["id"], "matchMode": "solo",
                "players": [{"label": p, "type": "guest"} for p in players],
            })
            time.sleep(2)  # so the clock runs at least a few seconds
            api(c, "POST", f"/clubs/{cid}/sessions/{s['id']}/stop", token=ot)
            body = {"winnerPlayerIds": [s["players"][winners[0]]["id"]] if winners else []}
            if paid is not None:
                body["paidAmount"] = paid
            f = api(c, "POST", f"/clubs/{cid}/sessions/{s['id']}/confirm", token=ot, json=body)
            return f

        f1 = frame("Snooker", ["Aslam", "Gaffar"], [1])  # loser pays min charge
        f2 = frame("Pool", ["Tony", "Balu"], [1])
        print(f"frames ok ({len([f1, f2])} billed frames)")

        # ---------------- tournaments ----------------
        def add_players(tid, names):
            t = None
            for i, nm in enumerate(names):
                t = api(c, "POST", f"/clubs/{cid}/tournaments/{tid}/participants", token=ot,
                        json={"name": nm, "phone": f"98290{i + 11}440", "paidEntry": True,
                              "mode": "cash"})
            return t

        t1 = api(c, "POST", f"/clubs/{cid}/tournaments", token=ot, json={
            "name": "Friday Snooker Open", "game": "snooker", "tableRate": 120,
            "date": day, "entryFee": 100, "prize1": 500, "prize2": 200,
        })
        t1 = add_players(t1["id"], ["Ravi Kumar", "Imran Khan", "Honey Singh", "Vikram"])
        t1 = api(c, "POST", f"/clubs/{cid}/tournaments/{t1['id']}/start", token=ot)
        sf = t1["matches"]
        pool_tbl = next(t for t in tables if t["name"].lower().startswith("pool"))
        api(c, "POST", f"/clubs/{cid}/tournaments/{t1['id']}/matches/{sf[0]['id']}/play",
            token=ot, json={"tableId": pool_tbl["id"]})
        t1 = api(c, "POST", f"/clubs/{cid}/tournaments/{t1['id']}/matches/{sf[0]['id']}/result",
                 token=ot, json={"winner": "1", "score1": 2, "score2": 0})
        sf2 = t1["matches"][1]
        t1 = api(c, "POST", f"/clubs/{cid}/tournaments/{t1['id']}/matches/{sf2['id']}/result",
                 token=ot, json={"winner": "2", "score1": 1, "score2": 2})
        fin = t1["matches"][2]
        t1 = api(c, "POST", f"/clubs/{cid}/tournaments/{t1['id']}/matches/{fin['id']}/result",
                 token=ot, json={"winner": "1", "score1": 3, "score2": 2})

        t2 = api(c, "POST", f"/clubs/{cid}/tournaments", token=ot, json={
            "name": "Sunday Pool Challenge", "game": "pool",
            "date": day, "entryFee": 150, "prize1": 800, "prize2": 300,
        })
        add_players(t2["id"], ["Ravi Kumar", "Monty"])
        api(c, "POST", f"/clubs/{cid}/tournaments/{t2['id']}/participants", token=ot,
            json={"name": "Balu", "paidEntry": False})
        print(f"tournaments ok (1 completed · champion {t1.get('winnerName')} + 1 upcoming)")

        # ---------------- summary ----------------
        fin = api(c, "GET", f"/clubs/{cid}/reports/finance?month={month}", token=ot)
        pnl = fin["pnl"]
        print("\n==== SEED COMPLETE ====")
        print(f"  income total    : ₹{pnl['incomeTotal']}")
        print(f"  expenses total  : ₹{pnl['expenseTotal']}")
        print(f"  net profit      : ₹{pnl['netProfit']}")
        print(f"  stock profit    : ₹{fin['stock']['totalProfit']}")
        print(f"  balance sheet   : {fin['balanceSheet']}")
        print(f"Login: owner@rowdys.dev (dev login) · club: {club['name']}")


if __name__ == "__main__":
    main()
