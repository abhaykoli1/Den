"""End-to-end API test for the Rowdy's Den backend.

Runs the full FastAPI app against an in-memory MongoDB replacement
(mongomock_motor) and exercises the master spec's required test examples:
billing rules, wallet/due/pass/premium, winner correction, membership sales,
subscription lock (402), tenant isolation (403), auth (401) and reporting.

Run:  cd backend && python3 tests/e2e_test.py
"""
import os
import sys
from datetime import datetime, timedelta, timezone

os.environ.update({
    "AUTH_DEV_MODE": "true",
    "AUTH_DISABLED": "false",
    "MASTER_ADMIN_EMAILS": "master@example.dev",
    "JWT_SECRET": "test-secret-test-secret-test-secret-42",
    "MONGODB_URI": "mongodb://unused:27017",
})

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import app.database as database  # noqa: E402
import app.main as main  # noqa: E402

FAKE = AsyncMongoMockClient()["rowdys_test"]


async def fake_ensure(_db):
    await database.ensure_indexes(FAKE)


main.ensure_indexes = fake_ensure
main.app.dependency_overrides[database.get_db] = lambda: FAKE

RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL "), name, ("— " + str(extra) if extra else ""))


def backdate_session(session_id, minutes):
    started = (datetime.now(timezone.utc) - timedelta(minutes=minutes - 0.5))
    iso = started.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    import asyncio
    asyncio.run(FAKE.sessions.update_one({"id": session_id}, {"$set": {"startedAt": iso}}))


