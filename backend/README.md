# Rowdy's Den — Club Billing API (Backend)

Production-style FastAPI + MongoDB backend for **Rowdy's Den – Club Billing**: a
multi-club SaaS for billiards / pool / snooker clubs. It is the single
authoritative backend for the React website and the Flutter app — all money
math is computed and persisted here; clients only show estimates.

## Features

- **Google Sign-In** — Google ID-token verified server-side against
  `GOOGLE_CLIENT_ID`, verified-email enforced, user upsert, signed JWT session
  (`HS256`, issuer + expiry). Development-only email login behind
  `AUTH_DEV_MODE=true`. Optional fully local `AUTH_DISABLED=true` mode that
  seeds the default Rowdy's Den club.
- **Roles & tenant isolation** — `owner` / `staff` / `master`. Every club API
  is scoped: non-master users touching another user's club get **403**;
  disabled users get **403**; master-only routes get **403** for everyone else.
- **SaaS subscriptions** — seller plan catalog (Master Admin CRUD), account
  subscription select (`trial` starts instantly, otherwise `pending` until
  Master activates), statuses `pending|trial|active|past_due|paused|expired|
  cancelled`. Only unexpired `trial`/`active` subscriptions may mutate billing
  data — everything else gets **402**. `maxClubs` enforced server-side.
- **Live table sessions** — start / stop / resume / confirm / cancel, solo &
  2v2 (Team A/B), per-player-count hourly rates, minimum charge, atomic
  `billingLock` so a session can never be billed twice.
- **Authoritative frame billing** — server-computed table amount
  (`max(minCharge, ceil(rate/60 × minutes))`), winner never pays, losing-side
  monthly/premium discount on table money, full-hourly-rate frame passes
  (capped, one frame, due-holders blocked), wallet-first auto settlement with
  due overflow, old-due-first external payments, manual discount, winner bonus,
  per-member settlements (`walletPart` / `duePart` / `cashPart`).
- **Winner correction** — reverses wallet/due/pass effects of the old
  settlement, re-computes premium/pass for the new paying side, re-bills,
  writes an ADMIN adjustment log.
- **Members & membership plans** — wallet / pass / monthly plans, auto member
  category, plan preview inputs (`planPaymentMode`), "already assigned"
  protection (never re-sold), `MembershipSale` ledger + PAYMENT log.
- **Counter item billing** — menu CRUD, item bills (cash/UPI/card/wallet/due/
  mixed), wallet+member-due effects, late `mark-paid` payments that land in the
  month money was actually received, delete-with-reversal.
- **Logs & revenue** — rich BILLING / PAYMENT / WARNING / ADMIN logs; live
  stats (Total Due, Today Earnings from the PAYMENT ledger, Due Limit);
  monthly revenue sheet (sources, counts, per-day totals, rows) for CSV export.
- **Master Admin panel API** — users (role/active/clubIds), account
  subscriptions (plan/status/expiry/notes/delete), seller plan catalog,
  platform stats + MRR, all clubs, legacy club-subscription compatibility route.

## Folder structure

```
backend/
  run.py                  # uvicorn entrypoint (python run.py)
  requirements.txt
  .env.example            # copy to .env — never commit a real .env
  tests/
    e2e_test.py           # 75-check end-to-end suite (in-memory Mongo)
  app/
    __init__.py
    main.py               # app factory, lifespan (indexes/seed), error handlers
    config.py             # pydantic-settings env config
    database.py           # Motor client + index creation
    models.py             # pydantic request models (camelCase API surface)
    utils.py              # uid, now_iso, calc_table_amount, money, discounts…
    services.py           # logs, membership sales, balances, stats
    auth.py               # Google verify, JWT, guards (user/master/tenant/402)
    billing.py            # authoritative billing engine + winner reversal
    routers/
      auth.py             # /api/auth/google, /api/auth/dev, /api/auth/me
      subscriptions.py    # plan catalog + account subscription select
      clubs.py            # clubs, settings, /data, /stats, /reports/monthly+day-close+utilisation
      tables.py           # table CRUD + toggle-active (+ peak/off-peak window fields)
      members.py          # member CRUD, plan sales, due payments
      plans.py            # club membership plan CRUD + toggle-active
      sessions.py         # start/stop/resume/confirm/cancel + advance/note/move
      frames_logs.py      # frame history, winner correction, logs
      items.py            # menu items + item bills + mark-paid
      master.py           # Master Admin panel routes
```

