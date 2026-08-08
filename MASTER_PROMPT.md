# 🎱 MASTER CODE PROMPT — "Rowdy's Den – Club Billing" (v3 • FINAL)

> Complete rebuild spec — is document ko kisi bhi AI coding agent ko do aur
> wahi exact app ban jayegi jo ab live hai. **Designs · functionality · every
> feature · AI · color theme — sab exact likha hai. Kuch skip mat karo.**

---

## §0 PRODUCT MISSION

Build **Rowdy's Den – Club Billing**: production-grade **multi-club SaaS**
for billiards / pool / snooker clubs. Ek FastAPI backend hi **authoritative
billing engine** hai — React website (aaj) aur Flutter app (baad me) sirf
**estimates** dikhate hain; har rupaya server compute + persist karta hai.

Non-negotiables:
1. Backend is the ONLY calculator — frontend kabhi computed amount persist nahi karta.
2. **Dark theme default**, plain CSS design system (koi UI framework nahi).
3. Har mutation pe **toast** + data refresh.
4. Source me koi real secret nahi — sirf `.env.example` placeholders.
5. Har API error readable: clean codes, koi stack trace nahi.
6. Staff accounts = sirf operations; **money-admin surfaces unke liye band** (403).
7. Screens pe **bade page titles nahi** — topbar title + chhota subtitle only.

---

## §1 TECH STACK (exact)

| Layer | Choice |
| --- | --- |
| Frontend | React 18 + TypeScript (strict) + Vite 5 · React Router v6 · **plain CSS** (`src/styles/global.css`) · `lucide-react` icons · Context API only (Theme → Toast → Auth → Club) · `fetch` REST client |
| Backend | FastAPI · Motor (async MongoDB) · PyJWT (HS256) · httpx · Pydantic v2 · uvicorn |
| DB | MongoDB (prod) · **mongomock in-memory** dev (`MONGODB_URI=mongomock://demo`) + JSON snapshot persistence |
| Tests | Single e2e suite (httpx ASGITransport) — **169 checks must pass** |
| Gates | `npm run build` (tsc strict) + `npm run lint --max-warnings 0` dono green |

---

## §2 DESIGN SYSTEM (exact tokens — ek bhi miss nahi)

### 2.1 COLOR THEME — DARK (default, `[data-theme='dark']`)

```
--bg: #0d0d0d              (page)
--bg-elevated: #161616     (cards)
--bg-muted: #1c1c1c        (inner wells, insight rows, team rows)
--bg-hover: #242424        (hover fills, chips base)
--bg-sidebar: #111111      (sidebar, chat header)
--bg-input: #1a1a1a        (inputs, player slot rows)
--border: #2a2a2a
--border-strong: #3a3a3a
--text: #f0f1f3
--text-secondary: #a8adb8
--text-muted: #848a94
--text-inverse: #111111
--accent-green: #2ecc71    (primary CTA, money-in, active nav, wallet-positive, LIVE)
--accent-red: #e74c3c      (dues, danger, losses, due names, live timers)
--accent-gold: #f0c14b     (wallets, prizes, premium, Gold Wallet tag)
--accent-blue: #5b8def     (info, Frame Pass tag, neutral stats)
soft variants = same hue @ ~14% alpha → fills for badges, active nav, winner rows
--shadow-sm: 0 1px 2px rgba(0,0,0,.35)
--shadow-md: 0 4px 14px rgba(0,0,0,.4)
--shadow-lg: 0 16px 40px rgba(0,0,0,.55)
--overlay: rgba(0,0,0,.65)
--focus-ring: 0 0 0 3px rgba(46,204,113,.3)
```

### 2.2 COLOR THEME — LIGHT (`[data-theme='light']`)

```
--bg:#f4f5f7  --bg-elevated:#ffffff  --bg-muted:#eef0f3  --bg-hover:#e8eaee
--bg-sidebar:#ffffff  --bg-input:#ffffff
--border:#d8dce3  --border-strong:#c2c8d2
--text:#1a1d23  --text-secondary:#5c6370  --text-muted:#7e838d  --text-inverse:#f5f6f8
--accent-green:#1f9d55  --accent-red:#d64545  --accent-gold:#c4922a  --accent-blue:#3b6fd9
soft = 12–14% alpha · shadows rgba(16,24,40,.06/.08/.14) · overlay rgba(15,18,24,.45)
```

### 2.3 Geometry & typography

```
--radius: 10px   --radius-sm: 6px   --radius-lg: 12px
--sidebar-width: 240px   --header-height: 52px
--font: Inter, system-ui, -apple-system, 'Segoe UI', sans-serif
body 13px · controls 11px · labels 9px caps · tables 11px · chat 11px
```
Density: **compact operational** — tight rows, 12–16px lucide icons, one-hand fast.

### 2.4 SURFACES & COMPONENTS (sab custom, exact look)

**App shell** — fixed left sidebar + topbar + page content.

**Sidebar (top→bottom)**:
- Brand block: billiard-mark SVG (green circle + gold circle + cue line) OR uploaded club logo; club name + "Club Billing".
- Club switcher: `ACTIVE CLUB · N/max` label, select + green `+` add-club button.
- **Nav (FINAL order — exact)**:
  ```
  Tables · All Players · Due Desk · Item Billing · Item Bills ·
  Tournaments · Frames · Logs
  Admin  (parent label, PieChart icon, always-expanded nested group,
          indented by 16px + 1px var(--border) left rail)
    ├ Monthly Revenue   (/admin,   BarChart3)
    ├ Finance           (/finance, Scale)
    ├ Expenses          (/expenses, ReceiptText)
    └ Club Staff        (/team,    UserCog)
  Settings
  Master Admin  (masters only · gold accent)
  ```
  - Active item: `--accent-green-soft` fill + green bold text; group parent glows green when a child is active.
  - **Whole Admin group hidden when `user.role === 'staff'`**.
- Side stats box: TODAY EARNINGS (green) · TOTAL DUE (red).
- Tools: Light/Dark toggle, Refresh (spins while loading).
- User card: avatar (photo or colored initial), name, role ("Master Admin" for master), sign-out icon.

**Topbar** — burger (mobile only), screen title, date label, subscription badge (`plan · status`, green when trial/active else red; gold "Master Admin" badge for masters), avatar.

**Page head rule (IMPORTANT)** — screens have **NO big `<h2>` page titles** (topbar already names the screen). Each screen starts with a `.page-head` row containing only a muted 11px subtitle + right-side controls (month picker, refresh, primary button).

