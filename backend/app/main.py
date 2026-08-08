"""Rowdy's Den — Club Billing API (FastAPI application)."""
import asyncio
import traceback
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import get_settings
from .database import (
    close_client,
    dump_snapshot,
    ensure_indexes,
    get_db,
    is_dev_db,
    load_snapshot,
)
from .routers import (
    auth,
    clubs,
    expenses,
    frames_logs,
    items,
    master,
    members,
    plans,
    platform,
    sessions,
    subscriptions,
    tables,
    team,
    tournaments,
)
from .utils import fmt_money, now_iso, uid


async def _seed_auth_disabled(db) -> None:
    """Local auth-disabled mode: seed the default Rowdy's Den club if empty."""
    count = await db.clubs.estimated_document_count()
    if count:
        return
    now = now_iso()
    club = {
        "id": uid(),
        "name": "Rowdy's Den",
        "logo": None,
        "ownerUserId": None,
        "settings": {
            "winnerBonus": 0,
            "dueLimit": 500,
            "defaultAdvance": 0,
            "currency": "INR",
            "currencySymbol": "₹",
            "monthlyTableDiscount": 0,
        },
        "createdAt": now,
    }
    await db.clubs.insert_one(dict(club))
    for name, rate, order in (("Snooker", 240, 1), ("Pool", 180, 2)):
        await db.tables.insert_one({
            "id": uid(),
            "clubId": club["id"],
            "name": name,
            "active": True,
            "rate": {"hourlyRate": rate, "ratesByPlayers": {}, "minCharge": 20},
            "sortOrder": order,
        })
    await db.logs.insert_one({
        "id": uid(),
        "clubId": club["id"],
        "memberId": None,
        "memberName": None,
        "tag": "ADMIN",
        "message": f"Club seeded · {club['name']} · due limit {fmt_money(500)}",
        "type": None, "amount": None, "mode": None, "note": None,
        "refType": None, "refId": None,
        "createdAt": now,
    })


async def _snapshot_loop(db) -> None:
    """Periodically persist the dev DB so restarts never wipe demo data."""
    while True:
        await asyncio.sleep(5)
        try:
            await dump_snapshot(db)
        except Exception:
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    db = get_db()
    snapshot_task = None
    try:
        if is_dev_db():
            await load_snapshot(db)  # rehydrate before index creation
        await ensure_indexes(db)
        if settings.auth_disabled:
            await _seed_auth_disabled(db)
        if is_dev_db():
            snapshot_task = asyncio.create_task(_snapshot_loop(db))
    except Exception as exc:  # Mongo not reachable yet — serve /health anyway
        print(f"[rowdys-den] WARNING: startup DB setup failed: {exc}")
    yield
    if snapshot_task is not None:
        snapshot_task.cancel()
    if is_dev_db():
        try:
            await dump_snapshot(db)  # final flush on graceful shutdown
        except Exception:
            pass
    await close_client()


app = FastAPI(
    title="Rowdy's Den — Club Billing API",
    version="1.0.0",
    lifespan=lifespan,
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ------------------------------------------------------------ error handling

@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    """Convert request validation failures into readable HTTP 400s."""
    messages = []
    for error in exc.errors():
        loc = ".".join(str(p) for p in error.get("loc", []) if p not in ("body", "query", "path"))
        msg = error.get("msg", "invalid value")
        messages.append(f"{loc}: {msg}" if loc else msg)
    return JSONResponse(status_code=400, content={"detail": "; ".join(messages) or "Invalid request"})


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    """Never leak stack traces — only a generic 500."""
    traceback.print_exc()
    return JSONResponse(status_code=500, content={"detail": "Unexpected server error"})


# ------------------------------------------------------------------- routes

@app.get("/api/health")
async def health():
    return {"ok": True, "service": "rowdys-den-api"}


@app.get("/")
async def root():
    return {"ok": True, "service": "rowdys-den-api", "docs": "/docs"}


app.include_router(auth.router, prefix="/api")
app.include_router(subscriptions.router, prefix="/api")
app.include_router(clubs.router, prefix="/api")
app.include_router(tables.router, prefix="/api")
app.include_router(members.router, prefix="/api")
app.include_router(plans.router, prefix="/api")
app.include_router(sessions.router, prefix="/api")
app.include_router(frames_logs.router, prefix="/api")
app.include_router(items.router, prefix="/api")
app.include_router(expenses.router, prefix="/api")
app.include_router(tournaments.router, prefix="/api")
app.include_router(master.router, prefix="/api")
app.include_router(platform.router, prefix="/api")
app.include_router(team.router, prefix="/api")
