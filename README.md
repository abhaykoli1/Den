# 🎱 Rowdy's Den – Club Billing

> **Multi-club SaaS for billiards / pool / snooker clubs** — live table timers,
> winner-pays-never billing, member wallets & frame passes, counter sales with
> stock, expenses, P&L / balance sheet, knockout tournaments, Master Admin
> panel — and an **AI Smart Insights coach** woven through every screen.

The **FastAPI backend is the single source of truth for all money math** — the
React website (and the future Flutter app) only show live *estimates*; every
persisted amount is computed, locked and logged server-side.

---

## 📸 What's inside

| Area | Highlights |
| --- | --- |
| **Live table billing** | Solo & 2v2 (Team A/B) timers, per-player-count hourly rates, **peak/off-peak windows (wrap-around aware)**, minimum charge, stop → final bill → confirm/receipt, atomic `billingLock` (never billed twice — and a failed confirm never bricks the session), item chips on running timers, **quick actions mid-session: +Advance, Note, Move table** |
| **Advance money is ledger-true** | Mid-session advances get their own PAYMENT ledger entry the moment they are collected (day-close accurate), then auto-adjust into the final bill — settled inside the cash pool so member dues stay consistent |
| **Authoritative billing rules** | Winners never pay · wallet-first auto settlement · capped full-hourly frame passes · old-due-first payments · monthly/premium member discount · winner bonus · winner correction (full reversal + re-bill) |
| **Members & plans** | Wallet / Frame-Pass / Monthly memberships, auto member category, dues with club due-limit, red-name due indicators everywhere you pick players |
| **Counter sales & stock** | Menu CRUD with purchase price + stock qty, **per-item reorder levels** (drives low-stock pills, Insights, alerts bell), restock (auto-creates a `stock` expense), atomic stock decrement (oversell blocked → 400), stock restore on bill/session delete |
| **Day Close (rozana hisaab)** | One-click counter closing — collections split by mode & source, expenses + net in hand, top-5 counter items, frames summary, live tables, pending due |
| **Print receipts (58mm)** | Thermal-friendly receipt for every final table bill & counter item bill — preview modal + real `window.print()` with print-only CSS (works on 58mm thermal & A4) |
| **WhatsApp due reminders** | One tap on Due Desk opens a polite prefilled `wa.me` reminder for that member (91 auto-prefix) |
| **Alerts bell (topbar)** | Low stock vs reorder level · due-limit pressure (≥70% gold, ≥100% red) · premium plans expiring ≤7 days — dropdown jumps to the fix |
| **Global search (Ctrl K)** | Command palette: pages, members (phone too), tables, menu items, item bills — arrow keys + Enter, due members jump straight to Due Desk |
| **Expenses** | Rent · salary · electricity · maintenance · stock · tournament · misc, month filter, run-rate, one-tap delete |
| **Finance reports** | Monthly P&L (cash-basis income vs expenses), balance sheet (receivables · inventory · wallet liabilities · net position), per-item stock profit (revenue/COGS/profit), daily sheet with running balance, **table utilisation & peak-hours report**, **CSV downloads** |
| **Tournaments (2 formats)** | Entry fees & prize money, players with phone numbers, **knockout** bracket with byes (up to 64 players) **or league round-robin** (auto fixtures, ghosts for odd rosters, live **points table** — win = 3 pts, tie on frame-diff, auto-champion), **live per-match table timers & table charges** (tournament rate or table rate + min-charge), score entry, champion banner, prize auto-expensed, records kept forever |
| **Data export & backup** | Settings ▸ Export — Members / Frames / Item Bills / Expenses CSV + full JSON backup (expenses hidden from staff) |
| **PWA installable** | `manifest.webmanifest` + service worker (static shell cache-first, API never cached), on-brand 192/512 + maskable icons, iOS meta — install karo aur app ki tarah chalao |
| **Monthly revenue sheet** | PAYMENT-ledger day-wise sheet; Gold Wallet / Frame Pass / Monthly membership highlighted in different colors |
| **Master Admin** | Seller plan catalog CRUD, owner subscriptions (trial/active/past_due/…), user disable/enable, platform stats — separate from club data |
| **Club Staff tab** | Admin ▸ Club Staff — har club ko **kaun samhalta hai** (owner + staff, with email/last-login/disabled state); Master Admins never listed |
| **Staff lockdown** | Staff accounts: billing/players/dues/items/tournaments ✓ — but **Revenue / Finance / Expenses / Club Staff = 403**, nav hidden |
| **Rowdy Care chat** | Floating customer-care bot on every screen — rule-based Hinglish answers (billing, dues, wallets, tournaments, plans), quick-topic chips, human handoff |
| **✨ AI Smart Insights** | Rule-based coach on **every screen** — see below |
| **SaaS subscriptions** | Owner plans with `maxClubs`, 402-locked billing when the subscription isn't active, trial onboarding |
| **Auth** | Google OAuth ID-token (verified server-side) **+ JWT sessions**, dev email login behind a flag, roles `owner` / `staff` / `master` with tenant isolation |