## Prerequisites

- Python 3.11+
- MongoDB 5+ running locally (`mongod`) or a MongoDB Atlas URI

## Setup

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate   # optional
pip install -r requirements.txt
cp .env.example .env     # fill values (see below)
python run.py            # serves http://0.0.0.0:8000  (docs at /docs)
```

Health check: `GET /api/health` → `{"ok": true, "service": "rowdys-den-api"}`

## Environment variables

| Variable | Purpose |
|---|---|
| `MONGODB_URI` / `MONGODB_DB` | Mongo connection + database name |
| `CORS_ORIGINS` | Comma-separated exact web origins (scheme, no trailing slash) |
| `HOST` / `PORT` | Uvicorn bind (local; serverless platforms may ignore) |
| `GOOGLE_CLIENT_ID` | Google OAuth **Web** Client ID used to verify ID tokens |
| `JWT_SECRET` | ≥32-byte random secret — `python -c "import secrets; print(secrets.token_urlsafe(64))"` |
| `JWT_EXPIRE_DAYS` | JWT lifetime (default 14) |
| `MASTER_ADMIN_EMAILS` | Comma-separated emails auto-promoted to `master` on sign-in |
| `AUTH_DEV_MODE` | Enables `POST /api/auth/dev` email login — **false in production** |
| `AUTH_DISABLED` | Fully local mode, no auth, seeds default club — **false in production** |
| `TRIAL_DAYS` | Default trial length reference for onboarding |
| `MAX_LOGO_BYTES` | Max accepted club-logo data-url length |

### Google OAuth setup

1. Google Cloud Console → APIs & Services → Credentials → **Create OAuth
   Client ID → Web application**.
2. Authorized JavaScript origins: your deployed web origins +
   `http://localhost:5173` (React) / `http://localhost:5400` (Flutter web).
3. Put the Client ID in `GOOGLE_CLIENT_ID` (backend), `VITE_GOOGLE_CLIENT_ID`
   (React) and `--dart-define=GOOGLE_SERVER_CLIENT_ID` (Flutter).
4. The backend verifies `aud == GOOGLE_CLIENT_ID` **and** `email_verified`
   before issuing its own JWT — never trust a client-side profile.

### Master admin & local dev login

- Any email in `MASTER_ADMIN_EMAILS` becomes `role=master` automatically at
  first sign-in (and is promoted on later sign-ins too).
- With `AUTH_DEV_MODE=true`, `POST /api/auth/dev {"email": "you@example.com"}`
  creates/signs-in an account without Google — used by the test suite and local
  development. Never enable in production.

## Authentication architecture

`POST /api/auth/google` verifies the Google credential → upserts the user →
returns `{ user, token }`. Clients store the JWT and send
`Authorization: Bearer <token>`; FastAPI dependencies decode it (401 on
missing/expired), load the user (403 disabled), enforce tenant access for
`{club_id}` (403), subscription state for mutations (402), and master role
(403). JWT payload: `sub`, `email`, `role`, `iat`, `exp`, `iss`. The secret
never leaves the backend environment.

## Subscription behavior

Onboarding (`GET /api/subscription-plans`, `POST /api/account/subscription/select`)
stays reachable even while club APIs are locked. Selecting a plan with
`trialDays > 0` starts a `trial` immediately; otherwise the subscription is
`pending` until Master Admin sets it `active`. Expiry is re-checked on every
mutation — set a subscription to `expired` and billing mutations return **402**
while GETs keep working. Master users bypass subscription checks.

## Billing rules (authoritative)

- `tableAmount = max(minCharge, ceil(hourlyRate/60 × max(1, ceil(elapsedMin))))`
- Winners never pay; a winner's wallet/premium/pass never affects the bill.
- Paying-side monthly member: `membershipDiscount = tableAmount × pct / 100`,
  member `tableDiscountPercent` falling back to club `monthlyTableDiscount`,
  max across losers.
