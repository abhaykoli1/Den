"""Auth routes: Google sign-in, development sign-in, current session."""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import (
    create_access_token,
    get_current_user,
    login_or_register,
    verify_google_credential,
)
from ..config import get_settings
from ..database import get_db
from ..models import DevLoginIn, GoogleLoginIn, ProfilePatchIn
from ..services import PROJECTION
from ..utils import now_iso

router = APIRouter(prefix="/auth", tags=["auth"])


def _session_payload(user: dict) -> dict:
    user = dict(user)
    user.pop("_id", None)
    return {"user": user, "token": create_access_token(user)}


@router.post("/google", status_code=200)
async def google_login(payload: GoogleLoginIn, db: AsyncIOMotorDatabase = Depends(get_db)):
    info = await verify_google_credential(payload.credential)
    user = await login_or_register(
        db,
        email=info["email"],
        name=info.get("name"),
        picture=info.get("picture"),
        google_sub=info.get("sub"),
    )
    return _session_payload(user)


@router.post("/dev", status_code=200)
async def dev_login(payload: DevLoginIn, db: AsyncIOMotorDatabase = Depends(get_db)):
    """Development-only email login (requires AUTH_DEV_MODE=true)."""
    if not get_settings().auth_dev_mode:
        raise HTTPException(403, "Development sign-in is disabled")
    extra: dict = {}
    if payload.phone or payload.location:
        # Only applied when a NEW account registers; existing logins stay untouched.
        extra = {"phone": payload.phone, "location": payload.location}
    fresh = await db.users.find_one({"email": payload.email.strip().lower()}, PROJECTION)
    user = await login_or_register(
        db, email=payload.email, name=payload.name, **({} if fresh else extra)
    )
    return _session_payload(user)


@router.get("/me")
async def me(user: dict = Depends(get_current_user)):
    user = dict(user)
    user.pop("_id", None)
    return user


@router.patch("/me")
async def update_my_profile(payload: ProfilePatchIn,
                            user: dict = Depends(get_current_user),
                            db: AsyncIOMotorDatabase = Depends(get_db)):
    """Phone/location (and display name) live on the LOGIN account — the same
    values Master Admin sees in the user Manage pop."""
    updates = {k: (v.strip() if isinstance(v, str) else v)
               for k, v in payload.model_dump(exclude_unset=True).items()}
    if not updates:
        user = dict(user)
        user.pop("_id", None)
        return user
    updates["updatedAt"] = now_iso()
    await db.users.update_one({"id": user["id"]}, {"$set": updates})
    fresh = await db.users.find_one({"id": user["id"]}, PROJECTION)
    return fresh