---

## ✨ AI Smart Insights (rule-based coach)

A single `InsightsCard` engine turns live club data into plain-English actions
— no external LLM keys needed. It is **integrated across the whole app**:

| Screen | What it watches |
| --- | --- |
| **Tables** (dashboard, compact strip) | Live tables + running estimate, dues, low stock, best day |
| **Item Billing** | Stock-out alerts, dead stock (stocked but 0 sales), most profitable item |
| **Expenses** | Biggest expense category + share, month-end run-rate warning vs income |
| **Finance** | P&L verdict, expense concentration, stock champions, revenue peaks |
| **Tournaments** | Unpaid entry fees before start, running bracket progress + table charges, last event recap (entries + table charges − prizes ⇒ net, champion) |
| **Due Desk** | Due risk vs club limit, worst defaulter |
| **All Players** | Membership conversion nudge, monthly-plan expiry (≤7 days), wallet float liability |
| **Admin / Monthly sheet** | Everything above in one full card |

Component: `frontend/src/components/InsightsCard.tsx` — props `month`,
`scopes` (`live|stock|finance|revenue|expenses|members|tournaments`),
`compact`, `max`, `title`. Callers that already loaded data pass it in
(`report` / `finance` / `tournaments`) so nothing is fetched twice.

---

## 🧱 Tech stack

| Layer | Tech |
| --- | --- |
| Frontend | React 18 · TypeScript · Vite · React Router · **plain CSS design system** (`src/styles/global.css`, dark-first) · lucide-react icons · Context API (`Theme → Toast → Auth → Club`) |
| Backend | FastAPI · Motor (async MongoDB) · PyJWT · httpx · Pydantic v2 |
| Database | MongoDB (production) · **mongomock in-memory dev DB** (`MONGODB_URI=mongomock://demo`) with atomic **JSON snapshot persistence** (`backend/.devdata/snapshot.json`) |
| Tests | Single e2e suite (`tests/e2e_test.py`) — **168 checks**, spec billing examples locked |

### Repo layout

```
├─ backend/                 FastAPI app (authoritative billing engine)
│  ├─ run.py                uvicorn entry (0.0.0.0:8000)
│  ├─ app/
│  │  ├─ main.py            lifespan (snapshot load/dump, indexes), error handlers
│  │  ├─ config.py          env settings
│  │  ├─ database.py        client, indexes, dev snapshot persistence
│  │  ├─ billing.py         THE money math (frames, settlements, passes, dues)
│  │  ├─ models.py · utils.py · services.py · auth.py
│  │  └─ routers/           auth, subscriptions, clubs, tables, members, plans,
│  │                        sessions, frames_logs, items, expenses, tournaments, master
│  ├─ tests/e2e_test.py     168 automated checks
│  ├─ scripts/seed_demo.py  demo club data (run ONCE on a clean DB)
│  └─ README.md             backend deep-dive
├─ frontend/                React website
│  ├─ vite.config.ts        dev proxy /api → 127.0.0.1:8000
│  └─ src/
│     ├─ context/           Theme, Toast, Auth, Club providers
│     ├─ components/        screens (Tables, Players, DueDesk, Items, ItemBills,
│     │                     Expenses, Finance, Tournaments, Frames, Logs, Admin,
│     │                     Settings, MasterAdmin, InsightsCard, ui primitives)
│     ├─ lib/               api client, format helpers, storage
│     └─ styles/global.css  design tokens + every component style
└─ README.md                ← you are here
```

---

## 🚀 Quick start (local dev)

**Prereqs:** Python 3.11+ · Node 18+ · *(MongoDB optional — dev uses mongomock)*

