"""Authentication, Google token verification, JWT sessions, access guards."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError

from .config import get_settings
from .database import get_db
from .utils import now_iso, parse_iso, uid

bearer = HTTPBearer(auto_error=False)

PROJECTION = {"_id": 0}


# ------------------------------------------------------------------- JWT

def create_access_token(user: Dict[str, Any]) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user["id"],
        "email": user.get("email"),
        "role": user.get("role"),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=settings.jwt_expire_days)).timestamp()),
        "iss": settings.jwt_issuer,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def _unauthorized(detail: str = "Authentication required") -> HTTPException:
    return HTTPException(status_code=401, detail=detail)


# ------------------------------------------------------- current user deps

async def get_current_user(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    db: AsyncIOMotorDatabase = Depends(get_db),
) -> Dict[str, Any]:
    settings = get_settings()

    # Local auth-disabled mode: everything runs as a synthetic admin.
    if settings.auth_disabled:
        return {
            "id": "local-admin",
            "email": "local@rowdysden.local",
            "name": "Local Admin",
            "picture": None,
            "role": "master",
            "active": True,
            "clubIds": [],
            "subscription": None,
            "authDisabled": True,
        }

    if creds is None or not creds.credentials:
        raise _unauthorized()
    try:
        payload = jwt.decode(
            creds.credentials,
            settings.jwt_secret,
            algorithms=["HS256"],
            issuer=settings.jwt_issuer,
        )
    except jwt.PyJWTError:
        raise _unauthorized("Session expired or invalid")

    user = await db.users.find_one({"id": payload.get("sub")}, PROJECTION)
    if not user:
        raise _unauthorized("Account no longer exists")
    if not user.get("active", True):
        raise HTTPException(403, "Account disabled. Contact Master Admin.")
    return user


async def require_master(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    if user.get("role") != "master":
        raise HTTPException(403, "Master Admin access required")
    return user


def deny_staff_admin(user: Dict[str, Any]) -> None:
    """Admin-area guard: staff accounts do operations, never money admin surfaces
    (revenue sheets, finance, expenses, team overview). Masters bypass; owners pass."""
    if user.get("role") == "staff":
        raise HTTPException(403, "Admin area — owner access required")


async def require_owner_billing(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Admin-area MUTATIONS: staff → 403 first; everyone else then passes the
    normal subscription gate (402). Use instead of require_subscription on
    surfaces staff must never touch even when they hold an active sub."""
    deny_staff_admin(user)
    if user.get("role") == "master" or user.get("authDisabled"):
        return user
    ok, reason = subscription_state(user)
    if not ok:
        raise HTTPException(
            402,
            f"Subscription inactive ({reason}). Billing is locked — contact Master Admin.",
        )
    return user


async def get_club_or_403(
    db: AsyncIOMotorDatabase, club_id: str, user: Dict[str, Any]
) -> Dict[str, Any]:
    """Load a club and enforce tenant access (master bypasses)."""
    club = await db.clubs.find_one({"id": club_id}, PROJECTION)
    if not club:
        raise HTTPException(404, "Club not found")
    if user.get("role") != "master" and club_id not in (user.get("clubIds") or []):
        raise HTTPException(403, "You do not have access to this club")
    return club


# ------------------------------------------------------------- subscription

def subscription_state(user: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """(active, reason). Only unexpired trial/active subscriptions pass."""
    sub = user.get("subscription")
    if not sub:
        return False, "no subscription selected"
    status = sub.get("status")
    if status not in ("trial", "active"):
        return False, f"status is {status or 'missing'}"
    exp = sub.get("expiresAt")
    if exp:
        try:
            if parse_iso(exp) <= datetime.now(timezone.utc):
                return False, "subscription expired"
        except Exception:
            return False, "invalid subscription expiry"
    return True, None


async def require_subscription(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Guard for club-scoped mutations. Master + auth-disabled bypass."""
    if user.get("role") == "master" or user.get("authDisabled"):
        return user
    ok, reason = subscription_state(user)
    if not ok:
        raise HTTPException(
            402,
            f"Subscription inactive ({reason}). Billing is locked — contact Master Admin.",
        )
    return user


# ------------------------------------------------------------ Google login

async def verify_google_credential(credential: str) -> Dict[str, Any]:
    settings = get_settings()
    if not settings.google_client_id:
        raise HTTPException(400, "Google sign-in is not configured on the server")
    try:
        info = google_id_token.verify_oauth2_token(
            credential, google_requests.Request(), settings.google_client_id
        )
    except Exception:
        raise HTTPException(401, "Google sign-in verification failed")
    if not info.get("email_verified"):
        raise HTTPException(401, "Google email address is not verified")
    return info


async def login_or_register(
    db: AsyncIOMotorDatabase,
    *,
    email: str,
    name: Optional[str],
    picture: Optional[str] = None,
    google_sub: Optional[str] = None,
    phone: Optional[str] = None,
    location: Optional[str] = None,
) -> Dict[str, Any]:
    """Upsert a user by Google subject/email; handles legacy club claiming."""
    settings = get_settings()
    email = email.strip().lower()
    now = now_iso()

    query = [{"email": email}]
    if google_sub:
        query.append({"googleSub": google_sub})
    user = await db.users.find_one({"$or": query}, PROJECTION)

    if user:
        if not user.get("active", True):
            raise HTTPException(403, "Account disabled. Contact Master Admin.")
        updates: Dict[str, Any] = {"lastLoginAt": now, "updatedAt": now}
        if name and name != user.get("name"):
            updates["name"] = name
        if picture and picture != user.get("picture"):
            updates["picture"] = picture
        if google_sub and not user.get("googleSub"):
            updates["googleSub"] = google_sub
        if email in settings.master_email_list and user.get("role") != "master":
            updates["role"] = "master"
        await db.users.update_one({"id": user["id"]}, {"$set": updates})
        user.update(updates)
        return user

    # ---- new account ----
    is_first_user = (await db.users.estimated_document_count()) == 0
    role = "master" if email in settings.master_email_list else "owner"
    user = {
        "id": uid(),
        "email": email,
        "name": name or email.split("@")[0],
        "picture": picture,
        "googleSub": google_sub,
        "phone": (phone or "").strip() or None,
        "location": (location or "").strip() or None,
        "role": role,
        "active": True,
        "clubIds": [],
        "subscription": None,
        "createdAt": now,
        "updatedAt": now,
        "lastLoginAt": now,
    }

    # Legacy migration: the very first account claims an existing unowned club
    # instead of creating an empty replacement.
    if is_first_user:
        legacy = await db.clubs.find_one({"ownerUserId": None}, PROJECTION)
        if legacy:
            user["clubIds"] = [legacy["id"]]
            await db.clubs.update_one(
                {"id": legacy["id"]}, {"$set": {"ownerUserId": user["id"]}}
            )

    try:
        await db.users.insert_one(dict(user))
    except DuplicateKeyError:
        user = await db.users.find_one({"email": email}, PROJECTION)
        if not user:
            raise HTTPException(500, "Could not create account")
    return user
