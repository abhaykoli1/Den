"""Platform-wide support contact — the email/phone Rowdy Care's "Human se baat"
points to. Master Admin edits it; every signed-in user reads it."""
import re

from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import get_current_user, require_master
from ..config import get_settings
from ..database import get_db
from ..models import PlatformSupportIn
from ..services import PROJECTION
from ..utils import now_iso

router = APIRouter(prefix="/platform", tags=["platform"])

_DOC_ID = "support"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


async def _read_support(db: AsyncIOMotorDatabase) -> dict:
    doc = await db.platform_config.find_one({"id": _DOC_ID}, PROJECTION)
    email = ((doc or {}).get("email") or "").strip()
    phone = ((doc or {}).get("phone") or "").strip()
    if not email:
        # Sensible default before the master saves anything: first master email.
        masters = get_settings().master_email_list
        email = masters[0] if masters else "master@rowdys.dev"
    return {"email": email, "phone": phone}


@router.get("/support")
async def get_support(
    _user=Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Any signed-in user (owner/staff/master) reads the support contact."""
    return await _read_support(db)


@router.patch("/support")
async def patch_support(
    payload: PlatformSupportIn,
    _user=Depends(require_master),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    data = payload.model_dump(exclude_unset=True)
    updates = {}
    if "email" in data:
        email = (data["email"] or "").strip().lower()
        if email and not _EMAIL_RE.match(email):
            raise HTTPException(400, "That email doesn't look right — check it once")
        updates["email"] = email
    if "phone" in data:
        raw = (data["phone"] or "").strip()
        cleaned = re.sub(r"[^\d+]", "", raw)
        digits = cleaned.lstrip("+")
        if cleaned and not (7 <= len(digits) <= 15 and digits.isdigit()):
            raise HTTPException(400, "That phone number doesn't look right — digits only, with country code")
        updates["phone"] = cleaned
    if not updates:
        raise HTTPException(400, "Nothing to update — send email and/or phone")
    updates["updatedAt"] = now_iso()
    await db.platform_config.update_one(
        {"id": _DOC_ID}, {"$set": updates}, upsert=True
    )
    return await _read_support(db)