```bash
# 1 — backend
cd backend
python3 -m venv .venv && source .venv/bin/activate   # optional
pip install -r requirements.txt mongomock-motor
cp .env.example .env     # dev defaults already work (mongomock://, dev login on)
python3 run.py           # → http://0.0.0.0:8000  (docs: /docs)

# 2 — demo data (optional, run ONCE on a clean DB)
python3 scripts/seed_demo.py

# 3 — frontend
cd ../frontend
npm install
cp .env.example .env     # VITE_API_URL=/api → Vite proxies to :8000
npm run dev              # → http://localhost:5173
```

**Dev logins** (only while `AUTH_DEV_MODE=true`):

| Email | Role |
| --- | --- |
| `owner@rowdys.dev` | club owner (demo club "Rowdy's Den") |
| `master@rowdys.dev` | Master Admin (seller panel at `/master`) |

### Dev data persistence

The dev DB snapshots itself to `backend/.devdata/snapshot.json` every 5 s and
on shutdown — **restarts keep your data and your login session** (no more
random "session expired" logouts). Delete that file to start fresh, then
re-seed. Seeding twice duplicates demo data on purpose (it is not idempotent).

---

## 🔑 Environment

See `backend/.env.example` and `frontend/.env.example`. The important ones:

| Key | Notes |
| --- | --- |
| `MONGODB_URI` | real Mongo in prod · `mongomock://demo` in dev |
| `JWT_SECRET` | ≥32-byte random — never commit |
| `GOOGLE_CLIENT_ID` / `VITE_GOOGLE_CLIENT_ID` | same Google OAuth **Web** client id (public value) |
| `MASTER_ADMIN_EMAILS` | these emails become Master Admin on sign-in |
| `AUTH_DEV_MODE` / `AUTH_DISABLED` / `VITE_AUTH_DEV_MODE` | **must be `false` in production** |
| `CORS_ORIGINS` | exact scheme+origin, comma-separated |

---

## 💰 Authoritative billing rules (backend-computed)

| Rule | Behavior |
| --- | --- |
| Winner never pays | Losing side(s) split table money; solo = loser pays all |
| Table amount | `max(minCharge, ceil(hourlyRate/60 × minutes))` — server clock |
| Frame pass | Full-hourly-rate frames only, capped per plan, one frame per bill, due-holders blocked |
| Wallet-first | Member payment drains wallet first, overflow → due or cash |
| Old-due first | External payments settle old dues before current bill |
| Monthly/premium discount | `tableDiscountPercent` off **table money** for paying side |
| Winner correction | Old settlement fully reversed (wallet/due/pass), new side re-billed, ADMIN log |
| Item bills | Stock decremented atomically (`$gte` guard), restored on delete, COGS snap-shotted |

HTTP contract: `200/201` ok · `400` readable message · `401` auth · **402
subscription lock** · `403` role/tenant · `404` · `500` clean (no stack traces).

---

## 🔌 API surface (60+ routes, grouped)

`/api/auth` google+dev+me · `/api/subscription*` plans & account · `/api/clubs`
(+`/data`, `/tables`, `/members`, `/plans`, `/sessions` — incl.
`/{id}/advance` , `PATCH /{id}` notes, `/{id}/move`, `/frames`, `/logs`,
`/menu-items`, `/item-bills`, `/expenses`, `/tournaments*` — knockout & league
formats, `/reports/monthly`, `/reports/finance`, `/reports/day-close`,
`/reports/utilisation`, `/stats`, `/team`) · `/api/master/*` seller
panel. Full docs: **http://localhost:8000/docs** while running.

More detail: [`backend/README.md`](backend/README.md) (billing internals,
indexes, snapshot format) · [`frontend/README.md`](frontend/README.md)
(design system, contexts, screens).

---

## ✅ Tests & quality gates

```bash
cd backend  && python3 tests/e2e_test.py     # 169 checks — spec billing math, 401/402/403,
                                            # stock guards, finance math, tournaments, master
cd frontend && npm run build && npm run lint
```

Both gates are green on every change.

---

## 🌐 Production deployment (checklist)

- [ ] Real `MONGODB_URI` (Atlas) + strong `JWT_SECRET`
- [ ] Google OAuth Web client configured, ids set on both apps
- [ ] `AUTH_DEV_MODE=false`, `AUTH_DISABLED=false`, `VITE_AUTH_DEV_MODE=false`
- [ ] `CORS_ORIGINS` = exact frontend origin
- [ ] SMTP creds set (`SMTP_HOST/USER/PASSWORD`) — warna mails sirf `mailouts` me record honge
- [ ] `npm run build` → serve `frontend/dist` statically; backend behind TLS
- [ ] `MASTER_ADMIN_EMAILS` = your seller account