def run():
    with TestClient(main.app, raise_server_exceptions=False) as c:
        H = lambda t: {"Authorization": f"Bearer {t}"}

        # ---------------- auth & onboarding ----------------
        r = c.post("/api/auth/dev", json={"email": "master@example.dev", "name": "Boss"})
        check("dev login (master email)", r.status_code == 200, r.status_code)
        master = r.json()
        check("master role assigned", master["user"]["role"] == "master")
        MT = master["token"]

        r = c.get("/api/auth/me")
        check("401 without token", r.status_code == 401, r.status_code)

        r = c.post("/api/master/subscription-plans", json={
            "name": "Starter Trial", "price": 999, "billingCycle": "monthly",
            "durationDays": 30, "trialDays": 14, "maxClubs": 1,
            "features": ["1 club", "Full billing"], "recommended": True,
        }, headers=H(MT))
        check("master creates seller plan", r.status_code == 201, r.text[:120])
        plan = r.json()

        r = c.post("/api/auth/dev", json={"email": "owner@example.dev", "name": "Owner A"})
        owner_a = r.json(); OT = owner_a["token"]
        check("owner role default", owner_a["user"]["role"] == "owner")

        r = c.get("/api/subscription-plans", headers=H(OT))
        check("onboarding lists trial plan", any(p["name"] == "Starter Trial" for p in r.json()))

        r = c.post("/api/clubs", json={"name": "Nope Club"}, headers=H(OT))
        check("club create locked before subscription -> 402", r.status_code == 402, r.status_code)

        r = c.post("/api/account/subscription/select", json={"planId": plan["id"]}, headers=H(OT))
        check("trial subscription starts immediately", r.json()["subscription"]["status"] == "trial")

        r = c.post("/api/clubs", json={"name": "Rowdy's Den"}, headers=H(OT))
        check("club created", r.status_code == 201, r.text[:120])
        club = r.json(); CID = club["id"]

        r = c.get(f"/api/clubs/{CID}/data", headers=H(OT))
        data = r.json()
        check("default tables seeded", [t["name"] for t in data["tables"]] == ["Snooker", "Pool"])
        pool = next(t for t in data["tables"] if t["name"] == "Pool")

        r = c.post("/api/clubs", json={"name": "Second Club"}, headers=H(OT))
        check("maxClubs enforced server-side -> 400", r.status_code == 400, r.status_code)

        # ---------------- tenant isolation ----------------
        r = c.post("/api/auth/dev", json={"email": "other@example.dev", "name": "Owner B"})
        other = r.json(); BT = other["token"]
        r = c.get(f"/api/clubs/{CID}/data", headers=H(BT))
        check("tenant violation -> 403", r.status_code == 403, r.status_code)

        # ---------------- subscription lock (example 12) ----------------
        r = c.get("/api/master/overview", headers=H(MT))
        overview = r.json()
        oa_id = owner_a["user"]["id"]
        r = c.patch(f"/api/master/users/{oa_id}/subscription",
                    json={"status": "expired"}, headers=H(MT))
        check("master expires owner subscription", r.status_code == 200)
        r = c.post(f"/api/clubs/{CID}/members", json={"name": "Blocked"}, headers=H(OT))
        check("expired subscription mutation -> 402", r.status_code == 402, r.status_code)
        r = c.get(f"/api/clubs/{CID}/data", headers=H(OT))
        check("GET still works while locked -> 200", r.status_code == 200)
        r = c.patch(f"/api/master/users/{oa_id}/subscription",
                    json={"status": "active"}, headers=H(MT))
        check("master reactivates", r.json()["subscription"]["status"] == "active")

        # ---------------- staff admin-area lockdown ----------------
        r = c.post("/api/auth/dev", json={"email": "staff@example.dev", "name": "Staff S"})
        check("staff dev login", r.status_code == 200)
        staff = r.json(); ST = staff["token"]
        import asyncio as _a
        _a.run(FAKE.users.update_one(
            {"id": staff["user"]["id"]},
            {"$set": {"role": "staff", "clubIds": [CID], "subscription": staff["user"].get("subscription")}}))
        MM = datetime.now(timezone.utc).strftime("%Y-%m")
        r = c.get(f"/api/clubs/{CID}/reports/monthly?month={MM}", headers=H(ST))
        check("staff + revenue sheet -> 403", r.status_code == 403, r.status_code)
        r = c.get(f"/api/clubs/{CID}/reports/finance?month={MM}", headers=H(ST))
        check("staff + finance report -> 403", r.status_code == 403, r.status_code)
        r = c.get(f"/api/clubs/{CID}/expenses?month={MM}", headers=H(ST))
        check("staff + expenses read -> 403", r.status_code == 403, r.status_code)
        r = c.post(f"/api/clubs/{CID}/expenses",
                   json={"title": "x", "category": "misc", "amount": 1}, headers=H(ST))
        check("staff + expense write -> 403", r.status_code == 403, r.status_code)
        r = c.get("/api/team", headers=H(ST))
        check("staff + team overview -> 403", r.status_code == 403, r.status_code)
        # staff can still do day-to-day operations
        r = c.get(f"/api/clubs/{CID}/data", headers=H(ST))
        check("staff + club data -> 200", r.status_code == 200, r.status_code)
        r = c.get(f"/api/clubs/{CID}/members", headers=H(ST))
        check("staff + members -> 200", r.status_code == 200, r.status_code)

        # ---------------- team overview (owner) ----------------
        r = c.get("/api/team", headers=H(OT))
        check("owner + team overview -> 200", r.status_code == 200, r.status_code)
        team = r.json()
        row = next((t for t in team if t["club"]["id"] == CID), None)
        check("team lists the club", row is not None)
        emails = {s["email"] for s in (row["staff"] if row else [])}
        check("team shows owner + staff, never masters",
              {"owner@example.dev", "staff@example.dev"} <= emails and "master@example.dev" not in emails)
        r = c.get("/api/team", headers=H(MT))
        check("master + team overview -> 200", r.status_code == 200, r.status_code)


        # ---------------- membership plans & members (examples 8/9) ----------------
        r = c.post(f"/api/clubs/{CID}/plans", json={
            "name": "Gold Wallet", "type": "wallet", "amount": 500, "value": 600, "days": 30},
            headers=H(OT))
        gold_wallet = r.json()
        r = c.post(f"/api/clubs/{CID}/plans", json={
            "name": "Premium 5%", "type": "monthly", "amount": 100, "days": 30,
            "tableDiscountPercent": 5}, headers=H(OT))
        premium = r.json()
        r = c.post(f"/api/clubs/{CID}/plans", json={
            "name": "5 Frame Pack", "type": "pass", "amount": 300, "value": 5, "days": 30},
            headers=H(OT))
        pass_plan = r.json()

        r = c.post(f"/api/clubs/{CID}/members", json={
            "name": "Abhay", "phone": "9000000001", "planId": gold_wallet["id"],
            "planPaymentMode": "upi"}, headers=H(OT))
        abhay = r.json()
        check("wallet plan auto-category = wallet", abhay["type"] == "wallet", abhay["type"])
        check("wallet credit applied (600)", abhay["walletBalance"] == 600)
        r = c.get(f"/api/clubs/{CID}/data", headers=H(OT))
        sales = r.json()["membershipSales"]
        check("membership sale recorded ₹500", len(sales) == 1 and sales[0]["amount"] == 500)
        check("today earnings include sale", r.json()["stats"]["todayEarnings"] == 500)

        r = c.patch(f"/api/clubs/{CID}/members/{abhay['id']}",
                    json={"planId": gold_wallet["id"]}, headers=H(OT))
        r = c.get(f"/api/clubs/{CID}/data", headers=H(OT))
        check("same plan not sold twice (example 9)", len(r.json()["membershipSales"]) == 1)

        r = c.post(f"/api/clubs/{CID}/members", json={
            "name": "Honey", "phone": "9000000002", "planId": premium["id"],
            "planPaymentMode": "cash"}, headers=H(OT))
        honey = r.json()
        check("monthly plan auto-category = monthly", honey["type"] == "monthly")

        # ---------------- example 1: premium loser ----------------
        r = c.post(f"/api/clubs/{CID}/sessions", json={
            "tableId": pool["id"], "matchMode": "solo",
            "players": [
                {"label": "Abhay", "type": "member", "memberId": abhay["id"]},
                {"label": "Honey", "type": "member", "memberId": honey["id"]},
            ]}, headers=H(OT))
        s1 = r.json(); backdate_session(s1["id"], 20)  # Pool ₹180/h → 20m = ₹60
        c.post(f"/api/clubs/{CID}/sessions/{s1['id']}/stop", headers=H(OT))
        honey_seat = next(p for p in s1["players"] if p["memberId"] == honey["id"])
        r = c.post(f"/api/clubs/{CID}/sessions/{s1['id']}/confirm", json={
            "winnerPlayerIds": [next(p for p in s1["players"]
                                   if p["memberId"] == abhay["id"])["id"]]},
            headers=H(OT))
        f1 = r.json()
        check("ex1 table amount ₹60", f1["tableAmount"] == 60, f1["tableAmount"])
        check("ex1 premium discount ₹3", f1["membershipDiscount"] == 3)
        check("ex1 frame amount ₹57", f1["frameAmount"] == 57)
        check("ex1 winner wallet untouched",
              f1["settlements"][0]["memberName"] == "Honey" and len(f1["settlements"]) == 1)
        r = c.get(f"/api/clubs/{CID}/members", headers=H(OT))
        check("ex1 winner wallet unchanged in db",
              next(m for m in r.json() if m["name"] == "Abhay")["walletBalance"] == 600)
        r = c.get(f"/api/clubs/{CID}/logs", headers=H(OT))
        check("ex1 log shows Premium -₹3", any("Premium -₹3" in l["message"] for l in r.json()))

        # double-billing protection: session gone
        r = c.post(f"/api/clubs/{CID}/sessions/{s1['id']}/confirm",
                   json={"winnerPlayerIds": [honey_seat["id"]]}, headers=H(OT))
        check("double confirm blocked -> 404/400", r.status_code in (400, 404), r.status_code)

        # ---------------- example 7: wallet overflow ----------------
        c.patch(f"/api/clubs/{CID}/members/{honey['id']}", json={"walletBalance": 40}, headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/sessions", json={
            "tableId": pool["id"], "players": [
                {"label": "Abhay", "type": "member", "memberId": abhay["id"]},
                {"label": "Honey", "type": "member", "memberId": honey["id"]},
            ]}, headers=H(OT))
        s2 = r.json(); backdate_session(s2["id"], 20)
        c.post(f"/api/clubs/{CID}/sessions/{s2['id']}/stop", headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/sessions/{s2['id']}/confirm", json={
            "winnerPlayerIds": [next(p for p in s2["players"]
                                   if p["memberId"] == abhay["id"])["id"]],
            "paidAmount": 0}, headers=H(OT))
        f2 = r.json()
        st = f2["settlements"][0]
        check("ex7 wallet part ₹40", st["walletPart"] == 40, st)
        check("ex7 due part ₹17", st["duePart"] == 17)
        r = c.get(f"/api/clubs/{CID}/logs", headers=H(OT))
        check("ex7 log shows wallet -₹40 + due +₹17",
              any("wallet -₹40 + due +₹17" in l["message"] for l in r.json()))
        r = c.post(f"/api/clubs/{CID}/members/{honey['id']}/payments",
                   json={"amount": 9999, "mode": "cash"}, headers=H(OT))
        check("overpayment blocked -> 400", r.status_code == 400)
        r = c.post(f"/api/clubs/{CID}/members/{honey['id']}/payments",
                   json={"amount": 17, "mode": "upi"}, headers=H(OT))
        check("due payment clears to 0", r.json()["member"]["dueAmount"] == 0)

        # ---------------- example 5: old due ----------------
        c.patch(f"/api/clubs/{CID}/members/{abhay['id']}", json={"dueAmount": 100}, headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/sessions", json={
            "tableId": pool["id"], "players": [
                {"label": "Abhay", "type": "member", "memberId": abhay["id"]},
                {"label": "Honey", "type": "member", "memberId": honey["id"]},
            ]}, headers=H(OT))
        s3 = r.json(); backdate_session(s3["id"], 30)  # 30m = ₹90
        c.post(f"/api/clubs/{CID}/sessions/{s3['id']}/stop", headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/sessions/{s3['id']}/confirm", json={
            "winnerPlayerIds": [next(p for p in s3["players"]
                                   if p["memberId"] == honey["id"])["id"]],
            "paymentMode": "due"}, headers=H(OT))
        f3 = r.json()
        check("ex5 old due shown separately (100)", f3["oldDueAmount"] == 100)
        check("ex5 total = old due + frame (190)", f3["totalAmount"] == 190, f3["totalAmount"])
        r = c.get(f"/api/clubs/{CID}/members", headers=H(OT))
        check("ex5 add-to-due final due ₹190",
              next(m for m in r.json() if m["name"] == "Abhay")["dueAmount"] == 190)
        r = c.post(f"/api/clubs/{CID}/members/{abhay['id']}/payments",
                   json={"amount": 190, "mode": "cash"}, headers=H(OT))
        check("ex5 ₹190 cash clears due", r.json()["member"]["dueAmount"] == 0)

        # ---------------- example 6: winner correction ----------------
        r = c.patch(f"/api/clubs/{CID}/frames/{f1['id']}/winners",
                    json={"winnerPlayerIds": [honey_seat["id"]]}, headers=H(OT))
        f1b = r.json()
        check("ex6 winners updated", f1b["winners"] == ["Honey"], f1b["winners"])
        check("ex6 new loser charged", f1b["settlements"][0]["memberName"] == "Abhay")
        check("ex6 premium removed (no monthly loser)", f1b["membershipDiscount"] == 0)
        check("ex6 new frame amount ₹60", f1b["frameAmount"] == 60)
        r = c.get(f"/api/clubs/{CID}/members", headers=H(OT))
        abhay_now = next(m for m in r.json() if m["name"] == "Abhay")
        check("ex6 abhay wallet 600-60 = 540", abhay_now["walletBalance"] == 540,
              abhay_now["walletBalance"])
        r = c.get(f"/api/clubs/{CID}/logs", headers=H(OT))
        check("ex6 adjustment log created",
              any("Winner correction" in l["message"] for l in r.json()))

        # ---------------- example 4: full hourly pass (+ winner premium ignored) ----------------
        c.patch(f"/api/clubs/{CID}/members/{abhay['id']}",
                json={"planId": pass_plan["id"], "planPaymentMode": "card"}, headers=H(OT))
        r = c.get(f"/api/clubs/{CID}/members", headers=H(OT))
        abhay_now = next(m for m in r.json() if m["name"] == "Abhay")
        check("pass plan gives 5 frames", abhay_now["passFramesLeft"] == 5)

        r = c.post(f"/api/clubs/{CID}/sessions", json={
            "tableId": pool["id"], "players": [
                {"label": "Abhay", "type": "member", "memberId": abhay["id"]},
                {"label": "Honey", "type": "member", "memberId": honey["id"]},
            ]}, headers=H(OT))
        s4 = r.json(); backdate_session(s4["id"], 60)  # 60m = ₹180
        c.post(f"/api/clubs/{CID}/sessions/{s4['id']}/stop", headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/sessions/{s4['id']}/confirm", json={
            "winnerPlayerIds": [next(p for p in s4["players"]
                                   if p["memberId"] == honey["id"])["id"]]},
            headers=H(OT))
        f4 = r.json()
        check("ex4 pass credit = full ₹180 not seat share", f4["passTableCredit"] == 180,
              f4["passTableCredit"])
        check("ex4 total zero", f4["frameAmount"] == 0 and f4["totalAmount"] == 0)
        check("ex4 winner premium ignored (membership 0)", f4["membershipDiscount"] == 0)
        r = c.get(f"/api/clubs/{CID}/members", headers=H(OT))
        abhay_now = next(m for m in r.json() if m["name"] == "Abhay")
        check("ex4 exactly one pass consumed", abhay_now["passFramesLeft"] == 4)
        check("ex4 wallet untouched", abhay_now["walletBalance"] == 540)

        # ---------------- example 3: winner pass ignored ----------------
        r = c.post(f"/api/clubs/{CID}/sessions", json={
            "tableId": pool["id"], "players": [
                {"label": "Abhay", "type": "member", "memberId": abhay["id"]},
                {"label": "Guest Alam", "type": "guest"},
            ]}, headers=H(OT))
        s5 = r.json(); backdate_session(s5["id"], 60)
        c.post(f"/api/clubs/{CID}/sessions/{s5['id']}/stop", headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/sessions/{s5['id']}/confirm", json={
            "winnerPlayerIds": [next(p for p in s5["players"] if p.get("memberId"))["id"]]},
            headers=H(OT))
        f5 = r.json()
        check("ex3 guest pays full ₹180", f5["paidAmount"] == 180 and f5["dueAmount"] == 0,
              (f5["paidAmount"], f5["dueAmount"]))
        check("ex3 pass credit zero", f5["passTableCredit"] == 0)
        r = c.get(f"/api/clubs/{CID}/members", headers=H(OT))
        check("ex3 winner pass unchanged",
              next(m for m in r.json() if m["name"] == "Abhay")["passFramesLeft"] == 4)

        # ---------------- 2v2 teams ----------------
        r = c.post(f"/api/clubs/{CID}/sessions", json={
            "tableId": pool["id"], "matchMode": "2v2",
            "players": [
                {"label": "Abhay", "type": "member", "memberId": abhay["id"], "team": "A"},
                {"label": "P1", "type": "guest", "team": "A"},
                {"label": "Honey", "type": "member", "memberId": honey["id"], "team": "B"},
                {"label": "P2", "type": "guest", "team": "B"},
            ]}, headers=H(OT))
        check("2v2 start ok", r.status_code == 201, r.text[:100])
        s6 = r.json(); backdate_session(s6["id"], 20)
        c.post(f"/api/clubs/{CID}/sessions/{s6['id']}/stop", headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/sessions/{s6['id']}/confirm",
                   json={"winningTeam": "B", "paidAmount": 60}, headers=H(OT))
        check("2v2 billed, team B wins", r.status_code == 201 and r.json()["winningTeam"] == "B",
              r.status_code)
        check("2v2 winners = team B", set(r.json()["winners"]) == {"Honey", "P2"})

        # ---------------- item bills (examples 10 + delete reversal) ----------------
        r = c.post(f"/api/clubs/{CID}/menu-items", json={
            "name": "Tea", "category": "Cafe", "price": 20, "costPrice": 8, "stockQty": 50},
            headers=H(OT))
        tea = r.json()
        check("menu item stores cost + stock",
              r.status_code == 201 and tea["costPrice"] == 8 and tea["stockQty"] == 50)
        r = c.post(f"/api/clubs/{CID}/menu-items", json={
            "name": "Sandwich", "category": "Cafe", "price": 50, "costPrice": 30, "stockQty": 20},
            headers=H(OT))
        sand = r.json()

        r = c.post(f"/api/clubs/{CID}/item-bills", json={
            "customerName": "Guest", "items": [{"itemId": tea["id"], "qty": 999}],
            "paymentMode": "cash"}, headers=H(OT))
        check("overselling stock is blocked (400)", r.status_code == 400, r.status_code)

        r = c.post(f"/api/clubs/{CID}/item-bills", json={
            "customerName": "Honey", "memberId": honey["id"],
            "items": [{"itemId": tea["id"], "qty": 3}, {"itemId": sand["id"], "qty": 1}],
            "paymentMode": "cash", "paidAmount": 0}, headers=H(OT))
        b1 = r.json()
        check("item bill subtotal ₹110", b1["subtotal"] == 110 and b1["dueAmount"] == 110,
              (b1["subtotal"], b1["dueAmount"]))
        check("bill line snapshots item cost (tea ₹8)",
              next(i for i in b1["items"] if i["name"] == "Tea")["costAmount"] == 24)
        r = c.get(f"/api/clubs/{CID}/menu-items", headers=H(OT))
        tea_now = next(i for i in r.json() if i["id"] == tea["id"])
        check("sale decrements stock (50→47)", tea_now["stockQty"] == 47, tea_now["stockQty"])
        r = c.get(f"/api/clubs/{CID}/members", headers=H(OT))
        check("unpaid member bill adds due",
              next(m for m in r.json() if m["name"] == "Honey")["dueAmount"] == 110)
        r = c.post(f"/api/clubs/{CID}/item-bills/{b1['id']}/mark-paid",
                   json={"amount": 110, "mode": "upi"}, headers=H(OT))
        check("mark paid clears bill due", r.json()["dueAmount"] == 0 and r.json()["status"] == "paid")
        r = c.get(f"/api/clubs/{CID}/members", headers=H(OT))
        check("mark paid clears member due",
              next(m for m in r.json() if m["name"] == "Honey")["dueAmount"] == 0)

        r = c.post(f"/api/clubs/{CID}/item-bills", json={
            "customerName": "Honey", "memberId": honey["id"],
            "items": [{"itemId": tea["id"], "qty": 2}], "paymentMode": "due"}, headers=H(OT))
        b2 = r.json()
        r = c.delete(f"/api/clubs/{CID}/item-bills/{b2['id']}", headers=H(OT))
        check("item bill deleted", r.status_code == 200)
        r = c.get(f"/api/clubs/{CID}/members", headers=H(OT))
        check("delete reverses member due",
              next(m for m in r.json() if m["name"] == "Honey")["dueAmount"] == 0)
        r = c.get(f"/api/clubs/{CID}/menu-items", headers=H(OT))
        check("delete restores stock (45→47)",
              next(i for i in r.json() if i["id"] == tea["id"])["stockQty"] == 47)

        # ---------------- monthly report ----------------
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        r = c.get(f"/api/clubs/{CID}/reports/monthly?month={month}", headers=H(OT))
        rep = r.json()
        st = rep["sourceTotals"]
        check("report memberships ₹900 (500+100+300)", st["memberships"] == 900, st)
        check("report frames ₹237 (57+180)", st["frames"] == 237)
        check("report items ₹110 (late payment month)", st["items"] == 110)
        check("report due collections ₹207 (17+190)", st["dueCollections"] == 207)
        check("report total ₹1454", rep["totalEarnings"] == 1454, rep["totalEarnings"])
        check("report counts", rep["counts"]["memberships"] == 3 and rep["counts"]["frames"] == 2)
        check("report has daily + rows", len(rep["daily"]) >= 1 and len(rep["rows"]) >= 7)

        # ---------------- expenses & restock ----------------
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        r = c.post(f"/api/clubs/{CID}/expenses", json={
            "title": "Rent", "category": "rent", "amount": 15000, "date": f"{month}-01"}, headers=H(OT))
        check("expense created (201)", r.status_code == 201 and r.json()["amount"] == 15000, r.status_code)
        e1 = r.json()
        r = c.post(f"/api/clubs/{CID}/expenses", json={
            "title": "No date check", "amount": 50, "date": "2024-02-31"}, headers=H(OT))
        check("invalid expense date rejected (400)", r.status_code == 400, r.status_code)
        r = c.post(f"/api/clubs/{CID}/expenses", json={
            "title": "Chalk & tips", "category": "maintenance", "amount": 400, "date": today}, headers=H(OT))
        e2 = r.json()

        r = c.post(f"/api/clubs/{CID}/menu-items/{tea['id']}/restock", json={
            "qty": 10, "unitCost": 8}, headers=H(OT))
        check("restock returns item + expense",
              r.status_code == 201 and r.json()["item"]["stockQty"] == 57, r.status_code)
        check("restock expense recorded ₹80", r.json()["expense"]["amount"] == 80)

        r = c.get(f"/api/clubs/{CID}/expenses?month={month}", headers=H(OT))
        check("expenses list has 3 rows", len(r.json()) == 3, len(r.json()))
        r = c.delete(f"/api/clubs/{CID}/expenses/{e2['id']}", headers=H(OT))
        r2 = c.get(f"/api/clubs/{CID}/expenses?month={month}", headers=H(OT))
        check("expense deleted", r.status_code == 200
              and e2["id"] not in [e["id"] for e in r2.json()])
        r = c.delete(f"/api/clubs/{CID}/expenses/{e1['id']}", headers=H(OT))
        check("second delete ok — recreated below", r.status_code == 200)

        # recreate for the finance math below: rent 15000 + chalk 400 + restock 80 = 15480
        r = c.post(f"/api/clubs/{CID}/expenses", json={
            "title": "Rent", "category": "rent", "amount": 15000, "date": f"{month}-01"}, headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/expenses", json={
            "title": "Chalk & tips", "category": "maintenance", "amount": 400, "date": today}, headers=H(OT))

        # ---------------- finance report ----------------
        r = c.get(f"/api/clubs/{CID}/reports/finance?month={month}", headers=H(OT))
        check("finance report loads", r.status_code == 200, r.status_code)
        fin = r.json()
        check("finance income == monthly total ₹1454", fin["income"]["total"] == 1454, fin["income"]["total"])
        check("finance expenses ₹15480 (15000+400+80)", fin["expenses"]["total"] == 15480,
              fin["expenses"]["total"])
        check("finance net profit = income - expenses",
              fin["pnl"]["netProfit"] == round(1454 - 15480, 2), fin["pnl"]["netProfit"])
        check("finance expense categories", {b["category"] for b in fin["expenses"]["byCategory"]}
              == {"rent", "maintenance", "stock"}, fin["expenses"]["byCategory"])
        s_tea = next(i for i in fin["stock"]["items"] if i["name"] == "Tea")
        check("stock: tea sold 3 pcs revenue ₹60 (deleted bill excluded)",
              s_tea["qtySold"] == 3 and s_tea["revenue"] == 60, s_tea)
        check("stock: tea profit ₹36 (60 - 3×8)", s_tea["profit"] == 36, s_tea)
        s_sand = next(i for i in fin["stock"]["items"] if i["name"] == "Sandwich")
        check("stock: sandwich profit ₹20 (50-30)", s_sand["profit"] == 20, s_sand)
        bs = fin["balanceSheet"]
        r = c.get(f"/api/clubs/{CID}/menu-items", headers=H(OT))
        tea_left = next(i for i in r.json() if i["id"] == tea["id"])["stockQty"]
        sand_left = next(i for i in r.json() if i["id"] == sand["id"])["stockQty"]
        check("balance sheet inventory = Σ qty×cost",
              bs["assets"]["inventory"] == round(tea_left * 8 + sand_left * 30, 2),
              (bs["assets"]["inventory"], tea_left, sand_left))
        check("balance sheet keys present",
              set(bs["assets"]) == {"receivables", "inventory"}
              and set(bs["liabilities"]) == {"memberWallets"}
              and "netPosition" in bs)
        check("finance daily sheet rows have running balance",
              len(fin["daily"]) >= 1 and all("balance" in d for d in fin["daily"]))
        r = c.get(f"/api/clubs/{CID}/reports/finance?month=24-08", headers=H(OT))
        check("finance bad month rejected (400)", r.status_code == 400, r.status_code)

        # ---------------- live-session items (timer par chips) ----------------
        tbl = c.get(f"/api/clubs/{CID}/tables", headers=H(OT)).json()[0]
        r = c.post(f"/api/clubs/{CID}/sessions", json={
            "tableId": tbl["id"], "players": [{"label": "A1"}, {"label": "A2"}]}, headers=H(OT))
        sess = r.json()
        r = c.post(f"/api/clubs/{CID}/sessions/{sess['id']}/items", json={
            "items": [{"itemId": tea["id"], "qty": 2}]}, headers=H(OT))
        check("attach items to live session", r.status_code == 201
              and r.json()["itemsTotal"] == 40, r.status_code)
        r = c.get(f"/api/clubs/{CID}/menu-items", headers=H(OT))
        check("attach decrements stock now (57→55)",
              next(i for i in r.json() if i["id"] == tea["id"])["stockQty"] == 55)
        r = c.post(f"/api/clubs/{CID}/sessions/{sess['id']}/stop", headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/sessions/{sess['id']}/items", json={
            "items": [{"itemId": tea["id"], "qty": 1}]}, headers=H(OT))
        check("attach blocked after stop (400)", r.status_code == 400, r.status_code)
        r = c.post(f"/api/clubs/{CID}/sessions/{sess['id']}/confirm", json={
            "winnerPlayerIds": [sess["players"][0]["id"]],
            "items": [{"itemId": tea["id"], "qty": 1}]}, headers=H(OT))
        check("confirm merges attached + ad-hoc items",
              r.status_code == 201 and r.json()["itemsAmount"] == 60, r.status_code)
        att = next(i for i in r.json()["items"] if i["name"] == "Tea" and i["qty"] == 2)
        check("attached lines kept in frame", att and att["amount"] == 40, att)

        s2 = c.post(f"/api/clubs/{CID}/sessions", json={
            "tableId": tbl["id"], "players": [{"label": "B1"}, {"label": "B2"}]}, headers=H(OT)).json()
        c.post(f"/api/clubs/{CID}/sessions/{s2['id']}/items", json={
            "items": [{"itemId": tea["id"], "qty": 3}]}, headers=H(OT))
        r = c.get(f"/api/clubs/{CID}/menu-items", headers=H(OT))
        tea_before = next(i for i in r.json() if i["id"] == tea["id"])["stockQty"]
        r = c.delete(f"/api/clubs/{CID}/sessions/{s2['id']}", headers=H(OT))
        r = c.get(f"/api/clubs/{CID}/menu-items", headers=H(OT))
        check("session cancel restores attached stock",
              next(i for i in r.json() if i["id"] == tea["id"])["stockQty"] == tea_before + 3)

        # ---------------- tournaments ----------------
        r = c.post(f"/api/clubs/{CID}/tournaments", json={
            "name": "Friday Snooker Open", "game": "snooker", "date": f"{month}-06",
            "entryFee": 100, "prize1": 500, "prize2": 200, "maxPlayers": 8,
            "tableRate": 60}, headers=H(OT))
        check("tournament created", r.status_code == 201 and r.json()["status"] == "upcoming"
              and r.json()["tableRate"] == 60, r.status_code)
        tour = r.json()
        for name, ph in [("Abhay", "9000000001"), ("Alam", None), ("Ritik", None), ("Vinni", None)]:
            r = c.post(f"/api/clubs/{CID}/tournaments/{tour['id']}/participants",
                       json={"name": name, "phone": ph, "paidEntry": True, "mode": "cash"},
                       headers=H(OT))
        tour = r.json()
        check("4 players joined, entry collected ₹400", tour["playerCount"] == 4
              and tour["collected"] == 400, tour["collected"])
        check("player phone saved",
              tour["participants"][0]["phone"] == "9000000001", tour["participants"][0])
        r = c.post(f"/api/clubs/{CID}/tournaments/{tour['id']}/start", headers=H(OT))
        tour = r.json()
        sf = tour["matches"]
        check("bracket starts with semi-finals (4 players)",
              tour["status"] == "running" and len(sf) == 2 and sf[0]["label"] == "Semi-Final",
              (tour["status"], len(sf)))
        r = c.post(f"/api/clubs/{CID}/tournaments/{tour['id']}/participants",
                   json={"name": "Too Late"}, headers=H(OT))
        check("entries closed after start (400)", r.status_code == 400, r.status_code)
        free_table = next(t for t in c.get(f"/api/clubs/{CID}/tables", headers=H(OT)).json()
                          if all(s["tableId"] != t["id"] for s in
                                 c.get(f"/api/clubs/{CID}/sessions", headers=H(OT)).json()))
        r = c.post(f"/api/clubs/{CID}/tournaments/{tour['id']}/matches/{sf[0]['id']}/play",
                   json={"tableId": free_table["id"]}, headers=H(OT))
        check("SF1 on table, timer live", r.status_code == 200
              and r.json()["matches"][0]["status"] == "table_live", r.status_code)
        r = c.post(f"/api/clubs/{CID}/tournaments/{tour['id']}/matches/{sf[1]['id']}/play",
                   json={"tableId": free_table["id"]}, headers=H(OT))
        check("same table blocked while live (400)", r.status_code == 400, r.status_code)
        r = c.post(f"/api/clubs/{CID}/tournaments/{tour['id']}/matches/{sf[0]['id']}/result",
                   json={"winner": "1", "score1": 2, "score2": 1}, headers=H(OT))
        tour = r.json()
        sf1 = tour["matches"][0]
        check("SF1 result recorded, no final yet", len(tour["matches"]) == 2, len(tour["matches"]))
        check("SF1 table charge from tournament rate (₹60/hr → ₹1 × 1m)",
              sf1["tableAmount"] == 1 and sf1["minutes"] == 1, sf1)
        check("SF1 loser marked", sf1["loserPid"] == sf1["p2"]["pid"])
        r = c.post(f"/api/clubs/{CID}/tournaments/{tour['id']}/matches/{sf[1]['id']}/result",
                   json={"winner": "2", "score1": 0, "score2": 2}, headers=H(OT))
        tour = r.json()
        check("final auto-created after both SFs", len(tour["matches"]) == 3
              and tour["matches"][2]["label"] == "Final")
        final = tour["matches"][2]
        r = c.post(f"/api/clubs/{CID}/tournaments/{tour['id']}/matches/{final['id']}/result",
                   json={"winner": "1", "score1": 3, "score2": 2}, headers=H(OT))
        tour = r.json()
        check("tournament completed with champion", tour["status"] == "completed"
              and tour["winnerName"] == final["p1"]["name"], tour["winnerName"])
        check("tournament tableCharges total ₹1 (only SF1 was timed)",
              tour["tableCharges"] == 1, tour["tableCharges"])
        r = c.get(f"/api/clubs/{CID}/expenses?month={month}", headers=H(OT))
        texp = [e for e in r.json() if e["category"] == "tournament"]
        check("prize payouts recorded as expenses (500+200)",
              {e["amount"] for e in texp} == {500.0, 200.0}, texp)
        rep = c.get(f"/api/clubs/{CID}/reports/monthly?month={month}", headers=H(OT)).json()
        check("monthly report has tournament income ₹400", rep["sourceTotals"]["tournaments"] == 400,
              rep["sourceTotals"])
        fin = c.get(f"/api/clubs/{CID}/reports/finance?month={month}", headers=H(OT)).json()
        check("finance income includes tournaments", fin["income"]["tournaments"] == 400)
        check("finance expenses include prize ₹700",
              fin["expenses"]["total"] >= 15480 + 700, fin["expenses"]["total"])
        r = c.delete(f"/api/clubs/{CID}/tournaments/{tour['id']}", headers=H(OT))
        check("completed tournament deleted", r.status_code == 200, r.status_code)

        # ---------------- stats & logs ----------------
        r = c.get(f"/api/clubs/{CID}/stats", headers=H(OT))
        stats = r.json()
        check("stats totalDue zero at end", stats["totalDue"] == 0, stats["totalDue"])
        check("stats todayEarnings ₹1934 (1454 + session ₹80 + entries ₹400)",
              stats["todayEarnings"] == 1934, stats["todayEarnings"])

        # ---------------- day-close report ----------------
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        r = c.get(f"/api/clubs/{CID}/reports/day-close?date={today}", headers=H(ST))
        check("staff + day-close -> 403", r.status_code == 403, r.status_code)
        r = c.get(f"/api/clubs/{CID}/reports/day-close?date={today}", headers=H(OT))
        check("day-close -> 200", r.status_code == 200, r.status_code)
        dc = r.json()
        stats_now = c.get(f"/api/clubs/{CID}/stats", headers=H(OT)).json()
        check("day-close collected == stats.todayEarnings", dc["collected"] == stats_now["todayEarnings"], dc["collected"])
        check("day-close modes sum to collected", abs(sum(dc["byMode"].values()) - dc["collected"]) < 0.01)
        check("day-close net == collected - expenses", abs(dc["net"] - (dc["collected"] - dc["expenses"]["total"])) < 0.01)
        r = c.get(f"/api/clubs/{CID}/reports/day-close?date=2026-13-40", headers=H(OT))
        check("day-close bad date -> 400", r.status_code == 400, r.status_code)

        # ---------------- reorder level per item ----------------
        r = c.post(f"/api/clubs/{CID}/menu-items", json={
            "name": "Test Chai", "category": "Cafe", "price": 20, "costPrice": 8,
            "stockQty": 6, "reorderLevel": 6}, headers=H(OT))
        check("menu item stores reorderLevel", r.status_code == 201 and r.json()["reorderLevel"] == 6)
        r = c.get(f"/api/clubs/{CID}/menu-items", headers=H(OT))
        check("reorderLevel persists in list",
              any(i.get("reorderLevel", 5) == 6 for i in r.json()))

        # ---------------- peak pricing + session quick actions ----------------
        hr = datetime.now().hour
        r = c.post(f"/api/clubs/{CID}/tables", json={
            "name": "Peak Table", "hourlyRate": 100, "minCharge": 10,
            "peakHourlyRate": 200, "peakStartHour": hr, "peakEndHour": (hr + 1) % 24}, headers=H(OT))
        check("peak table created", r.status_code == 201, r.status_code)
        pt = r.json()
        guests = [{"slot": "P1", "label": "Alpha", "type": "guest"}, {"slot": "P2", "label": "Beta", "type": "guest"}]
        r = c.post(f"/api/clubs/{CID}/sessions", json={"tableId": pt["id"], "players": guests}, headers=H(OT))
        check("session uses peak rate inside window",
              r.status_code == 201 and r.json()["hourlyRate"] == 200 and r.json()["peak"] is True,
              r.json().get("hourlyRate"))
        sess = r.json()
        r = c.post(f"/api/clubs/{CID}/sessions/{sess['id']}/advance", json={"amount": 50}, headers=H(OT))
        check("mid-session advance added", r.status_code == 200 and r.json()["advancePaid"] == 50)
        r = c.patch(f"/api/clubs/{CID}/sessions/{sess['id']}", json={"notes": "VIP table"}, headers=H(OT))
        check("live-session note updated", r.status_code == 200 and r.json()["notes"] == "VIP table")
        data2 = c.get(f"/api/clubs/{CID}/data", headers=H(OT)).json()
        busy_ids = {s["tableId"] for s in data2["sessions"]}
        free_tbl = next(t for t in data2["tables"]
                        if t["id"] not in busy_ids and t.get("active", True))
        r = c.post(f"/api/clubs/{CID}/sessions/{sess['id']}/move",
                   json={"tableId": free_tbl["id"]}, headers=H(OT))
        check("session moved + rate re-resolved",
              r.status_code == 200 and r.json()["tableId"] == free_tbl["id"]
              and r.json()["hourlyRate"] == free_tbl["rate"]["hourlyRate"] and r.json()["peak"] is False,
              r.json())
        r = c.post(f"/api/clubs/{CID}/sessions/{sess['id']}/stop", headers=H(OT))
        r = c.delete(f"/api/clubs/{CID}/sessions/{sess['id']}", headers=H(OT))
        check("moved session cleaned up", r.status_code == 200)

        # advance flows into the final bill + its own ledger entry
        r = c.post(f"/api/clubs/{CID}/tables", json={
            "name": "Advance Table", "hourlyRate": 60, "minCharge": 10}, headers=H(OT))
        adv_tbl = r.json()
        r = c.post(f"/api/clubs/{CID}/sessions", json={"tableId": adv_tbl["id"], "players": guests}, headers=H(OT))
        adv_sess = r.json()
        r = c.post(f"/api/clubs/{CID}/sessions/{adv_sess['id']}/advance",
                   json={"amount": 5, "mode": "cash"}, headers=H(OT))
        check("advance books a ledger entry upfront",
              r.status_code == 200 and r.json()["advancePaid"] == 5)
        logs_adv = c.get(f"/api/clubs/{CID}/logs?limit=200", headers=H(OT)).json()
        check("advance appears in PAYMENT log",
              any(l.get("tag") == "PAYMENT" and "Advance received" in l.get("message", "")
                  and l.get("amount") == 5 for l in logs_adv))
        c.post(f"/api/clubs/{CID}/sessions/{adv_sess['id']}/stop", headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/sessions/{adv_sess['id']}/confirm",
                   json={"winnerPlayerIds": []}, headers=H(OT))
        check("invalid confirm -> 400 (no winner)", r.status_code == 400, r.status_code)
        r = c.post(f"/api/clubs/{CID}/sessions/{adv_sess['id']}/confirm",
                   json={"winnerPlayerIds": [adv_sess["players"][0]["id"]]},
                   headers=H(OT))
        check("confirm applies advance to the bill",
              r.status_code == 201 and r.json()["advancePaid"] == 5
              and r.json()["paidAmount"] == 10 and r.json()["dueAmount"] == 0
              and r.json()["status"] == "paid", r.status_code)
        check("failed confirm left session un-bricked", r.status_code == 201, r.status_code)

        # decimal-exact table billing: 280/hr × 1 min = 4.67 (not 5)
        r = c.post(f"/api/clubs/{CID}/tables", json={
            "name": "Decimal Table", "hourlyRate": 280, "minCharge": 1}, headers=H(OT))
        dec_tbl = r.json()
        r = c.post(f"/api/clubs/{CID}/sessions", json={"tableId": dec_tbl["id"], "players": guests}, headers=H(OT))
        dec_sess = r.json()
        c.post(f"/api/clubs/{CID}/sessions/{dec_sess['id']}/stop", headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/sessions/{dec_sess['id']}/confirm",
                   json={"winnerPlayerIds": [dec_sess["players"][0]["id"]]},
                   headers=H(OT))
        check("₹280/hr × 1m bills ₹4.67 (2-dp exact)",
              r.status_code == 201 and r.json()["tableAmount"] == 4.67
              and r.json()["totalAmount"] == 4.67 and r.json()["paidAmount"] == 4.67,
              r.json().get("tableAmount"))

        # ---------------- table utilisation ----------------
        mm2 = today[:7]
        r = c.get(f"/api/clubs/{CID}/reports/utilisation?month={mm2}", headers=H(ST))
        check("staff + utilisation -> 403", r.status_code == 403, r.status_code)
        r = c.get(f"/api/clubs/{CID}/reports/utilisation?month={mm2}", headers=H(OT))
        check("utilisation -> 200", r.status_code == 200, r.status_code)
        ut = r.json()
        check("utilisation 24-hour histogram", len(ut["hours"]) == 24)
        check("utilisation tables aggregated", len(ut["tables"]) >= 1 and ut["totalMinutes"] > 0)
        check("utilisation peak hour detected", ut["peakHour"] is not None)

        # ---------------- league format (round-robin) ----------------
        r = c.post(f"/api/clubs/{CID}/tournaments", json={
            "name": "Sunday League", "game": "snooker", "entryFee": 50,
            "prize1": 300, "prize2": 100, "format": "league", "maxPlayers": 8}, headers=H(OT))
        check("league created with format", r.status_code == 201 and r.json()["format"] == "league")
        lg = r.json()
        for nm, ph in (("Ajay", "9100000001"), ("Bunty", "9100000002"), ("Chotu", "9100000003")):
            c.post(f"/api/clubs/{CID}/tournaments/{lg['id']}/participants",
                   json={"name": nm, "phone": ph}, headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/tournaments/{lg['id']}/start", json={}, headers=H(OT))
        lg = r.json()
        check("league started with round-robin fixtures",
              lg["status"] == "running" and len(lg["matches"]) == 6, len(lg["matches"]))
        check("odd roster gets ghost byes",
              sum(1 for m in lg["matches"] if m["status"] == "bye") == 3)
        pairs = {frozenset([m["p1"]["name"], m["p2"]["name"]]) for m in lg["matches"] if m["status"] == "pending"}
        check("every pair meets exactly once", pairs == {frozenset(x) for x in (("Ajay", "Bunty"), ("Ajay", "Chotu"), ("Bunty", "Chotu"))}, pairs)
        outcomes = {"Ajay": [("Bunty", 2, 1), ("Chotu", 2, 0)], "Bunty": [("Chotu", 2, 1)]}
        for winner_name, games in outcomes.items():
            for loser_name, s1, s2 in games:
                m = next(m for m in lg["matches"] if m["status"] == "pending"
                         and {m["p1"]["name"], m["p2"]["name"]} == {winner_name, loser_name})
                w = "1" if m["p1"]["name"] == winner_name else "2"
                sc1, sc2 = (s1, s2) if w == "1" else (s2, s1)
                r = c.post(f"/api/clubs/{CID}/tournaments/{lg['id']}/matches/{m['id']}/result",
                           json={"winner": w, "score1": sc1, "score2": sc2}, headers=H(OT))
                lg = r.json()
        check("league auto-completes when fixtures done", lg["status"] == "completed")
        check("league champion = standings topper",
              lg["winnerName"] == "Ajay" and lg["runnerUpName"] == "Bunty", lg.get("winnerName"))
        top = (lg.get("standings") or [])[0]
        check("standings points (2 wins = 6 pts)", top["name"] == "Ajay" and top["points"] == 6, top)
        r = c.get(f"/api/clubs/{CID}/expenses?month={mm2}", headers=H(OT))
        check("league prizes auto-expensed",
              any("Sunday League" in e["title"] and e["amount"] in (300.0, 100.0) for e in r.json()))
        r = c.delete(f"/api/clubs/{CID}/tournaments/{lg['id']}", headers=H(OT))
        check("league deleted", r.status_code == 200)
        r = c.get(f"/api/clubs/{CID}/logs?memberId={honey['id']}", headers=H(OT))
        check("member-scoped logs", all(l["memberId"] == honey["id"] for l in r.json()))

        # ---------------- gloves: assign → charge / return → free ----------------
        r = c.post(f"/api/clubs/{CID}/tables", json={
            "name": "Glove Table", "hourlyRate": 120, "glovePrice": 30}, headers=H(OT))
        check("table with glove price created",
              r.status_code == 201 and r.json()["rate"]["glovePrice"] == 30, r.status_code)
        gt = r.json()
        r = c.post(f"/api/clubs/{CID}/sessions", json={
            "tableId": gt["id"], "gloveSeatIndexes": [0],
            "players": [
                {"label": "Glove Girl", "type": "guest"},
                {"label": "Glove Boy", "type": "guest"},
            ]}, headers=H(OT))
        g_sess = r.json()
        check("glove stamped from table price at start",
              len(g_sess["gloves"]) == 1 and g_sess["gloves"][0]["price"] == 30
              and g_sess["gloves"][0]["returned"] is False,
              g_sess.get("gloves"))
        r = c.post(f"/api/clubs/{CID}/sessions/{g_sess['id']}/gloves/return",
                   json={"playerId": "nope", "returned": True}, headers=H(OT))
        check("glove toggle unknown player -> 404", r.status_code == 404, r.status_code)
        glove_pid1 = g_sess["gloves"][0]["playerId"]
        r = c.post(f"/api/clubs/{CID}/sessions/{g_sess['id']}/gloves/return",
                   json={"playerId": glove_pid1, "returned": True}, headers=H(OT))
        check("glove marked returned (unbilled)", r.status_code == 200 and r.json()["gloves"][0]["returned"] is True)
        r = c.post(f"/api/clubs/{CID}/sessions/{g_sess['id']}/gloves/return",
                   json={"playerId": glove_pid1, "returned": True}, headers=H(OT))
        check("repeat toggle idempotent", r.status_code == 200 and r.json()["gloves"][0]["returned"] is True)
        # member takes the glove back out before billing → charge applies again
        r = c.post(f"/api/clubs/{CID}/sessions/{g_sess['id']}/gloves/return",
                   json={"playerId": glove_pid1, "returned": False}, headers=H(OT))
        check("glove back out again", r.status_code == 200 and r.json()["gloves"][0]["returned"] is False)
        backdate_session(g_sess["id"], 10)  # 10m @ ₹120/h = ₹20 table
        c.post(f"/api/clubs/{CID}/sessions/{g_sess['id']}/stop", headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/sessions/{g_sess['id']}/confirm", json={
            "winnerPlayerIds": [next(p for p in g_sess["players"] if p["memberId"] is None)["id"]]},
            headers=H(OT))
        gf = r.json()
        check("unreturned glove charged +₹30", gf.get("gloveCharges") == 30, gf.get("gloveCharges"))
        check("glove joins frame money (20 + 30)", gf["frameAmount"] == 50,
              {k: gf.get(k) for k in ("tableAmount", "durationMinutes", "hourlyRate", "itemsAmount", "discount", "membershipDiscount", "passTableCredit", "frameAmount")})
        check("gloves recorded on the frame doc",
              len(gf.get("gloves") or []) == 1 and gf["gloves"][0]["returned"] is False)

        # returned glove → no charge, but stays on the record
        r = c.post(f"/api/clubs/{CID}/sessions", json={
            "tableId": gt["id"], "gloveSeatIndexes": [1],
            "players": [
                {"label": "Guest X", "type": "guest"},
                {"label": "Guest Y", "type": "guest"},
            ]}, headers=H(OT))
        g2 = r.json()
        glove_pid = g2["players"][1]["id"]
        r = c.post(f"/api/clubs/{CID}/sessions/{g2['id']}/gloves/return",
                   json={"playerId": glove_pid, "returned": True}, headers=H(OT))
        check("second session glove returned", r.status_code == 200 and r.json()["gloves"][0]["returned"] is True)
        backdate_session(g2["id"], 10)
        c.post(f"/api/clubs/{CID}/sessions/{g2['id']}/stop", headers=H(OT))
        r = c.post(f"/api/clubs/{CID}/sessions/{g2['id']}/confirm", json={
            "winnerPlayerIds": [g2["players"][0]["id"]]}, headers=H(OT))
        gf2 = r.json()
        check("returned glove not charged", gf2.get("gloveCharges") == 0 and gf2["frameAmount"] == 20,
              gf2.get("frameAmount"))
        check("returned glove preserved on frame",
              len(gf2.get("gloves") or []) == 1 and gf2["gloves"][0]["returned"] is True)
        r = c.get(f"/api/clubs/{CID}/logs", headers=H(OT))
        check("glove charge visible in logs",
              any("Gloves not returned +₹30" in l["message"] for l in r.json()))
        check("glove return visible in logs",
              any("Glove returned" in l["message"] for l in r.json()))
        r = c.delete(f"/api/clubs/{CID}/tables/{gt['id']}", headers=H(OT))
        check("glove table cleaned up", r.status_code == 200, r.status_code)

        # ------------- profile (phone/location) + email engine -------------
        r = c.patch("/api/auth/me", json={"phone": "9111122233", "location": "Jaipur, Rajasthan"}, headers=H(OT))
        check("profile phone+location saved",
              r.status_code == 200 and r.json().get("phone") == "9111122233" and r.json().get("location") == "Jaipur, Rajasthan")
        r = c.get("/api/auth/me", headers=H(OT))
        check("profile persists on /auth/me", r.json().get("phone") == "9111122233")

        r = c.post(f"/api/clubs/{CID}/plans", json={
            "name": "Mail Pass", "type": "pass", "amount": 100, "value": 2,
            "durationDays": 10}, headers=H(OT))
        mplan = r.json()
        r = c.post(f"/api/clubs/{CID}/members", json={
            "name": "Mail Test", "email": "mailtest@example.dev", "phone": "9000000000"}, headers=H(OT))
        mtest = r.json()
        r = c.patch(f"/api/clubs/{CID}/members/{mtest['id']}", json={"planId": mplan["id"]}, headers=H(OT))
        check("plan sold to emailed member", r.status_code == 200, r.status_code)

        r = c.get("/api/master/mailouts", headers=H(MT))
        mails = r.json()
        check("plan_sold mail recorded",
              any(m["kind"] == "plan_sold" and m["to"] == "mailtest@example.dev" for m in mails))
        check("subscription welcome mail recorded",
              any(m["kind"] == "subscription" for m in mails))
        r = c.get("/api/master/mailouts", headers=H(OT))
        check("mailouts forbidden for owner -> 403", r.status_code == 403, r.status_code)

        # player-card notify button
        r = c.post(f"/api/clubs/{CID}/members/{mtest['id']}/notify", json={}, headers=H(OT))
        check("balance notify sent", r.status_code == 200 and r.json()["email"] == "mailtest@example.dev")
        r = c.get("/api/master/mailouts", headers=H(MT))
        check("balance_notify mail recorded", any(m["kind"] == "balance_notify" for m in r.json()))
        r = c.post(f"/api/clubs/{CID}/members/{abhay['id']}/notify", json={}, headers=H(OT))
        check("notify without email -> 400 readable", r.status_code == 400 and "No email" in r.text)

        # expiry sweep: force-expire the plan, load club data, mail goes home once
        import asyncio as _asyncio
        _asyncio.run(FAKE.members.update_one(
            {"id": mtest["id"]}, {"$set": {"planExpiresAt": "2020-01-01T00:00:00Z"}}))
        c.get(f"/api/clubs/{CID}/data", headers=H(OT))
        r = c.get("/api/master/mailouts", headers=H(MT))
        expired_mails = [m for m in r.json() if m["kind"] == "plan_expired" and m.get("memberId") == mtest["id"]]
        check("expiry mail auto-recorded", len(expired_mails) == 1, len(expired_mails))
        c.get(f"/api/clubs/{CID}/data", headers=H(OT))
        r = c.get("/api/master/mailouts", headers=H(MT))
        expired_mails2 = [m for m in r.json() if m["kind"] == "plan_expired" and m.get("memberId") == mtest["id"]]
        check("expiry mail not duplicated", len(expired_mails2) == 1, len(expired_mails2))

        # planExpiresAt PATCH: admin override/extension — normalized + mailer re-arms
        r = c.patch(f"/api/clubs/{CID}/members/{mtest['id']}",
                    json={"planExpiresAt": "2099-01-15"}, headers=H(OT))
        check("member planExpiresAt patchable (extension)", r.status_code == 200
              and str(r.json().get("planExpiresAt") or "").startswith("2099-01-15"), r.status_code)
        r = c.patch(f"/api/clubs/{CID}/members/{mtest['id']}",
                    json={"planExpiresAt": "not-a-date"}, headers=H(OT))
        check("member planExpiresAt bad date -> 400 readable", r.status_code == 400 and "ISO date" in r.text)
        r = c.patch(f"/api/clubs/{CID}/members/{mtest['id']}",
                    json={"planExpiresAt": "2020-02-01"}, headers=H(OT))
        c.get(f"/api/clubs/{CID}/data", headers=H(OT))
        r = c.get("/api/master/mailouts", headers=H(MT))
        expired_mails3 = [m for m in r.json() if m["kind"] == "plan_expired" and m.get("memberId") == mtest["id"]]
        check("expiry mail re-arms after admin override", len(expired_mails3) == 2, len(expired_mails3))

        # ---------------- platform support contact (Rowdy Care human tab) ----------------
        r = c.get("/api/platform/support", headers=H(OT))
        check("platform support readable for owner", r.status_code == 200 and r.json()["email"], r.status_code)
        r = c.patch("/api/platform/support",
                    json={"email": "abhay@rowdys.dev", "phone": "+91 98290-12345"}, headers=H(MT))
        check("master saves support contact", r.status_code == 200
              and r.json()["email"] == "abhay@rowdys.dev"
              and r.json()["phone"] == "+919829012345", f"{r.status_code} {r.text}")
        r = c.get("/api/platform/support", headers=H(OT))
        check("support contact reflects in owner read", r.status_code == 200
              and r.json()["phone"] == "+919829012345")
        r = c.patch("/api/platform/support", json={"email": "x@y.z"}, headers=H(OT))
        check("support contact patch forbidden for owner -> 403", r.status_code == 403, r.status_code)
        r = c.patch("/api/platform/support", json={"email": "not-an-email"}, headers=H(MT))
        check("support contact bad email -> 400 readable", r.status_code == 400 and "email" in r.text.lower(), r.status_code)

        # master subscription-status mail (owner trial → active earlier in this run)
        check("subscription status mails for owner recorded",
              any(m["kind"] == "subscription" and m.get("to") == "owner@example.dev" for m in mails),
              "none")

        # ---------------- master overview ----------------
        r = c.get("/api/master/overview", headers=H(MT))
        check("master overview stats", r.json()["stats"]["totalClubs"] == 1)
        r = c.get("/api/master/overview", headers=H(OT))
        check("master routes forbidden for owner -> 403", r.status_code == 403)

        # 400 validation clarity
        r = c.post(f"/api/clubs/{CID}/menu-items", json={"price": -5}, headers=H(OT))
        check("validation error -> 400 readable", r.status_code == 400 and "detail" in r.json())

    ok = sum(RESULTS)
    print(f"\n===== {ok}/{len(RESULTS)} checks passed =====")
    return ok == len(RESULTS)


if __name__ == "__main__":
    sys.exit(0 if run() else 1)