- Frame pass (loser, no pending due, frames left, plan valid):
  `passCredit = min(hourlyRate, tableAmount − membershipDiscount)`, exactly 1
  frame consumed, skipped when credit is 0.
- `frameAmount = max(0, table + items + winnerBonus − manualDiscount
  − membershipDiscount − passCredit)`; `totalAmount = frameAmount + oldDue`.
- Settlement per loser: wallet first (automatic even when Cash was selected),
  then external payment (old due first, then frame), overflow → due.
- Winner change: reverse old `walletPart`/`duePart`/pass frames → recompute →
  charge the new paying side → ADMIN adjustment log.
- Item bills: backend re-prices lines from the menu; wallet member bills split
  wallet/remainder-due; `mark-paid` reduces stored member due and logs PAYMENT
  at payment time; delete restores wallet and reverses due.

## Monthly revenue report

`GET /api/clubs/{id}/reports/monthly?month=YYYY-MM` reads the PAYMENT ledger:
`frames` (frame payments), `items` (item-bill payments — late payments count
in the month received), `memberships` (plan sales in the sale month),
`dueCollections` (manual due payments), plus totals, counts, per-day
breakdown and transaction rows (CSV-ready on the client).

## Stock, expenses & finance report

- `menu_items` carry `price` (sell), `costPrice` (₹/piece) and `stockQty`.
  Selling decrements stock atomically (overselling → `400`); deleting an item
  bill restores stock; every bill line snapshots `costPrice`/`costAmount`.
- `POST /api/clubs/{id}/menu-items/{itemId}/restock` `{qty, unitCost}` — adds
  stock and auto-records an `expenses` entry (category `stock`).
- `GET/POST /api/clubs/{id}/expenses[?month=YYYY-MM]`,
  `DELETE /api/clubs/{id}/expenses/{expenseId}` — club expenses (rent,
  salary, electricity, maintenance, misc…), date-stamped.
- `GET /api/clubs/{id}/reports/finance?month=YYYY-MM` — full month-end
  hisaab: income (cash-basis PAYMENT ledger, same source as the monthly
  sheet), expenses by category, **P&L** (net profit = income − expenses),
  **stock sales & profit** per item (accrual, COGS from cost snapshots),
  **balance sheet** (assets = member dues + inventory value, liabilities =
  member wallet balances, net position) and a **daily cash sheet** with a
  running balance.

## Live-session items & tournaments

- `POST /api/clubs/{id}/sessions/{sessionId}/items` — attach priced items to a
  **running** session (stock moves immediately, cost snapshot now, billed into
  the frame at confirm; session cancel returns them to stock). Attach while
  stopped → `400` (add items on the final bill instead).
- Tournaments (knockout **or league**): `GET/POST/PATCH /api/clubs/{id}/tournaments`,
  `/participants` (add/edit name+phone/mark-paid/remove), `/start` (builds
  the bracket with byes — or, for `format:"league"`, circle-method round-robin
  fixtures with ghost byes + live points table where every decided match
  updates standings; all fixtures done ⇒ standings topper is auto-crowned),
  `/matches/{matchId}/play` (puts the match on a club
  table — live timer in the bracket; busy tables are rejected),
  `/matches/{matchId}/result` (winner auto-advances; the stopped timer prices
  the table via the tournament's own `tableRate` or the table's rate +
  min-charge — the **loser pays**, tracked per match and as
  `tableCharges` total; completing the final crowns the champion and books
  prize payouts as `tournament` expenses), `/cancel`, `DELETE`. Entry fees
  are PAYMENT-ledger income with refType `tournament` — a dedicated column in
  the monthly & finance reports.

## Day-close, utilisation, advances, peak pricing

- `GET /api/clubs/{id}/reports/day-close?date=YYYY-MM-DD` (staff → 403) —
  one-click counter closing: collections split by mode + source (PAYMENT
  ledger), expenses booked on the date, net in hand, top-5 counter items
  (qty/revenue/profit via cost snapshots), frames summary, live sessions and
  pending due across members. Bad date → 400.