### v3.9 updates (2026-08-08)

- **Sidebar scroll fixed** — the whole sidebar no longer slides up/down on
  short screens: brand, club switcher, tools, profile and credit stay pinned;
  only the tab list scrolls when it overflows (`nav` gets a real flex height
  + `overflow-y:auto`, sidebar is hard-clipped, `overscroll-behavior:contain`).
- **New Terms & Conditions page** (`/terms`, sidebar tab under Privacy &
  Policy) — 10 plain-English sections: the service, accounts & roles,
  subscription & billing (trial, activation, 402 lock, plan limits), your
  data, acceptable use, accuracy responsibility, availability, suspension,
  liability, governing law (India · Jaipur).
- Searchable from Ctrl K as well; open to every role like the other info
  pages.
- **204 e2e checks pass** (backend untouched), lint 0 warnings, version badge
  → `v3.9.0`.

### v3.8 updates (2026-08-08)

- **Human Support is now a full sidebar page** (`/support`, below Settings) —
  Master Admin's contact sheet (Call / WhatsApp / Email from the platform
  support contact), an "Open Rowdy Care chat" button (pops the care bubble via
  a window event) and 5 common-question FAQ tiles. The v3.7 floating popup is
  gone (component + dead CSS removed).
- **New Privacy & Policy page** (`/privacy`, sidebar tab) — plain-English
  policy in 8 cards: what we store, how it's used (no selling, no ads), no
  tracking cookies, third-party services, owner responsibilities, retention &
  deletion, security, changes & contact.
- Both pages are open to every role (staff included) and searchable from
  Ctrl K quick-search.
- **204 e2e checks pass** (backend untouched), lint 0 warnings, version badge
  → `v3.8.0`.

### v3.7 updates (2026-08-08)

- **English-only UI, everywhere** — Hinglish msg-tone now lives in exactly two
  places (Smart Insights + Rowdy Care chat). Everything else is English: the
  `wa.me` due-reminder text, the receipt printer hint, the Master Admin
  support-contact card, **all email templates** (subjects/headings/footers)
  and the support phone-validation 400.
- **Human Support moved into the sidebar** — the floating phone tab is gone; a
  "Human Support" nav tab sits right below Settings (every role) and opens the
  Master Admin's contact sheet: Call / WhatsApp / Email — fetched fresh on
  every open, Esc/backdrop closes; desktop pops beside the sidebar, mobile is
  a bottom sheet.
- Rowdy Care's human-branch pointer + the walkthrough step updated for the new
  tab; old floating-tab code fully cleaned out of SupportChat.
- **Sidebar badge loses the 8-ball** — clean `v3.7.0`; "Powered by Rowdy's Den"
  unchanged (bump point still `src/lib/version.ts`).
- **204 e2e checks pass** (unchanged), lint 0 warnings, preview restarted on
  the new bundle.

### v3.6 updates (2026-08-08)

- **8-ball loader** — "Loading club data…" spinner+text gone; a bouncing glossy
  8-ball mascot (pure CSS) everywhere a full-page load happens (club data,
  onboarding plans).
- **Master Admin page title + refresh** — same title row as other pages; refresh
  works via window events (`rd:refresh` → load → `rd:refresh-done`) since master
  data lives outside ClubContext. Master screen's own duplicate refresh removed.
- **Human Support contact — setby Master Admin**: new `platform_config`
  collection, `GET /api/platform/support` (any user) + `PATCH /platform/support`
  (master only, email/phone validated & phone-cleaned). Master panel gets a
  "Human Support Contact" card; **Rowdy Care's "Human se baat" reply now uses
  this email/phone** instead of the old placeholder.
- **Second support side-tab (phone)** — care tab ke niche: contact sheet with
  Call / WhatsApp (`wa.me`) / Email rows from the configured contact (desktop =
  small gold FAB, mobile = second slim right-edge tab).
- **Owner's hand-edit CSS + Settings layout applied as-is**: settings grid =
  clean 2 columns (Profile+Club settings left, Pricing+Plans+Export right),
  profile/club save buttons in their own grid rows, slimmer table-pricing rows,
  mobile due-remind pinned at `3px` absolute corner, tighter title gap, tables
  page keeps 15px bottom breathing room.