**Buttons** — variants `green` (solid #2ecc71, dark text), `blue`, `red`, `gold`, `outline`, `ghost`; sizes sm/md/lg; loading = spinner; `btn-block` full width; `btn-icon` square icon button; green icon button `btn-icon-green`.

**Badges** — filled pills: green / gold / red / blue (soft bg + tone text), muted, dark.

**LIVE badge (new,IMPORTANT)** — green pulsing pill:
`.live-badge` = green-soft bg + 1px rgba(46,204,113,.35) border + green 9px 800 caps text + 6px green pulsing dot (`live-pulse` keyframes 1.1s). `.sm` variant. Used on the **Smart Insights header** (replaces old "auto · live data se" muted badge), support-chat **ONLINE** chip. Match-live chip uses red dot + red tint instead.

**StatCard** — 9px caps muted label, big tone value, muted sub; grids `.grid-stats` (3) w/ `.three .four .six`.

**Chips** — pill buttons with active state; item chips show `stock N` pill; 0-stock = locked look.

**Segmented** — `.seg` toggle for modes.

**Modal** — overlay + centered elevated card, title row + X, footer actions; confirm dialogs reuse it.

**Tables `.tbl`** — sticky head, 10px caps muted headers, `.num` right-aligned tabular-nums, `.nowrap`, wrapper `.table-scroll`.

**Forms** — `.field` (9px caps muted label + `.input`), selects same height, `.form-grid.two`, hints.

**Toasts** — top-right stack, tone colors, ~3.5s auto-dismiss.

**Timers** — `MM:SS` / `H:MM:SS` tick; pulsing red `live-dot` (6–7px) beside live runs.

**Red-name rule** — member with `dueAmount > 0` ⇒ name rendered in `--accent-red` with `(due ₹X)` everywhere players are chosen (dropdowns, chips, start forms, fixed opponents, team names).

**Plan color rule** — **Gold Wallet = gold tag**, **Frame Pass = blue tag**, **Monthly = green tag** (used in Monthly Revenue rows, member cards, plan pills).

**Insight rows** — `.insight-row` = `--bg-muted` well + 1px border + **3px LEFT tone border**, 11px, icon + bold-lead sentence.

**Bracket match card v2 (IMPORTANT redesign)**:
- Card: elevated bg + `--border` + `--radius` + `--shadow-sm`; hover `translateY(-1px)` + `--shadow-md`; `playable` = green-tinted border; played = muted bg.
- Header row `.m-head`: 9px caps match label (Final/SF/QF…) + status `.m-chip` — `ready` (gold), `waiting` (neutral), `done` (blue), `LIVE` (red pulsing dot + red tint), `bye` (neutral).
- Player slots `.m-row`: two rows in `.m-slots` — `P1`/`P2` seed tag (8px caps muted), name (600 weight, ellipsis), right **score box** (bordered square input-look, tabular-nums, min-width 24px). Winner row: green-soft bg + green border + name green + score box becomes **solid green with dark text**.
- Actions `.m-actions`: full-width table select (10px, "Table tracker: off" default), full green **"▶ On Table"** block button, then a small **underlined text link** "score only — bina table timer ke" (NOT a big button).
- Score entry: centered `NN : NN` numeric inputs (56px, bold, centered) + winner select + green Save row.
- Live state: red dashed `.m-live` strip — pulsing red dot + bold timer + blue table badge + gold `≈ ₹est`; note "save karte hi timer ruk jayega — table charge loser ke naam".
- Played state footer (italic 9px): `datetime · table ₹X (Nm) · loser pays`.
- Bye: italic "walkover — advances automatically".

**Rowdy Care chat (support widget)**:
- FAB: fixed bottom-right 46px green circle, headset icon, `--shadow-lg`; before first open a small pulsing `✨ Help?` bubble floats beside it.
- Panel: fixed above FAB, 320px (mobile: inset both sides), elevated card `--radius-lg` overflow hidden.
- Header: green 30px headset avatar, "Rowdy Care" title + "Customer care · turant jawab" sub, green `.live-badge.sm` ONLINE chip, close X.
- Messages: max 320px scroll; bot bubbles left (muted bg, 1px border, radius 12, bottom-left 3px), user bubbles right (green-soft, bottom-right 3px); typing = 3 bouncing dots (staggered).
- Quick-topic chips row + input row (green send square).

### 2.5 Responsive

`≤900px`: sidebar → drawer + backdrop; stat grids collapse. `≤640px`: single-column forms/grids, bracket columns 84vw snap-scroll, support panel insets 12px, chat FAB 14px.

**Design discipline**: kuch bhi restyle mat karo — sirf same visual language me naye classes add karo ("design bilkul sahi hai" rule).

---

## §3 AUTHENTICATION & ROLES

1. **Google Sign-In** → `POST /api/auth/google {idToken}` — server verifies signature against `GOOGLE_CLIENT_ID`, requires verified email → upsert `users` → `{user, token}`.
2. **JWT** — HS256, `JWT_SECRET` ≥32B, issuer claim, `JWT_EXPIRE_DAYS=14`, localStorage, `Authorization: Bearer`.
3. **Dev login** `POST /api/auth/dev {email,name?}` — only when `AUTH_DEV_MODE=true` (upsert by email). `AUTH_DISABLED=true` = synthetic local admin. **Production me dono false.**
4. Global 401 → clear session → login screen ("Session expired — please sign in again").
5. **Roles**: `owner` · `staff` (assigned clubs) · `master` (auto via `MASTER_ADMIN_EMAILS`). Tenant isolation on every `/api/clubs/{id}/*`: club must be in user's `clubIds` (master bypasses) else **403**; disabled users **403**; master routes **403**.
6. **STAFF LOCKDOWN (IMPORTANT)** — staff = operations only:
   - **Backend 403 "Admin area — owner access required"** on: `GET /reports/monthly`, `GET /reports/finance`, `GET|POST|DELETE /expenses`, `GET /team` (`deny_staff_admin` guard; mutations use `require_owner_billing` so 403 fires BEFORE any 402 subscription logic).
   - **Frontend**: Admin nav group hidden; direct URLs to `/admin`, `/finance`, `/expenses`, `/team` render an "Admin area — owner access required" card instead.
   - Everything else stays open for staff: tables, players, due desk, items, item bills, tournaments, frames, logs, settings read, club data, stats.
7. Login screen: dark centered card, brand mark, "Secure access — accounts & subscriptions are controlled by Master Admin", Google button (or "Loading Google sign-in…"), dev email form, footer line about Master Admin panel.

---

## §4 SaaS SUBSCRIPTIONS + MASTER ADMIN

1. **Seller plan catalog** (`subscription_plans`): Master CRUD + toggle — name, description, price, billingCycle `monthly|yearly`, durationDays, trialDays, maxClubs, features[], active, recommended, sortOrder. Public `GET /api/subscription-plans` (active, sorted).
2. **Account subscription**: select plan → `trial` instant, else `pending` until Master activates. Statuses: `pending | trial | active | past_due | paused | expired | cancelled` + startsAt/expiresAt/notes/price snapshot.
3. **402 lock**: only unexpired `trial|active` may mutate billing data → else **402** → onboarding screen (plan cards, recommended highlighted, "waiting for activation" state).
4. **maxClubs** enforced server-side (`POST /clubs` → 400 readable).
5. **Master Admin panel `/master`** (gold theme): overview stat cards (accounts, total clubs, active subs, platform MRR, seller plans), user table with search (name/email/user-id/club-id), subscription assign/edit/delete per user, per-club subscription patch, user disable/enable, plan CRUD + toggle. Masters never appear as club staff anywhere.

---

## §5 MULTI-CLUB

- `POST /api/clubs {name}` (first owner run auto-creates "Rowdy's Den"); switcher swaps all screens; active club id in `localStorage`; PATCH club + PATCH settings; DELETE club.
- Every owned collection carries `clubId` + unique `(clubId, id)` index.

---

## §6 TABLES & LIVE SESSION ENGINE

1. **Tables CRUD**: name, active, sortOrder, `rate.hourlyRate`, optional `rate.ratesByPlayers` (₹/hr per player count), `rate.minCharge`; toggle-active.
2. **Session lifecycle**: `start → running → stop (endedAt; preview) → confirm (FrameRecord) | resume | cancel (delete + restore attachments)`.
3. **Free card** start form: players (member dropdown w/ **red due names + `(due ₹X)`**, guests, new guests), matchMode `solo` | `2v2` (Team A/B chips), optional advance; server resolves rate by player count.
4. **Occupied card**: live timer (1s), elapsed, client-side **estimate** only; player chips (team colors in 2v2); **item chips row** — add counter items live (`POST /sessions/{id}/items`, 400 after stop), attached chips + attached total; stop button.
5. **Final bill card**: minutes × rate (min-charge floor), attached items, manual discount, advance, **winner/2v2 winning-team picker**, `Frame pass · Name (N frames left)` chips, **per-member wallet auto-apply lines with names + amounts** ("Wallet auto-applies first: −₹60 (Ravi)"), old-due row, due-limit warning, confirm → server totals; note "Final amounts are computed by the server."
6. **`billingLock`** atomic guard — a session can never be billed twice.

---

## §7 AUTHORITATIVE BILLING RULES (unit-test-locked)

- Table amount = `max(minCharge, ceil(hourlyRate/60 × minutes))` — server clock.
- **Winner never pays.** Solo: loser pays all. 2v2: losing team splits.
- **Wallet first** → overflow to due (or cash when external).
- **Old due first**: external payments settle prior `dueAmount` before current bill.
- **Frame pass**: FULL hourly rate, capped by frames left, **one frame per bill**, due-holders blocked, consumes a frame on confirm.
- **Monthly/premium discount** (`tableDiscountPercent` or club fallback `monthlyTableDiscount`): % off TABLE money for paying side.
- **Winner bonus** ₹ added on payer side, pocketed by winner.
- `Settlement {memberId, kind wallet|due, walletPart, duePart, cashPart}` per member on the frame; payments write PAYMENT logs.
- **Winner correction** `PATCH /frames/{id}/winners`: full reversal (wallet refunds, due rollback, pass restore) → re-bill new side → ADMIN log.
- Locked examples: ₹60/hr ⇒ 1-min = ₹1 · ₹240/hr min ₹20 ⇒ 1-min = ₹20 · wallet ₹500 − ₹460 = ₹40 left · due ₹120 + ₹70 pay = ₹50 · oversell → 400 readable.

---

## §8 MEMBERS & MEMBERSHIPS

- **Members**: name, phone, email?, auto type badge `regular|wallet|pass|due|monthly`, walletBalance, dueAmount, passFramesLeft, planId/Name/Type, planExpiresAt, tableDiscountPercent, active, notes. Cards: plan-colored badge, balances, edit/delete, record modal, sell-plan button.
- **Plans**: `wallet` (amount → value credit), `pass` (amount → frames + days), `monthly` (amount → days + % table discount); isDefault star, active toggle.
- **Sell plan**: never double-sell (already-assigned guard), payment mode cash/UPI/card, creates `MembershipSale` + PAYMENT log, sets wallet/frames/expiry/discount.

---

## §9 DUE DESK

Highest-first list of active due members; search name/phone; stat cards (Pending Due red, Wallet Held gold, Due Limit blue); row collect (part/full, old-due-first); cleared members vanish; compact InsightsCard above.

---

## §10 ITEMS, STOCK & ITEM BILLS

- **Menu items**: name, category (Cafe…), price, **costPrice**, **stockQty**, unit, active; modal CRUD + confirm delete.
- **Restock** `POST /menu-items/{id}/restock {qty, unitCost}`: stock += qty, weighted cost, **auto stock-category expense** (`Stock purchase · …`).
- **Item Billing**: chips grid (stock pills, 0-stock locked), qty steppers (numpad), walk-in or member, modes cash/UPI/card/**wallet**/**due**/mixed, discount, est-profit line (`revenue − qty×cost`), save → atomic `$gte` stock decrement (else 400 "only N left"), per-line snapshots `{name, price, qty, amount, costPrice, costAmount}`, wallet/due effects, PAYMENT log.
- **Item Bills screen**: list, unpaid → `mark-paid` (credits the RECEIVED month), delete = reversal + stock restore.
- Live-table items attach to session, merge into frame at confirm, restored on cancel.

---

## §11 EXPENSES (owner-only admin surface)

- Categories: **rent · salary · electricity · maintenance · stock · tournament · misc**.
- Row: title, category, amount, `date` YYYY-MM-DD (validated), note. Stock purchases + tournament prizes auto-land here.
- Screen: month picker, category filter chips w/ totals, stat cards (Month / Top Category / Per-Day run-rate), table, add modal, delete.
- **Staff: 403 on read + write.**

---

## §12 FINANCE — P&L · BALANCE SHEET · STOCK PROFIT (owner-only)

`GET /api/clubs/{id}/reports/finance?month=YYYY-MM`:

- Income (cash basis, PAYMENT ledger): `frames · items · memberships · dueCollections · tournaments` + counts.
- Expenses: total + byCategory + rows.
- **P&L**: `netProfit = incomeTotal − expenseTotal`.
- **Stock profit (accrual)**: per item qtySold/revenue/cost(COGS)/profit + totals.
- **Balance sheet**: ASSETS = receivables (open dues) + inventory (`Σ stockQty×costPrice`); LIABILITIES = member wallets; `netPosition = assets − liabilities`.
- Daily: date/income/expenses/net/**running balance**.
- Screen: KPI cards (Income, Expenses, Net Profit/Loss green-or-red, Stock Profit), two-panel P&L, two-panel balance sheet, stock table, daily table, **3 CSV downloads**, InsightsCard bound to the same report.

---

## §13 MONTHLY REVENUE SHEET (Admin ▸ Monthly Revenue, owner-only)

`GET …/reports/monthly?month=` → sourceTotals incl. **tournaments**, daily columns (Frames / Items / Memberships / Due / Tournaments / Total), full rows with source badges + **colored plan tags** (Gold Wallet gold · Frame Pass blue · Monthly green), 6 stat cards incl. Tournaments, CSV export, per-day totals table, full AI InsightsCard.

---

## §14 TOURNAMENTS (full module + v2 bracket cards)

1. CRUD: name, game, date, entryFee, prize1, prize2, maxPlayers, **tableRate** (₹/hr; 0 = use table's rate+minCharge), notes; status `upcoming|running|completed|cancelled`; derived playerCount / collected (paid entries only) / tableCharges / winner+runnerUp.
2. **Players tab (pre-start only)**: add (name + **phone** + optional member link), edit name/phone, entry-paid toggle, remove (no auto-refund); after start → compact entries strip + full-width bracket (one-col layout).
3. **Start** → seeded single-elim bracket + byes (ROUND_NAMES up to 64).
4. **Match flow**: pending(ready) → pick free table (busy table w/ live session or live match → 400) · **▶ On Table** (server timer, `table_live`) · enter scores → **/result** (timer stops → minutes; tableAmount via tournament tableRate else table rule; **loser pays**) · winner auto-advances · bye skips · "score only" = no timer/charge.
5. **Final played** → completed + completedAt + champion banner (🏆 winner, runner-up, entries, tableCharges) + prize1/prize2 auto-expensed (tournament category).
6. Cancel / delete. List: 4 stat cards, tour cards grid, 20s poll during live matches, InsightsCard(events).
7. Bracket = **match card v2** (§2.4): header chip, P1/P2 slots, winner glow, solid green score box, full-width table select, block On-Table button, underline score-only link, red live strip.
8. Tournament entries = 5th income bucket in monthly + finance reports.

---

## §15 FRAMES & LOGS

- **Frames**: history (date, table, duration, players, winner(s), amounts, discounts, settlements) + **winner correction** modal (full reversal + re-bill + ADMIN log).
- **Logs**: feed tagged `BILLING | PAYMENT | WARNING | ADMIN`, desc, member-scoped fetch.

---

## §16 SETTINGS (3-column grid)

- **Club Settings**: logo upload (PNG/JPG/WebP data-URL ≤ ~1.5MB, "RD" initial fallback), name, Winner Bonus ₹, Due Limit ₹, Default Advance ₹, Currency `INR · ₹ (fixed)`, Monthly Fallback Discount % → Save.
- **Table Pricing**: cards (name, ₹/hr, per-player rates, min charge, toggle, delete) + add.
- **Membership Plans**: cards (type-colored, amount → value/frames/days, discount, default star, toggle) + add.
`.settings-grid` = 3 cols (1 on mobile).

---

## §17 ✨ AI SMART INSIGHTS (rule-based coach — pure frontend)

No external LLM keys. One engine — `InsightsCard.tsx` — reads live API data
and prints plain-action Hinglish one-liners, rendered **on every screen** with
ctx-appropriate scopes. Props: `month? · scopes? · compact? · max? · title?
· report? · finance? · tournaments?` (callers pass loaded data; card
self-fetches the rest). Scopes: `live | stock | finance | revenue | expenses |
members | tournaments`. Header: Sparkles-gold "Smart Insights[ · context]" +
**green pulsing ● LIVE badge**.

**Rules (exact thresholds):**

| # | Scope | Rule |
| --- | --- | --- |
| 1 | live | Any running session → "Abhi N tables live — approx ₹X billing accumulate ho chuki" (incl. items) |
| 2 | stock | Any active item `stockQty ≤ 5` → RED alert with names+counts |
| 3 | stock | `stockQty ≥ 10` AND 0 pcs sold this month → GOLD dead-stock |
| 4 | stock | Month top-profit item (profit>0) → GREEN champion + qty |
| 5 | finance | `netProfit ≥ 0` → GREEN cheer w/ income vs expenses; else GOLD/RED down note |
| 6 | expenses | Top category share % (RED when ≥50% of month expenses) |
| 7 | expenses | Run-rate `expensesTotal/daysElapsed × daysInMonth` > 1.2× income → RED |
| 8 | revenue | Best day from monthly daily → BLUE "repeat karo" |
| 9 | members | Due risk: count+total; RED when `totalDue ≥ 70% of dueLimit`; worst defaulter named |
| 10 | members | Monthly plans expiring ≤7 days (or lapsed) → GOLD renewal list |
| 11 | members | >50% plan-less members → GOLD conversion pitch |
| 12 | members | Σ positive wallets → BLUE liability note (balance-sheet counted) |
| 13 | tournaments | Upcoming with unpaid entries → GOLD ₹pending |
| 14 | tournaments | Running → BLUE progress (played/on-table + tableCharges) |
| 15 | tournaments | Latest completed → `entries + tableCharges − prizes = net` + champion |

Placement: Tables (compact: live+members+stock+revenue) · Item Billing (stock) · Expenses (expenses+finance) · Finance (finance+expenses+stock+revenue, report passed) · Tournaments (tournaments, list passed) · Due Desk (compact members) · All Players (compact members) · Admin (all scopes).

---

## §18 CLUB STAFF TAB (Admin ▸ Club Staff, owner-only)

- Backend `GET /api/team` (staff → 403):
  - Owner: clubs where `ownerUserId == me` OR club in my `clubIds`. Master: all clubs.
  - For each club: handlers = users (role ≠ master) with the club in `clubIds`, plus the club owner — entry `{id, name, email, role, picture, active, lastLoginAt, isOwner}` (owner first). **Masters NEVER listed.**
- Screen: subtitle-only head + refresh; stat cards (Clubs / Handlers / Disabled); per-club cards — rows with avatar, name, **gold "Owner" / blue "Staff"** badges, red "disabled" badge, email, `last login · datetime` (or "kabhi login nahi").

---

## §19 ✨ ROWDY CARE — CUSTOMER CARE CHAT

Floating support bot available on **every screen** (Layout-mounted):
- FAB + pulsing `✨ Help?` teaser; panel with ONLINE live badge (green), quick-topic chips, typing dots, Hinglish rule-based replies.
- Knowledge topics (keyword-matched): plan & pricing/subscription · table billing & timers (winner-never-pays explainer) · due collection (old-due-first) · wallet · frame pass rules · tournaments (entry→bracket→on-table→prizes) · stock/restock/auto-expense · settings (due limit, logo, discounts) · login/session · staff roles & lockdown · human handoff → `master@rowdys.dev` · greetings/thanks · fallback menu.
- In-memory conversation; `Rowdy Care · Customer care · turant jawab` header.

---

## §20 DATA MODEL (15 collections + indexes)

```
users(id⬟, email⬟, name, picture, role owner|staff|master, active, clubIds[],
      subscription{planId,planName,status,price,billingCycle,durationDays,
      maxClubs,selectedAt,startsAt,expiresAt,notes,updatedAt}, googleSub⬟sparse,
      createdAt, updatedAt, lastLoginAt)
subscription_plans(id⬟, name, description, price, billingCycle, durationDays,
      trialDays, maxClubs, features[], active, recommended, sortOrder)
clubs(id⬟, name, logo, ownerUserId, settings{winnerBonus, dueLimit,
      defaultAdvance, currency:"INR", currencySymbol:"₹", monthlyTableDiscount})
tables+(clubId,id)⬟ (name, active, sortOrder, rate{hourlyRate, ratesByPlayers{}, minCharge})
members+ (name, phone, email, type, walletBalance, dueAmount, passFramesLeft,
      planId/Name/Type, planExpiresAt, tableDiscountPercent, active, notes)
plans+ (name, type wallet|pass|monthly, amount, value, days, tableDiscountPercent,
      isDefault, active, description)
sessions+ (tableId, startedAt, endedAt, players[{slot,label,type,memberId,
      isWinner,team}], playerCount, hourlyRate, minCharge, matchMode, items[],
      itemsTotal, discount, advancePaid, notes, billingLock)
frames+ (tableId/Name, sessionId, startedAt, endedAt, durationMinutes, players[],
      winners[], losers[], tableAmount, itemsAmount, items[], hourlyRate,
      minCharge, winnerBonus, discount, membershipDiscount/Percent,
      settlements[], createdAt idx)
menu_items+ (name, category, price, costPrice, stockQty, unit, active)
item_bills+ (items[{name,price,costPrice,qty,amount,costAmount}], customerName,
      memberId, mode, amount, discount, paid/status, createdAt, paidAt)
membership_sales+ (memberId/Name, planId/Name/Type, amount, mode, createdAt idx)
expenses+ (title, category, amount, date YYYY-MM-DD, note, createdAt · idx (clubId,date))
tournaments+ (name, game, date, entryFee, prize1, prize2, maxPlayers, status,
      participants[{pid,name,phone,memberId,paidEntry,seed}], matches[{id,round,
      label,p1,p2,score1,score2,winnerPid,loserPid,status,tableId/Name,startedAt,
      endedAt,minutes,tableAmount,playedAt}], tableRate, winnerPid/Name,
      runnerUpName, collected, tableCharges, completedAt)
mailouts(id⬟, kind subscription|plan_sale|balance_notify|plan_expired,
      to, subject, html, sent, error?, userId?, clubId?, memberId?, createdAt idx)
platform_config(id:'support'⬟, email, phone, updatedAt)
logs(clubId, id, tag BILLING|PAYMENT|WARNING|ADMIN, message, actorName,
      memberId?, type?, refType?, refId?, amount?, createdAt · idx (clubId,createdAt))
```
Index plan: clubId + (clubId,id)⬟ on every owned collection; per-index
fault-tolerant creation (warn + continue — mongomock ignores sparse).

---

## §21 API CONTRACT (62 routes, exact groups)

| Group | Routes |
| --- | --- |
| health | `GET /api/health`, `GET /` |
| auth | `POST /auth/google` · `POST /auth/dev` · `GET|PATCH /auth/me` |
| plans | `GET /subscription-plans` |
| account | `GET /account/subscription` · `POST /account/subscription/select` |
| clubs | `GET|POST /clubs` · `GET|PATCH|DELETE /clubs/{id}` · `PATCH /clubs/{id}/settings` · `GET /clubs/{id}/data` (tables+members+plans+sessions+frames+menu+bills+expenses+sales+logs+stats) · `GET /clubs/{id}/stats` |
| tables | `GET|POST …/tables` · `PATCH|DELETE …/tables/{tid}` · `POST …/toggle-active` |
| members | `GET|POST …/members` · `PATCH|DELETE …/members/{mid}` (incl planExpiresAt override) · `POST …/members/{mid}/payments` · `POST …/members/{mid}/notify` |
| plans | `GET|POST …/plans` · `PATCH|DELETE …/plans/{pid}` · `POST …/plans/{pid}/toggle-active` |
| sessions | `GET|POST …/sessions` · `POST …/sessions/{sid}/stop` · `…/resume` · `…/confirm` · `POST …/sessions/{sid}/items` · `DELETE …/sessions/{sid}` |
| frames/logs | `GET …/frames` · `PATCH …/frames/{fid}/winners` · `GET …/logs` |
| items | `GET|POST …/menu-items` · `PATCH|DELETE …/menu-items/{iid}` · `POST …/menu-items/{iid}/restock` · `GET|POST …/item-bills` · `PATCH|DELETE …/item-bills/{bid}` · `POST …/item-bills/{bid}/mark-paid` |
| expenses 🔒 | `GET|POST …/expenses?month=` · `DELETE …/expenses/{eid}` (staff 403) |
| reports 🔒 | `GET …/reports/monthly?month=` · `GET …/reports/finance?month=` (staff 403) |
| tournaments | `GET|POST …/tournaments` · `PATCH|DELETE …/tournaments/{tid}` · `POST …/participants` · `PATCH|DELETE …/participants/{pid}` · `POST …/start` · `POST …/matches/{mid}/play` · `POST …/matches/{mid}/result` · `POST …/cancel` |
| team 🔒 | `GET /team` (staff 403; masters excluded from results) |
| master | `GET /master/overview` · `GET /master/mailouts` · `POST /master/subscription-plans` · `PATCH|DELETE /master/subscription-plans/{pid}` · `POST …/toggle-active` · `PATCH /master/users/{uid}` (role/clubIds/active) · `PATCH|DELETE /master/users/{uid}/subscription` · `PATCH /master/clubs/{cid}/subscription` |
| platform | `GET /platform/support` (any user) · `PATCH /platform/support` (master only — Rowdy Care human contact) |

**HTTP contract**: 200/201 ok · 400 readable · 401 auth · **402 subscription lock** · **403 role/tenant/admin-area** · 404 · 500 clean JSON (no stack traces) · 422 Pydantic → readable 400. Money = ₹ numbers; dates ISO-8601 / YYYY-MM-DD.

---

## §22 SCREENS (routes → content, NO page titles)

`/tables` (3 stat cards, compact LIVE insights, Free/Timer/FinalBill cards) ·
`/players` · `/due-desk` · `/items` (chips + menu manager + restock + stock insights) ·
`/item-bills` (sidebar tab + toolbar) · `/tournaments` · `/frames` · `/logs` ·
**Admin ▸** `/admin` monthly sheet · `/finance` · `/expenses` · `/team` Club Staff (`/team` 🔒 owner) ·
`/settings` 3-col grid · `/master` gold panel · login · subscription onboarding ·
404 → `/tables`. Floating **Rowdy Care** chat on all of them.

---

## §23 DEV ENVIRONMENT

- `backend/.env`: `MONGODB_URI=mongomock://demo` — in-memory dev DB with
  **snapshot persistence**: every 5s + graceful shutdown dump all 14
  collections to `backend/.devdata/snapshot.json` (atomic tmp+rename, `_id`
  stripped), re-hydrated before index creation on boot ⇒ **logins + data
  survive restarts** (hard-kill tested). Delete file = fresh start.
- Run: backend `python3 run.py` (0.0.0.0:8000, docs `/docs`) · frontend
  `VITE_API_URL=/api` + Vite proxy → 8000, `npm run dev` (:5173).
- Seed (`scripts/seed_demo.py`, ONCE only, not idempotent): club "Rowdy's Den"
  (Snooker ₹240/hr min₹20 · Pool ₹180/hr min₹15), stock items + restock,
  expenses, members (Ravi wallet, Imran due…), bills, completed "Friday
  Snooker Open" + running "Sunday Pool Challenge".
- Demo logins (dev): `owner@rowdys.dev` (Raju Bhai) · `master@rowdys.dev`
  (Master Boss) · `staff2@rowdys.dev` (Abhay Koli, staff of the club — Master
  sets role/clubIds via `/master/users/{id}`).

---

## §24 TESTING (204 e2e checks must pass)

Spec billing examples · 401/402/403 walls · membership guards · confirm +
winner-correction reversal · pass rules (full rate, cap, once, due-block) ·
wallet-first + old-due-first · stock block/snapshot/restore · restock→expense ·
session item attach/cancel · finance math fixtures · monthly sums incl.
tournaments · tournament full flow (phone, byes, busy-table 400, table_live,
₹1-vs-min-charge, tableCharges, champion+prize expenses) · stats todayEarnings ·
**staff lockdown: monthly/finance/expenses read+write/team → 403, data+members → 200** ·
**team overview: owner 200 with owner+staff rows, master excluded, master 200** ·
master panel CRUD · error shapes. Frontend: tsc strict + ESLint zero warnings.

---

## §25 PRODUCTION DEPLOYMENT

Atlas `MONGODB_URI` · strong `JWT_SECRET` · Google OAuth Web client ids both
apps · `AUTH_DEV_MODE=false` + `AUTH_DISABLED=false` + `VITE_AUTH_DEV_MODE=false` ·
exact `CORS_ORIGINS` · `MASTER_ADMIN_EMAILS` · `npm run build` → static `dist/` ·
backend TLS.

## §26 ROADMAP — FLUTTER APP

Same backend/JWT: Tables → Bill → Players → Due Desk → Items → Reports; offline
queue for counter sales; Material 3 tokens mapped 1:1 to §2.1; Google Sign-In;
owner+staff roles with same staff lockdown.

---

**Build it exactly — har token, har rule, har insight, har toast, har pixel. Ek bhi cheez miss nahi.** 🎱

---

## §27 MEASUREMENTS ATLAS (pixel-exact — har element ka size)

| Element | Exact size / layout |
| --- | --- |
| Page container | `.stack` max-width **1400px**, vertical gap **10px** |
| Sidebar | width **240px**; brand block + sections gap via padding 8px |
| Nav item | height **30px**, padding 0 10px, icon **14px**, gap 9px, fs **11px**, radius-sm |
| Nav sub item | height **26px**, fs 10.5px, icon 12px, gap 7px; children rail = margin-left 16px + left border 1px `--border` + pad-left 10px |
| Topbar | height **52px**; title fs 14px/700; date fs 10px (hidden ≤900px) |
| Buttons | `md` **30px** · `sm` **26px** (pad 0 9px, fs 10px) · `lg` **36px** (pad 0 16px, fs 12px); radius-sm; disabled opacity .5 |
| Icon button (`btn-icon`) | square ~28px, ghost until hover |
| Inputs / Selects | height **28px**, pad 0 8px, fs 11px, bg `--bg-input`, 1px `--border`; focus = green border (+ focus-ring on chat input); textarea min-height 44px, resize vertical |
| Badge | height **18px**, pad 0 7px, radius **999px**, fs 9px/700 |
| Chip | height **22px**, pad 0 8px, fs 10px/600, radius-sm |
| Card | padding **10px**, radius **10px**, 1px border, `--shadow-sm` |
| StatCard | padding 8px 10px, **3px left rail** in tone, label 8px caps ls .08em, value **16px/700 tabular-nums**, sub 9px |
| Stat grid | 3-up, gap **8px** (variants `.three .four .five .six`) |
| Tables (`.tbl`) | fs **10px**; th 8px caps ls .08em, padding 6px 8px, bottom border `--border-strong`; td padding 6px 8px; `.num` right; `.desc` max-width 520px |
| Table grid (Tables screen) | `auto-fill minmax(330px, 1fr)`, gap 10px (≤900px → 2 col); occupied card gold border, final card blue border |
| Member grid | `auto-fill minmax(380px, 1fr)`, gap 10px; player card pad 10px |
| Tour grid | `auto-fill minmax(250px, 1fr)`, gap 10px (≤640 → 1 col) |
| Items layout | 2-col `minmax(340px,1fr) | minmax(300px,1fr)`, gap 10 (≤900 → 1 col) |
| Settings grid | `minmax(300px,360px) | 1fr | 1fr`, gap 10 (≤1200 → 2 col, ≤780 → 1 col) |
| Tournament detail grid | `minmax(340px,2fr) | minmax(300px,3fr)`; one-col after start |
| Bracket round column | min-width **210px**, gap 8; mobile ≤640 → **84vw** snap-scroll |
| Match card v2 | pad **7px 8px**, gap 6; slots rows pad 4px 6px gap 7; seed tag 8px caps min-width 14px; **score box 24×20px** fs 11/800; `.m-chip` fs 8 pad 1px 7px; live strip pad 5px 7px |
| Insight row | pad **7px 9px**, gap 8, fs 11 (compact: pad 5px 8px, fs 10.5, gap 6) |
| Team row | pad 8px 10px, gap 10px; avatar 24px |
| Live badge | pad 2px 9px, dot **6px**, fs 9/800 ls .09em (`.sm` pad 1px 7px fs 8) |
| Modal | max-height `calc(100vh − 40px)`, radius-lg, head pad 10px 12px, body pad 12px, foot pad 10px 12px; backdrop pad 16px, z-index **60** |
| Toast | top-right (top/right 12px), width `min(340px, 100vw − 24px)`, pad 8px 10px, **3px left tone bar**, slide-in .18s, dismiss **~3.5s**, z-index **100** |
| Toast wrap gap | 6px |
| Avatar | **24px** circle (initial fallback = first letter) |
| Support FAB | **46px** circle, right **18px** bottom **18px** (mobile 14/14), z-index 60 |
| Support panel | width **320px** (mobile: inset 12px), bottom 76px (mobile 70), msgs max-height **320px**; bot avatar 30px; bubbles max-width 86%, radius 12px (corner 3px) |
| Empty state | title fs 12px, hint fs 10px |
| Onboarding (402) wrap | max-width **980px**, center, gap 14px |
| Login card | centered, compact (same inputs/buttons) |
| Breakpoints | **1200** (settings 2-col) · **1100 / 900** (drawer nav, grids, hide topbar date) · **780** (settings 1-col) · **720** · **640** (bracket 84vw, tour 1-col, chat insets) · **560** (forms 1-col) |

## §28 MICRO-BEHAVIORS & COPY (chhote par zaroori details)

- **Timers**: live clocks tick every **1s** (`MM:SS`, `H:MM:SS` after an hour); tournament list re-polls every **20s** while any match is `table_live`.
- **Toasts**: server message shown verbatim when readable (Hinglish OK) — e.g. `Session confirmed · ₹260`, `Expense deleted · Chai`, `Only 3 Coca Cola left in stock`.
- **Storage keys** (`localStorage`): JWT token, active club id, theme. 401 → clear token → login screen.
- **CSV exports**: `rowdys-den-pnl-{YYYY-MM}.csv` · `rowdys-den-daily-{YYYY-MM}.csv` · `rowdys-den-stock-profit-{YYYY-MM}.csv` (columns: P&L sections / Date,Income,Expenses,Net,Running Balance / Item,Category,Qty Sold,Revenue,Cost,Profit + TOTAL row) · monthly sheet CSV same shape as sheet.
- **Numpad/qty**: item chips increment on tap, qty stepper inside chip; numeric inputs use `inputMode="numeric"`.
- **Search boxes**: due desk + players = name/phone live filter; master panel search = name/email/user-id/club-id.
- **Membership description component**: monthly sheet rows resolve plan names and render the **colored plan tags** inline (gold/blue/green).
- **Advance**: start-session advance follows club `defaultAdvance`; deducted at billing.
- **Stats**: `todayEarnings` = today's PAYMENT ledger sum (all sources incl. tournaments); sidebar stats + topbar badges refresh on the same consolidated `/data` load.
- **Support bot**: replies after **650ms typing indicator**; conversation in-memory; "✨ Help?" teaser hidden after first open.
- **Empty states**: every list has one (title + hint + optional lucide icon) in muted tones.
- **Skeleton/loader**: full-page loader (`Restoring session…`, `Loading club data…`), refresh icon spins during loads.
- **Seed safety**: `scripts/seed_demo.py` NOT idempotent — run once on a clean DB (or wipe `backend/.devdata/snapshot.json` first).
---

## §29 v3 FEATURE BATCH (2026-08) — 13 handy & manageable upgrades

Design language extends — **naahi koi redesign, naahi Flutter** (abhi). Sab
components seedha existing system (cards fs11, sheet `.tbl`, modal, chips,
tone rails) me banaye gaye hain.

### Money-integrity fixes (pahle padho — rule 1 pe asar)
1. **Mid-session advance = real ledger money.** `POST /sessions/{id}/advance
   {amount, mode:cash|upi|card}` turant **PAYMENT log** likhta hai (refType
   `frame`, refId None) taaki day-close/todayEarnings/revenue sheet exact
   rahe. Confirm pe advance **cash pool ke andar** settle hota hai
   (`cash_pool = paid_in + advance`), frame PAYMENT log sirf **ab-collected**
   portion (`cashUsed − advanceUsed`) ka; frame doc me `advancePaid`. Over-
   advance BILLING message me "extra ₹X held — refund manually" note. Session
   cancel WARNING bhi advance k aage warn karta hai.
2. **billingLock bricking fixed.** Lock ab **pure validations ke baad** aata
   hai (winners/losers resolve + member existence), warna galti pe (e.g. winner
   select na karna) session hamesha ke liye lock ho jata tha. Lock-time doc hi
   billing math ka source hai; lock ke baad resume-mila to unlock + "resumed"
   400.

### A — Counter-handy (5)
1. **Day Close screen** (`/day-close`, Admin group, staff→403): date picker;
   stat cards (Total Collected · Kharch · Net in hand · Pending Due); mode-wise
   cash/UPI/card/… + source-wise (frames/items/memberships/due/tournaments ×
   counts); expenses by category; ops snapshot (frames billed, table vs items,
   live tables); top-5 counter items (qty/revenue/profit via COGS); closing
   line card "drawer me ₹X hona chahiye" (green/red). Backend
   `GET /clubs/{id}/reports/day-close?date=YYYY-MM-DD` (bad date → 400).
2. **Print receipts (58mm).** Shared `ReceiptModal` + `frameReceipt()` /
   `itemBillReceipt()` adapters. Preview = white paper `.receipt` (232px ≈
   58mm, Courier). Print: `body.do-print` + portal `.print-root` (body level);
   `@media print` hides `#root`, shows receipt, `@page margin 3mm`, 58mm width.
   Entry points: final-bill confirm (auto-open), frames row 🖨 icon, item-bills
   row 🖨 icon, item bill counter pe create hote hi (auto-open).
3. **WhatsApp due reminder.** Due Desk row pe Remind → `wa.me/{digits}` prefilled
   Hinglish message (10-digit phone pe auto `91` prefix). No phone → disabled
   button with hint.
4. **Alerts bell (topbar, right of search icon; master pe hidden).** Red pulsing
   count badge; dropdown rows (tone rail): low stock vs per-item
   `reorderLevel` → /items; due-limit pressure (≥70% gold, ≥100% red) →
   /due-desk; premium plans expiring ≤7 din → /players. Empty state
   "Sab smooth chal raha hai aaj 👍".
5. **Global search (Ctrl/⌘+K + topbar 🔍).** Modal command palette (input +
   `Ctrl K` kbd chip): groups Go-to pages (staff-filtered) / Members
   (name+phone; due → `/due-desk?q=…`, else `/players?q=…`) / Tables / Menu
   Items / Item Bills (customer). ↑↓+Enter nav, row hover=hilite,
   auto-scroll-into-view. Pages consume `?q=` via `useSearchSeed()` hook (seed
   into local search + strip param). Staff sees only allowed pages.

### B — Owner-control (5)
6. **Data export & backup** (Settings ▸ card): Members / Frames / Item Bills /
   Expenses CSV (expenses button staff se hidden) + Full JSON backup
   (`rowdys-den-*-{YYYY-MM-DD}.csv|json`); shared `lib/csv.ts`
   (`csvEsc/downloadCsv/downloadJson/dateStamp`) — Finance CSV downloads bhi
   isi se.
7. **Session quick-actions** (occupied card): ghost row **[Advance | Note |
   Move]** above Stop. Advance modal (amount + mode Seg) → `/advance`; Note
   modal (textarea, 300) → `PATCH /sessions/{id}`; Move modal (free active
   tables select) → `/sessions/{id}/move` (rate+peak+minCharge re-resolve,
   timer original). Card pe advance green line + note muted line.
8. **Reorder level per item** — ItemModal field (default 5), stored
   `reorderLevel`; stock-pill `low` class, Insights stock scope aur alerts bell
   teeno `stockQty <= reorderLevel` pe.
9. **Utilisation & peak hours** (Finance screen, same month): per-table rows
   (frames · time busy · revenue · ₹/hr effective) + totals; top-3 peak-hour
   chips (frames+minutes) + staff-shift hint. `GET /reports/utilisation?month=`
   (staff→403): tables[], 24-hour histogram, peakHour.
10. **Frames date filter** — month input (blank = all time) + totals chips
    (count · billed · collected · due left) above history; works with search.

### C — Bade launches (3)
11. **PWA**: `public/manifest.webmanifest` (standalone, #0d0d0d, 192/512 +
    maskable), `public/sw.js` (`rowdys-den-v1`; static shell cache-first,
    `/api/*` kabhi cache nahi), register in `main.tsx` **PROD only**,
    index.html manifest+apple-touch+theme links. Icons: original 512 AI-art +
    PIL resize (192, 180 apple, 390-centred maskable).
12. **League format** (`format: "knockout"|"league"` on create — PATCH-locked):
    backend circle-method round robin (odd roster = ghost → bye fixtures),
    `_standings` (win 3 pts; tie: scoreDiff → wins → name), all fixtures
    played/bye ⇒ auto-complete (standings[0]=champion, [1]=runner-up, prizes
    auto-expensed). `_paid_summary` har response me standings attach karta.
    UI: create modal Format Select (edit pe disabled, "locked after creation");
    detail: Points Table `.tbl.standings` (leader row gold tint + crown when
    champion) + points-rule hint; fixtures same match-card v2 round columns
    (title "League Fixtures · N-player round robin"); Start btn "Make
    Fixtures"; list chips "league".
13. **Peak/off-peak pricing**: table rate pe `peakHourlyRate +
    peakStartHour/peakEndHour` (0–23, wrap-around). Backend `resolve_hourly()`
    — peak window me per-player rates ignore, session pe `peak: true`; move pe
    re-resolve. UI: TableModal peak fields (rate blank=off + from/to 0–23,
    same-hour/invalid → 400-kalak tooltip-toast), settings row "· peak
    ₹X/hr 18–23h", FreeCard effective rate + gold "peak till", OccupiedCard
    "peak rate" dark badge. Frontend mirrors via `peakWindowActive()` /
    `effectiveRate()` (display-estimate only).

### v3 measurements (extend, same language)
| Receipt paper | 232px screen / **58mm** print (Courier 11px), dash rules, brand fs 13/800 |
| Alerts panel | width **300px**, dropdown 8px below, z 55/56; count badge 14px pulsing red; rows left **3px tone rail** |
| Global search | modal 480px; list max-height 320px; row pad 7px 8px radius-sm, active = `--bg-hover` |
| QA row | 3 ghost btns flex-1, gap 4px, above Stop button |
| Standings leader | row `rgba(gold,.07)` + first-cell **3px gold rail** |
| Day-close line | card left 3px green/red rail |

Test count ab **168/168** (advance-ledger ×3, invalid-confirm regression ×2
milakar); routes 60+.

## §30 v3.1 PATCH — decimals, Excel/PDF, care & insights (2026-08)

1. **Decimal-exact billing (immutable rule).** Table amount = `(rate/60) ×
   minutes` rounded to **2 dp** (`money()`), min-charge se max. ₹280/hr ×
   1 min ⇒ **₹4.68? nahin — ₹4.67**, saved as-is. Same for tournament match
   charges. Frontend `calcTableAmount` mirrors (display estimates, server
   authoritative). Kabhi poori-rupee ceil mat karna.
2. **Exports = Excel + PDF, no CSV.** `lib/xlsx.ts` lazily imports SheetJS
   (split chunk) — har file client-side banti hai; MongoDB me **kuch store
   nahi hota**. Settings: All-in-one Excel (multi-sheet) + per-entity .xlsx +
   JSON backup. Finance: P&L/Daily/Stock .xlsx + P&L PDF. Admin monthly:
   Transactions+Per-day .xlsx + PDF. Day Close: Print/PDF closing slip.
   **PDF = browser print** — `PrintSheetModal` (A4 `.sheet` paper: brand head
   + `.sh-tbl` bordered tables + portal to `body.print-root`; `@page 3mm`)
   → "Save as PDF". 58mm `ReceiptModal` thermal print alag hai.
3. **Customer care (Rowdy Care) extended brain** — v3 topics: advances/
   move/notes, day close & drawer, Excel/PDF/backup principle, 58mm receipts,
   reorder levels, league & knockout, peak pricing, bell alerts, Ctrl K,
   PWA install, staff roles; quick chips updated.
4. **Smart Insights = pure rule engine (no AI, no API cost).** Rules = pure
   functions over `useClub().data` (+ month reports passed as props — Finance/
   Admin skreen khud fetch karke deti hai; warna card khud fetch karta hai).
   Har rule → `{scope, icon, tone, text}`; `scopes` filter + `max` cap +
   **severity ordering red>gold>blue>green**; data-refresh pe recompute.
   v3.1 rules: live estimate (2-dp), peak-window ending, 45-min-no-advance
   nudge, stuck Final Bills, out-of-stock (0) vs low (reorder), due
   concentration (top-3 ≥60%), today-vs-month-average (≥3pm), balance-sheet
   recv-vs-wallets, counter income share ≥25%, expense top-category + runrate,
   best day, expiring plans, due trackers, league standings leader/fixtures.
5. **Tournament detail title** `.section-title` jaisa (bahut bade page-title
   nahi); bracket inputs site-metric: table select **28px/11px**, score box
   **62×28px fs12/800**; round-col min-width **240px**.

## §31 v3.2 PATCH — gloves, 12h time, light-first layout (2026-08-07)

1. **Glove system (server-authoritative, frame-money me judta hai).**
   - `tables.rate.glovePrice ≥ 0` (0 = feature off). Settings → Table modal
     field "Glove price ₹/piece".
   - Start session: `gloveSeatIndexes` (0-based player seats). Backend stamps
     **price at start time** (baad me rate badle to running session pe asar
     nahi). Session doc `gloves[] = {playerId, label, memberId, price,
     returned:false}`.
   - `POST /sessions/{id}/gloves/return {playerId, returned}` — live YA
     stopped-unbilled dono pe; 404 unknown player; billingLock ke baad 400;
     same state pe idempotent no-op. INFO log "Glove returned", WARNING pe
     "back out again".
   - Billing: sirf **unreturned** gloves ka total `gloveCharges` `frameAmount`
     me **discounts ke BAAD** judta hai (glove charge kabhi discountable
     nahi). Frame doc me `gloves[]` + `gloveCharges`; bill message me
     "Gloves not returned +₹X (names)". Winner-correction re-bill me bhi
     glove charge zinda rehta hai. Cancelling = no charge (koi frame nahi).
   - UI: FreeCard pe per-seat glove chips (tap=assign), OccupiedCard pe
     gold=out/green=wapas chips (tap=toggle), FinalBill pe bhi toggle +
     bill-row "Gloves not returned (n)" + warn hint; thermal receipt +
     Frames history dono line dikhate hain.
2. **12-hour Indian time everywhere** — `formatHour(h)` / `formatHourRange`
   (4–5 PM, 11 PM – 12 AM) peak chips (Tables/Settings) + utilisation
   peak-hours (Finance) me. 24h sirf Settings ke hour-inputs me.
3. **Light mode default** (sidebar toggle se dark). `index.html`
   `data-theme=light` + theme-color #f4f5f7.
4. **Layout v3.2** — topbar se title HATAYA; `.page-title` ab page content
   ke andar (master route chhodkar). **Admin = dropdown** (chevron;
   current section pe auto-open + active tint). **Item Bills tab nahi** —
   Item Billing screen ke andar history icon se. **Today/Due chips**
   active-club switcher ke theek niche (`.side-chip green/red`).
5. **Estimate label samajhdar** — "≈ ₹60 ab tak · 1m chal raha" (sirf
   "≈ ₹60 (1m)" nahi).
6. **Mobile fit** — ≤560px pe stat-cards chote (pad 6×8, value 13.5px),
   card pad 8px, timer 22px; scroll/rubber-band pe background uniform
   (`html{background:var(--bg)}` + `overscroll-behavior-y:none`); chat
   widget pehle se pure CSS-vars (dono theme) — ab default light me bhi
   ekdum aligned.
7. **Insights placement** — Monthly Revenue me Transactions ke UPAR; ab
   Frames aur Day Close pe bhi compact cards.
Tests **184/184** (gloves ×12 naye), routes 62.

---

## §32 v3.3 PATCH — walkthroughs, English UI, profile & mail (2026-08-07)

Batch bada tha, isliye point-by-point:

1. **Onboarding Walkthroughs (whole app).**
   - `frontend/src/components/Walkthrough.tsx` — portal-based 12-step
     spotlight tour: route nav auto (`route` field), selector locate
     (`sel:`) poll/retry, `scrollIntoView`, scroll/resize pe re-measure,
     dim overlay + spotlight ring + tip card, Esc/arrows keyboard,
     Skip/Back/Next/Finish, edge pe centered-card fallback.
   - `localStorage['tourDone']` set hone par auto-start nahi hota;
     sidebar **Tour** button (Compass, `.side-tools` me teeno side-by-side:
     Dark | Refresh | Tour) se kabhi bhi replay.
   - Auto-start sirf `user && club && !tourDone && role!=='master'` pe,
     login ke 700ms baad. Master Admin ko tour nahi (wo alag duniya hai).
   - Target selectors Build-time verify list: `.club-switch`, `.side-chips`,
     `.nav`, `.grid-stats`, `.table-grid`, `.card.insights`,
     `[data-tour="t-search"]`, `.alerts-wrap`, `.side-tools`, `.support-fab`.

2. **UI language rule (FINAL):** puri website **English**. SIRF teen jagah
   Hinglish rakhi gayi hai — (a) **Smart Insights** msg-tone lines
   (`InsightsCard.tsx`), (b) **Rowdy Care** chat (`SupportChat.tsx`),
   (c) **wa.me reminder** deep-link text (`DueDeskScreen.tsx` —
   member ke WhatsApp pe jaata hai, UI me render nahi hota). Sweep
   ~70+ strings across 18 components. Naya likhte waqt ye rule todo mat.
   ⚠️ **Superseded by §36 (v3.7):** (c) bhi English ho gaya — Hinglish ab
   SIRF (a)+(b); mail templates, wa.me reminder, errors — sab English.

3. **Notification bell sabke liye:** header me `AlertsBell` wapas —
   ab `{club && <AlertsBell />}` (staff/co-owner bhi dekh sake).

4. **Sidebar order (FINAL):** ...Tables→Logs, Settings, **Admin dropdown**,
   **Master Admin** — sabse NICHE. Search+bell header me; `.side-chips`
   (Today green / Due red) club-switcher ke niche. ⚠️ §36-39 (v3.7-3.9):
   Settings aur Admin dropdown ke beech teen info pages aaye — **Human
   Support** (`/support`), **Privacy & Policy** (`/privacy`), **Terms &
   Conditions** (`/terms`).

5. **"Authentication required" settings-save bug — fixed & hardened.**
   - Root-cause class: bada base64 logo body proxy pe fake-401 banata tha;
     frontend `api()` kisi bhi 401 pe token clear + `auth:unauthorized`
     dispatch karta — chained doosra call headerless jakar "Authentication
     required" dikhata tha.
   - Fix: (a) logo pick pe canvas downscale **≤420px PNG** (Settings);
     (b) `api.ts` 401 message friendly — "Your session expired — please
     sign in again"; (c) `ClubContext.mutate` 401 pe duplicate toast skip.
   - Backend curl-verified clean: fresh token → PATCH
     `/api/clubs/{id}/settings` = 200, back-to-back 200.

6. **Login Accounts me phone + location.**
   - `users` doc me `phone`/`location` fields; dev-login naye account pe
     accept karta hai.
   - **`PATCH /api/auth/me`** `{name?, phone?, location?}` — self-service;
     Settings screen me **My Profile** card (pehla card settings-grid me).
   - **Master Admin → Manage user pop-up** me Phone/Location bill-rows.
   - types: `AppUser.phone?/location?`; `AuthContext.updateProfile(body)`.

7. **Email system (`backend/app/mail.py`) — send + record, kabhi crash nahi.**
   - `send_and_record()` never-raises. SMTP envs (`SMTP_HOST/PORT/USER/
     PASSWORD/MAIL_FROM`, 587 STARTTLS / 465 SSL) — bina SMTP_HOST ke mail
     **`mailouts` collection me record-only** (`sent:false,
     error:"dev: SMTP not configured (recorded only)"`).
   - Templates (dark-branded HTML, English + 1 Hindi line):
     `tpl_subscription` (trial/pending/active), `tpl_plan_sold`,
     `tpl_balance_notify`, `tpl_plan_expired`.
   - Triggers: subscription select (welcome), Master Admin status-change,
     member plan sale (`_sell_plan` ab `club` param leta + `expiryMailSentAt`
     pop karta hai), **Notify button** → `POST
     /clubs/{cid}/members/{mid}/notify {channel:'email'}` (email na ho to
     400 readable), aur **expiry sweep** `sweep_expired_memberships(db, club)`
     har `/data` load pe — idempotent `expiryMailSentAt` flag se, WARNING log.
   - Master Admin dashboard: **Emails Sent / Recorded** card — apna alag
     `<Card>` All-Clubs ke baad; route `GET /api/master/mailouts`
     (latest 100, html stripped, master-only). Type `Mailout` added.
   - **`MemberPatchIn.planExpiresAt`** (ISO date/datetime) — admin override/
     extension; `_norm_expiry_iso` `...Z` format me normalize karta hai taaki
     lexicographic `$lt` sweeps theek rahen; date hilne pe `expiryMailSentAt`
     re-arm (dobara expire ho to ek aur mail). Invalid date → 400 readable.
   - Members pe `email` field pehle se tha; player-card edit dialog me +
     master manage pop me dikhta hai.

8. **Players card pe Notify button** — `.pc-footer` 4-column grid
   (Mail icon): email hai to balance/pass mail fire + toast; nahi hai to
   readable error toast ("add the email id on the player card first").

9. **Refresh + Dark-mode** sidebar me **side-by-side** row (`.side-tools`,
   `.tool-btn` flex:1 bordered) — Tour button teesra.

Tests **199/199** (planExpiresAt patchable/bad-date/re-arm ×3 naye), routes
63+, live-verify 21/21 green (profile, plan-sale mail, notify, expiry
sweep ×idempotent, settings 401-cascade check).

---

## §33 v3.4 PATCH — mobile responsiveness pass (2026-08-08)

13-point mobile audit se aaya; desktop design bilkul same rakha (sab
overrides cascade ke END me, ek hi v3.4 block me — global.css):

1. **3-card stat sections → mobile pe bhi ek row** (3×1fr, `!important`,
   labels nowrap+ellipsis). **4/5/6-card grids untouched** (2-col rahegi).
2. **Rowdy Care Help button** — desktop same. Ab sirf problem-solver:
   z-index modal (60) se neeche (fab 45 / panel 59) → kisi bhi modal ke
   UPAR kabhi nahi aayega. Mobile (≤640px) pe **right-edge slim vertical
   tab** (30×54px, screen center-right, `translateY(-50%)`) → bottom ke
   Save/Collect/Clear buttons se hamesha door. Open hone pe **full-width
   bottom sheet** (68vh, z61). `support-hello` bubble mobile pe hidden.
3. **Notification bell panel mobile** — fixed full-width sheet (left/right
   8px, top 54px, max-height 62vh, inner scroll); sub-text wrap allowed.
4. **Tables swipe-to-scroll** — mobile pe `.table-scroll .tbl` min-width
   520px + negative-margin bleed (`-8px`) so edge-to-edge swipe; desc cells
   min-width 150px + wrap. Master Admin emails/Finance per-day/Admin sheets
   sab isse theek.
5. **Revenue → Transactions**: `tbl.tx-tbl` desc col min-width 200px
   (desktop 340px) — 1–2 line content padho, ellipsis nahi.
6. **Expenses (All + Tournament)**: `exp-title`/`exp-note` columns mobile
   150/170px, desktop 230/260px; form ka Title field full-row span.
7. **Due Desk Remind** → mobile pe card ke **top-right corner** absolute;
   actions full-width neeche. Desktop same.
8. **Tournaments** — Bracket card **tabhi dikhe jab players added** ho
   (`(t.participants?.length ?? 0) > 0 || started`) — desktop+mobile same.
   Match cards ab **site `.card` tokens** pe (bg-elevated, radius, shadow,
   10px pad); selects/inputs shared `.input/.select` hi (28px); dead `v2`
   class hata diya. Mobile pe rounds horizontal snap-scroll.
9. **Master Admin → All Clubs** rows `.ma-clubs` scroll container (rows
   min-width 680px) — slide karke dekho, layout nahi tootta.
10. **Club Settings save error — final hardening:** name/logo PATCH sirf
    tab jab change ho; billing-settings PATCH uspe dependent nahi (photo
    fail to bhi settings save). >1.4MB logo pre-flight reject (readable
    toast). api.ts me friendly messages: 413 "Request too large", 429,
    502/503/504 "Server is waking up" (Vercel cold start).
11. **Day Close**: heading se "hona chahiye" hataya (English rule); cash
    line ab sach — **cash collected − expenses = drawer cash** + UPI/card
    alag statement-match number. Badge: "drawer healthy/short".
12. **Menu rows mobile wrap** (Table Pricing / plans rows shrink nahi).
13. **English leftovers**: Tournaments `score only — bina table timer ke` →
    "score only — no table timer"; entries hint pure English.

`.match-card` hover/`playable` green border same. Walkthrough/tour,
Insights Hinglish, wa.me message — design ke hisaab se untouched.
Tests **199/199**, lint 0, build clean.

---

## §34 v3.5 PATCH — title refresh, bracket polish & sheet mobile (2026-08-08)

Round 2 mobile+UX polish (sab overrides global.css ke END me — desktop same):

1. **Tournament bracket = site card design, full width.** `.bracket` ab
   responsive grid (`grid-auto-flow: column; auto-columns: minmax(240px,1fr)`)
   — desktop pe rounds side-by-side FULL WIDTH; mobile pe 1fr stack (snap
   scroll hata diya). `.m-row` strips `bg-input` → **`bg-muted`** (site ke
   soft rows jaisi); `.m-live` timer red-dashed box → **solid soft red card**
   (radius+soft border). Score inputs/table select same global `.input/.select`
   (28px). Detail header: [← icon] [name] aur meta line name ke NICHE.
2. **Har page ke title row me Refresh button** — Layout me `.page-title-row`
   (title + spin-refresh icon, `useClub().refresh`). Owner-side saari screens
   ke alag-alag stray refresh buttons HATA diye (Admin/DayClose/Expenses/
   Finance/Team) — Master Admin apna header search+refresh waisa hi.
3. **Title↕subtitle gap tight** — `.page-title` margin 8px → 3px (dono views).
4. **Help tab thoda niche** — mobile right-edge tab `top: 62%`.
5. **Page navigation pe auto scroll-to-top** — Layout `location.pathname`
   effect se `<main>` + window dono top (fresh page har baar).
6. **Activity Logs mobile** — `.logs-filter`: tabs ≤46% scroll, search box
   flexes; ≤460px pe search apni full row. Ab screen edge se nahi Ubharta.
7. **A4 sheets (Monthly/Day-Close PDF)** — mobile preview: header column
   stack (brand upar, title left-aligned full line — "Day Close — 2026-08-08"
   ab tootta nahi), sheet padding 14, `.sh-scroll` wrapper har SheetTable ke
   ird-gird (wide tables SWIPE hoti hai, clip nahi), sheet margins bleed.
   **Monthly print title = sirf `Monthly Revenue — 2026-08`** (meta sub
   blank); Day Close ke niche week+date waisi. Print bill puri English
   ("Pending due sab milakar" → "Total pending due (all members)").
8. **Day Close closing card mobile** — badge ("drawer healthy") + "Back to
   Today" button `.dc-side` me vertical stack (upar-niche).
9. **Due Desk Remind** top-right exact (8px inset), absolute — confirm.
10. Loading-state hygiene: hataye gaye refresh buttons ke saath unused
    `loading` destructures bhi saaf (build+lint 0).

Tests **199/199**, lint 0 warnings, build clean.

---

## §35 v3.6 PATCH — 8-ball loader, human-support contact & settings restructure (2026-08-08)

Owner hand-edits + naya support-contact feature (sab CSS overrides global.css ke
END me, v3.6 block — desktop untouched):

1. **"Loading club data…" text → bouncing 8-ball mascot.** `ui.tsx` me naya
   `EightBallLoader` (CSS-only: `.eightball` black gloss ball + white 8 patch +
   `eb-bounce`/`eb-shadow` keyframes). `FullLoader` ab ball dikhata hai (label
   optional, default blank — koi text nahi). Layout ka club-data loader bhi same.
2. **Master Admin pe bhi upr title + refresh.** Layout ka `.page-title-row` ab
   master route pe bhi render hota hai (title `Master Admin`). Master page ka data
   ClubContext me nahi hota, isliye refresh = window events: Layout click pe
   `rd:refresh` dispatch karta hai, MasterAdminScreen listen karke `load()` chalata
   hai aur khatam hone pe `rd:refresh-done` — tab tak title icon spin rehta hai.
   Master screen ke andar wala alag refresh icon HATA diya (duplicate). Internal
   `loading` → `[, setLoading]`.
3. **Human-support contact — Master Admin se configurable.** Naya platform
   collection + router:
   - `GET /api/platform/support` (koi bhi signed-in user) → `{email, phone}`
     (doc na ho to first MASTER_ADMIN_EMAILS fallback).
   - `PATCH /api/platform/support` (sirf master) — email format + phone
     digits validate, phone auto-clean (`+91 98290-12345` → `+919829012345`);
     doc id `support` (upsert). 400 readable on bad input.
   - MasterAdminScreen me naya **"Human Support Contact"** card (email+phone
     fields + Save) — Emails card ke upar.
   - **Rowdy Care ke "Human se baat" jawab me ab yahi email/phone** aata hai
     (pehle hardcoded `master@rowdys.dev` placeholder tha) — `/platform/support`
     mount pe load hota hai.
4. **Side me doosra support tab (phone).** Green chat tab ke upar gold-bordered
   ➕ phone tab: desktop pe 40px circle (care FAB ke upar, bottom 74px), mobile pe
   right-edge slim tab (care tab ke 62px niche, `top: calc(62% + 62px)`). Kholne pe
   **contact sheet**: Call (`tel:`), WhatsApp (`wa.me/<digits>`), Email
   (`mailto:`) — sirf wahi rows jo Master ne set kiye hon; kuch set na ho to
   empty-state hint. z-index 62 (chat panel 59/61 se upar, modal 60 ke context
   me safe).
5. **Tumhare hand-edit CSS as-is applied:**
   - `.settings-grid` desktop = clean **2 columns** (`minmax(300,360) 1fr 1fr` →
     `1fr 1fr`; ≤1200 2col, ≤780 1col).
   - Mobile **due-remind exact corner**: `top: 3px !important; right: 3px
     !important`, `.due-row` ka padding-top hack hata diya.
   - `.page-title-row` margin 2px → 0 (title-subtitle gap aur tight).
   - Settings page: dark tokens same (wo pehle se workspace me the).
6. **SettingsScreen layout = tumhara pasted structure as-is:**
   - Left col: **My Profile + Club Settings**; Right col: **Table Pricing +
     Membership Plans + Data Export** (each col = grid wrapper, gap 10, cards
     stretch nahi — `align-items: start`).
   - Profile card ke Save button apni hi grid row me (`1fr auto` span),
     Club Settings ka Save full-width grid span, table rows me rate line slim
     (per-player/peak breakdown comment-out — sirf hourly · min · glove),
     action buttons ek flex `<div>` me grouped.
   - Club-data load + onboarding "Loading plans…" dono ab same 8-ball (`FullLoader`).
7. **Tables page bottom margin 15px.** `.table-grid { padding-bottom: 15px }` —
   sirf tables page (grid scoped hai). Last table card screen-edge se chipakta
   nahi.
8. **Club settings IMAGE UPLOAD "authentication error" — ROOT CAUSE + FIX.**
   Asli wajah do cheezein thi: (a) `mutate('')` ka URL `/clubs/{id}/` ban raha
   tha (trailing slash) — FastAPI **307 redirect** deta hai aur Vercel/proxy
   redirect follow karte waqt **Authorization header drop** kar deta hai →
   backend `_unauthorized()` ("Authentication required") — logo ki lambi base64
   body ke saath yeh zyada dikh raha tha; (b) bohot badi image ka base64 payload.
   Fix: (a) ClubContext.mutate me path join — `/${path}` sirf jab path non-empty
     (comment ke saath, future regression rokne ke liye); (b) logo compressor
     pehle se 420px/downscale (≤1.4MB pre-flight guard) — dono mila ke save ab
     clean. Frontend 401 ko friendly "Your session expired — please sign in
     again" map karta hi hai.
9. **Sidebar me version + credit.** Nav user row ke niche `.side-credit`
   (border-top): green `🎱 v3.6.0` badge + `Powered by Rowdy's Den`. Version ek
   jagah: `src/lib/version.ts → APP_VERSION` (sidebar + docs yahi se).
10. **e2e = 204 checks** (199 → +5): support GET owner, master PATCH save
    (+phone cleaning), owner read reflects, owner PATCH → 403, bad email → 400
    readable. §20/§21/§24 counts sync (15 collections incl
    `platform_config`+`mailouts`, 62 routes incl platform group, 204 checks).

Tests **204/204**, lint 0 warnings, build clean (`index-DpNfoG0i.js` /
css `index-BU_B9yw8.css`).

## §36 v3.7 PATCH — all-English sweep, Human Support sidebar tab, badge cleanup (2026-08-08)

1. **UI language rule TIGHTENED (FINAL — §32 rule supersede):** Hinglish
   msg-tone ab SIRF do jagah — (a) **Smart Insights** (`InsightsCard.tsx`),
   (b) **Rowdy Care** chat (`SupportChat.tsx`). Baaki har user-facing jagah
   **English**:
   - `DueDeskScreen.waRemindUrl` ka WhatsApp text: *"Hello {name}, a friendly
     reminder from {club} — your due of ₹X is still pending. Please clear it
     at the counter whenever convenient. Thank you! 🎱"*.
   - ReceiptModal footer hint → *"Works on both thermal (58mm) and regular
     A4 printers."*
   - Master Admin "Human Support Contact" card hint + save toast English.
   - Backend `PATCH /platform/support` phone-400 → *"That phone number
     doesn't look right — digits only, with country code"*.
   - **`mail.py` ke saare templates English-only** — subjects ("Trial
     started ·…", "Subscription request received ·…", "Membership started
     ·…", "Your account summary ·…"), headings ("Hi/Congrats {name} — …🎉✅⏳🎱📋⏰"),
     rows ("Due pending" / "No due — all clear ✅" / renewal & summary lines)
     aur default footer *"Your club's accounts, in one place — zero hassle."*
     Code comments me Hinglish rehne di (dev-facing, UI nahi); emojis
     headings me rakhe (language rule ka hissa nahi).
2. **Human Support: floating phone tab REMOVED → sidebar tab.** Right-bottom
   gold phone tab + uska contact sheet `SupportChat.tsx` se poora hataya:
   `altOpen` state, `waNumber` computation, `{altOpen && …}` panel JSX,
   `.support-fab.support-alt` button, aur `Phone/Mail/MessageCircle` imports —
   sab saaf. Rowdy Care chat + `/platform/support` fetch intact (botReply ko
   contact chahiye rehta hai — "human se baat" branch).
3. **Nayi component `src/components/HumanSupport.tsx`** — English contact
   sheet. Layout ke nav me **Settings ke theek niche** `<button className=
   "nav-item nav-support">` (Fragment wrap, Headset icon, "Human Support";
   har role ko dikhta hai — staff bhi; click → `setSupportOpen(true)` +
   mobile drawer close). Panel har open pe fresh `GET /platform/support`
   (silent catch, alive-guard), **Esc** + transparent `.hs-backdrop` click se
   band. Header = Headset avatar + "Human Support" / "Talk directly to the
   Master Admin"; rows sirf jo set ho: **Call us** (`tel:`), **WhatsApp**
   (`wa.me/{digits}`), **Email** (`mailto:` + subject "Rowdy's Den — support");
   empty state *"No contact set yet — the Master Admin can add one from the
   Master Admin panel."* Row shells reuse v3.6 `.support-alt-row` /
   `.support-alt-empty`. Naya order: …Settings → **Human Support** → Admin ▾ →
   Master Admin (Admin + Master Admin ab bhi sabse niche).
4. **CSS v3.7 block (global.css, sabse end):** `.human-support-panel` desktop
   `left: calc(var(--sidebar-width) + 14px); bottom: 92px; z-index 61`
   (sidebar ke bagal pop), `.hs-backdrop` z-60; `@media (max-width: 900px)`
   bottom sheet (`left/right: 8px; bottom: 8px`). Purane `.support-fab.support-alt`
   / `.support-alt-panel` rules v3.6 block me history ke liye chhode — koi
   element use nahi karta (CSS comment me ye note likha hai).
5. **Rowdy Care "human se baat" branch pointer:** "Side me phone wala tab…"
   → *'Sidebar me Settings ke neeche "Human Support" tab hai — wahan se call,
   WhatsApp ya email ek tap pe.'* (chat ke andar Hinglish allowed — rule ke
   mutabik). SupportChat ka docstring/comment bhi sync: contact sheet ab
   `HumanSupport.tsx`.
6. **Walkthrough Rowdy Care step** body me + *"Need a human? Sidebar → Human
   Support (below Settings) has call, WhatsApp & email."* Selector list
   unchanged (`.support-fab` ab bhi single main tab hai — duplicate FAB match
   ka issue khatam).
7. **Sidebar badge se 🎱 hataya:** `.side-credit-badge` ab plain `v{APP_VERSION}`
   (`🎱 v3.6.0` → `v3.7.0`); "Powered by Rowdy's Den" line waisi hi.
8. **Version bump → `APP_VERSION = '3.7.0'`** (`src/lib/version.ts`, comment
   trail ke saath).
9. **Counts unchanged:** koi route/collection/test-add nahi — §20 = **15
   collections**, §21 = **62 routes**, §24 = **204 e2e checks** (sab same).
   Live smoke **10/10** (support GET/PATCH/403/400/phone-clean/no-auth-401/
   trailing-slash-no-307/dev-login). Build `index-CTVEroXa.js` + css
   `index-CB3538s-.css`, lint 0 warnings.

Tests **204/204**, lint 0 warnings, build clean (`index-CTVEroXa.js` /
css `index-CB3538s-.css`).

## §37 v3.8 PATCH — Human Support + Privacy & Policy as real pages (2026-08-08)

1. **Human Support ab full PAGE (`/support`)** — v3.7 ka sidebar-popup
   supersede. Nayi `src/components/SupportScreen.tsx` (English-only, rule ke
   mutabik), 3 cards narrow column me (`.info-page`, max-width 640):
   - **"Talk to the Master Admin"** — mount pe `GET /platform/support`
     (alive-guard + `loading` flag); contact ho to `.contact-sheet` wrapper me
     rows (v3.6 `.support-alt-row` reuse): **Call us** (`tel:`), **WhatsApp**
     (`wa.me/{digits}`), **Email** (`mailto:` + subject "Rowdy's Den —
     support"); dono empty ho to `EmptyState` ("Master Admin → Human Support
     Contact se add hoga").
   - **"Fastest answers — Rowdy Care"** — green btn **"Open Rowdy Care chat"**
     jo `window.dispatchEvent(new Event('rd:care-open'))` karta hai +
     Ctrl K tip. SupportChat me naya `rd:care-open` listener → `setOpen(true)
     + setSeen(true)` (master-refresh `rd:refresh` pattern ke jaisa).
   - **"Common questions"** — 5 static FAQ tiles (`.faq-list/.faq-item/
     .faq-q/.faq-a`): subscription lock, session expired, club limit, staff
     finance access, data deletion.
2. **Privacy & Policy page (`/privacy`)** — nayi `src/components/
   PrivacyScreen.tsx`: header card ("Last updated: 8 August 2026" +
   plain-words intro) + 8 numbered cards: (1) **What we store** (Google
   profile sans password / club data incl member phones-emails / platform
   data), (2) **How it is used** (sirf app chalane ke liye; transactional
   mail; WhatsApp sirf user-tap pe; **no selling, no ads, no marketing**),
   (3) **Cookies & local storage** (no tracking cookies; sirf session token,
   theme, tour flags), (4) **Services we rely on** (Google, MongoDB Atlas,
   Vercel, SMTP, WhatsApp links), (5) **Club owners' responsibility** (member
   data consent; staff = operational only), (6) **Retention & deletion**
   (Settings export; deletion via registered-owner email to Master Admin;
   link → `/support`), (7) **Security** (Google OAuth verified server-side,
   expiring session tokens, server-side money math, HTTPS), (8) **Changes &
   contact**. Typography: naye `.policy-list` (10.5px, gap grid) /
   `.policy-note`; internal links `.info-page a` green.
3. **Sidebar NAV (Layout.tsx)**: v3.7 ka special `nav-support` button +
   `supportOpen` state + Fragment injection + `HumanSupport` popup mount —
   **sab hata diya**, map wapas plain NavLink. `HumanSupport.tsx` **file
   deleted**. NAV array me Settings ke theek baad do normal entries:
   `{ to: '/support', label: 'Human Support', icon: Headset }` aur
   `{ to: '/privacy', label: 'Privacy & Policy', icon: ScrollText }` — title
   row + active states automatic (`current?.title`); har role ko dikhte hain
   (staff bhi — adminOnly sirf Admin group ka). Order: …Settings → **Human
   Support** → **Privacy & Policy** → Admin ▾ → Master Admin.
4. **Routes (App.tsx)**: `/support` + `/privacy` Layout ke andar wired —
   koi AdminOnly guard nahi (sabke liye open info pages).
5. **Global Search (Ctrl K)**: QUICK_PAGES me 2 entries add — "Human
   Support · contact" (`support help contact master admin call whatsapp
   email`) aur "Privacy & Policy" (`privacy policy data legal deletion`),
   dono `staffOk: true`.
6. **CSS**: v3.7 block ke dead popup rules (`.human-support-panel`,
   `.hs-backdrop`) **remove** (v3.8 ne popup hi hata diya; comment me
   supersede-note). Naya **v3.8 block** end me: `.info-page`,
   `.contact-sheet`, `.faq-list/.faq-item/.faq-q/.faq-a`, `.policy-list`,
   `.policy-note`, `.info-page a` — desktop layout se koi purana rule chhua
   nahi.
7. **Rowdy Care human-branch** pointer "tab" → **"page"**; SupportChat ka
   contact-fetch comment ab SupportScreen point karta hai. Master Admin
   "Human Support Contact" card ka hint ab bhi sach (sidebar tab = page).
   Walkthrough ka Human Support mention ab bhi valid.
8. **Backend untouched** — koi route/collection/test change nahi: §20 = **15
   collections**, §21 = **62 routes**, §24 = **204 e2e checks** (sab same,
   re-run verified). Version bump → `APP_VERSION = '3.8.0'`.

Tests **204/204**, lint 0 warnings, build clean (`index-CXjTuuCG.js` /
css `index-ClMzeLiZ.css`).

## §38 v3.9 PATCH — sidebar scroll fix + Terms & Conditions page (2026-08-08)

1. **Sidebar scroll bug (owner ke screenshots se pakda):** chhoti screens pe
   POORA sidebar up-down slide ho raha tha — brand / club switcher / Today-Due
   chips / Dark-Refresh-Tour / profile / credit sab tabs ke saath ghisak
   jaate the. Reason: `.nav` pe `overflow-y: auto` tha par koi flex height
   nahi, to lambi tab-list sidebar ko hi stretch kar deti thi (fixed box ka
   content overflow). Fix (v3.9 CSS block):
   - `.sidebar { height: 100vh; height: 100dvh; overflow: hidden }` — poora
     sidebar kabhi scroll nahi; 4 pinned regions (brand, club switcher,
     tools, profile, credit) hamesha visible.
   - `.nav { flex: 1 1 auto; min-height: 0; overflow-y: auto;
     overscroll-behavior: contain; scrollbar-width: thin }` + subtle 5px
     webkit thumb — **sirf tab list scroll hoti hai** jab tabs zyada ho
     (Admin children khulne pe bhi). `-webkit-overflow-scrolling: touch` bhi
     dala tha — CSS minifier ise strip kar deta hai; modern iOS momentum
     default hai, aur `overscroll-behavior: contain` body chaining rokta hai.
   - `.side-stats-spacer` (margin-top:auto) ab redundant par harmless —
     chhora hua (nav flex:1 sab free space kha jata hai, spacer margin 0 ho
     jata hai).
2. **Terms & Conditions page (`/terms`)** — nayi `src/components/
   TermsScreen.tsx` (English-only; v3.8 `.info-page` / `.policy-list` /
   `.policy-note` reuse, zero naye classes): header card ("Last updated: 8
   August 2026" + intro link → `/support`) + 10 numbered cards: (1) **The
   service** (kya hai — server-computed/locked amounts, screens estimates),
   (2) **Accounts & roles** (owner apne club+staff ka zimmedar; Master Admin
   = plans/access only), (3) **Subscription & billing** (trial; activation
   sirf payment confirm pe; 402 lock me data safe; plan limits; fees
   non-refundable), (4) **Your data** (ownership + export; link → `/privacy`),
   (5) **Acceptable use** (lawful business, no scraping/cross-club access,
   member WhatsApp consent, abuse → suspension), (6) **Accuracy &
   responsibility** (club apni entries + tax/bookkeeping ka zimmedar; reports
   = aids, not audited statements), (7) **Availability & changes**
   (best-effort uptime), (8) **Suspension & termination**, (9) **Liability**
   ("as is"; no indirect losses; cap = last 3 months fees), (10) **Governing
   law & contact** (India · Jaipur, Rajasthan jurisdiction; contact via
   `/support`).
3. **Wiring**: NAV me Privacy ke baad `{ to: '/terms', label: 'Terms &
   Conditions', icon: FileText }` (staff ko bhi dikhta hai); App route
   `/terms` (no AdminOnly guard); GlobalSearch entry "Terms & Conditions"
   (`terms conditions agreement legal liability`, staffOk). Order ab:
   …Settings → Human Support → Privacy & Policy → **Terms & Conditions** →
   Admin ▾ → Master Admin.
4. **Backend untouched** — counts same: §20 = 15 collections, §21 = 62
   routes, §24 = **204 e2e checks** (re-run verified). Version →
   `APP_VERSION = '3.9.0'`.

Tests **204/204**, lint 0 warnings, build clean (`index-raVFrYpX.js` /
css `index-DyG8DJ4W.css`).