- `GET /api/clubs/{id}/reports/utilisation?month=YYYY-MM` (staff → 403) —
  per-table frames/minutes/revenue, a full 24-hour start-hour histogram and
  the detected peak hour.
- Session quick actions: `POST /sessions/{id}/advance {amount, mode}` **writes
  a PAYMENT ledger entry immediately** (day-close accurate) and tags the
  session; at confirm the advance joins the cash pool so member-level dues
  stay consistent and the frame PAYMENT log records only the freshly-paid
  part (`advancePaid` on the frame). `PATCH /sessions/{id} {notes}`,
  `POST /sessions/{id}/move {tableId}` (target must be active + free; rate,
  peak flag and min-charge re-resolve; timer keeps the original start).
- **billingLock order**: validations (winner/loser resolve, member existence)
  run BEFORE the atomic lock — a 400 can never brick a session anymore; the
  doc at lock time is the billing source.
- Peak pricing: tables may carry `peakHourlyRate + peakStartHour/peakEndHour`
  (0–23, wrap-around windows cross midnight). Session start & move resolve
  via `resolve_hourly()` — peak overrides per-player rates and marks the
  session `peak: true` (denormalized at start, so later edits never rewrite
  history).
- Menu items accept `reorderLevel` (default 5) — the low-stock threshold for
  pills, insights and the alerts bell.

## Demo seed

With the API running locally, `python3 scripts/seed_demo.py` fills the club
with stock items, restock expenses, monthly expenses, members (incl. a wallet
plan sale), item bills, billed frames, due collections and two tournaments
(one completed) so every report screen has data.

## Dev DB persistence

Local dev runs on `MONGODB_URI=mongomock://demo` (no Mongo server needed).
The in-memory database is **snapshotted to `.devdata/snapshot.json` every
few seconds and restored on startup** — users, sessions (JWT logins keep
working), clubs and all data survive backend restarts, even hard kills.
Delete `.devdata/snapshot.json` to start completely fresh.

## HTTP status contract

`200` fetch/update · `201` create · `400` invalid input/business rule
(readable `detail`, validation errors converted) · `401` auth · `402`
subscription lock · `403` disabled/tenant/master-only · `404` not found ·
`500` unexpected only (no stack traces).

## MongoDB collections & indexes

`users` (unique `id`, `email`, sparse unique `googleSub`) ·
`subscription_plans` (unique `id`) · `clubs` (unique `id`) ·
club-owned `tables`, `members`, `plans`, `sessions`, `frames`, `menu_items`,
`item_bills`, `membership_sales` (each: `clubId` + unique `(clubId, id)`) ·
`logs` (`clubId`) · sorted indexes `(clubId, createdAt desc)` on `frames`,
`logs`, `membership_sales`. Index creation happens idempotently in the FastAPI
lifespan.

## Tests

```bash
cd backend
pip install mongomock-motor httpx   # test-only deps
python3 tests/e2e_test.py
```

Covers: 401/402/403 contracts, onboarding & trial, `maxClubs`, tenant
isolation, subscription expiry lock, plan auto-category & sales ledger,
"already assigned", premium loser (₹60 → −₹3 → ₹57), winner untouched,
full-rate pass (₹180 credit, exactly −1 frame, `Premium` written to logs),
old due (₹100 + ₹90 = ₹190 → cleared), wallet overflow (₹40 + ₹17),
winner correction reversal, 2v2 teams, item bills + mark-paid + delete
reversal, monthly report totals, stats, master panel, readable 400s.

Compile check: `python -m compileall -q backend`

## Security notes

- Package **source only** — never `.env`, `node_modules`, `.venv`,
  `__pycache__`, credentials or signing keys.
- Rotate any MongoDB credential that ever appeared in chat/screenshots; URL-
  encode passwords with `quote_plus`.
- Production: `AUTH_DEV_MODE=false`, `AUTH_DISABLED=false`, strong fresh
  `JWT_SECRET`, exact CORS origins, HTTPS everywhere.