- **Club settings logo upload "authentication error" fixed at the root** —
  `mutate('')` produced a trailing-slash URL (`/clubs/{id}/`); FastAPI's 307
  redirect made proxies drop the `Authorization` header. The client now joins
  paths without a trailing slash (plus the existing ≤420px canvas compression).
- **Sidebar credit** — `🎱 v3.6.0` badge + "Powered by Rowdy's Den" under the
  profile row (`src/lib/version.ts` is the single bump point).
- **204 e2e checks pass** (new: support read/save/403/400 + phone cleaning).

### v3.5 updates (2026-08-08)
🏷️ **Har page ke title ke saath Refresh button** (page refresh icons sab same jagah) · title-subtitle gap tight · page badalte hi **auto scroll top** · 🏆 **Tournament bracket full-width site-style cards** (mobile pe stacked, site rows/inputs jaisi) · 📄 **PDF previews mobile-perfect** — Monthly Revenue ka title sirf "Monthly Revenue — 2026-08", Day Close ka title ab tootta nahi + bill puri English; wide tables swipe · 📋 Activity Logs search mobile fix · ✅ Day Close closing buttons mobile pe stack · 🎧 Help tab thoda niche · Remind exact top-right.

### v3.4 updates (2026-08-08)
📱 **Mobile responsiveness pass poore app pe** — **3-card stat sections mobile pe bhi ek hi row** me (4/6-card sections same) · **Help (Rowdy Care) button** ab kisi page/modal pe overlap nahi karta — modal ke neeche z-index + mobile pe right-edge slim tab (open = full-width bottom sheet), desktop bilkul same · **Notification bell** mobile pe full-width sheet · sab tables mobile pe **slide/scroll** hoti hain clip hone ke bajaye (Master Admin All Clubs included) · **Revenue Transactions desc column** + **Expenses Title/Note** wide · **Due Desk Remind** button mobile pe card ke top-right · **Tournaments**: Bracket card tabhi dikhta hai jab players add ho, match cards ab website ke same card style · **Settings save error final fix** (photo save fail ho to bhi billing settings save; bade logo pe saaf message; cold-start/413/504 friendly messages) · Day Close ka drawer-cash hisaab corrected (cash − expenses) + English sweep leftovers.

### v3.3 updates (2026-08-07)
🗺️ **Onboarding Walkthroughs** — 12-step spotlight tour whole app me (sidebar **Tour** button se replay; Esc/arrows; first login pe auto). 🗣️ **English-Only UI** — puri site English; Smart Insights ka msg-tone + Rowdy Care + WhatsApp reminder hi Hinglish me rakhe (jaan boojh kar). 🔔 **Bell sabke liye** header me · **Sidebar**: Admin + Master Admin sabse niche, Dark|Refresh|Tour side-by-side row. 🔧 **Settings save "Authentication required" bug fixed** (logo canvas ≤420px downscale + friendly 401 + no cascade). 📱 **Login Accounts me Phone + Location** — Settings → My Profile se edit; Master Admin → Manage pop me dikhta hai. ✉️ **Full email system**: subscription welcome (trial/pending/active) → Gmail inbox; membership-plan sale → player mail; **Notify button on player card** → current balance/frame-pass mail; **membership khatam hote hi auto expiry mail** (idempotent). Bina SMTP ke sab `mailouts` me record — Master Admin ke **Emails Sent / Recorded** card pe live. Membership expiry admin override (`planExpiresAt` patch) + mailer re-arm.

### v3.2 updates (2026-08-07)
🧤 **Gloves** — table-wise glove price; start karte waqt per-player assign; chip tap = returned; wapas na aaye to price **frame money** me auto-judta hai (receipt/history/logs sab jagah). 🕐 **12-hour Indian time** har jagah · 🌞 **light mode default** · **Admin dropdown** sidebar · **Today/Due chips** club ke niche · page titles pages ke andar · mobile stat-cards compact · scroll background uniform · Smart Insights ab Monthly Revenue (transactions ke upar), Frames aur Day Close pe bhi · live estimate label "≈ ₹60 ab tak · 1m chal raha".

## 🗺️ Roadmap

- 📱 **Flutter app** (master prompt §44–50) — same backend, same JWT
- 📊 Deeper analytics (occupancy heatmaps, item forecasting)

---

**Made for Rowdy's Den** 🎱 — club ka hisaab, ek jagah, bina jhanjhat.
