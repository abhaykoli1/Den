"""Frame records (billing history + winner correction) and activity logs."""
from fastapi import APIRouter, Depends, HTTPException, Query
from motor.motor_asyncio import AsyncIOMotorDatabase

from ..auth import get_club_or_403, get_current_user, require_subscription
from ..billing import change_frame_winners
from ..database import get_db
from ..models import WinnerChangeIn
from ..services import PROJECTION

router = APIRouter(prefix="/clubs/{club_id}", tags=["frames & logs"])


@router.get("/frames")
async def list_frames(club_id: str,
                      limit: int = Query(300, ge=1, le=1000),
                      user: dict = Depends(get_current_user),
                      db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    cursor = db.frames.find({"clubId": club_id}, PROJECTION)
    return [f async for f in cursor.sort("createdAt", -1).limit(limit)]


@router.patch("/frames/{frame_id}/winners")
async def update_frame_winners(club_id: str, frame_id: str, payload: WinnerChangeIn,
                               user: dict = Depends(require_subscription),
                               db: AsyncIOMotorDatabase = Depends(get_db)):
    club = await get_club_or_403(db, club_id, user)
    frame = await db.frames.find_one({"clubId": club_id, "id": frame_id}, PROJECTION)
    if not frame:
        raise HTTPException(404, "Frame not found")
    return await change_frame_winners(db, club, frame, payload)


@router.get("/logs")
async def list_logs(club_id: str,
                    memberId: str = Query(default=None),
                    limit: int = Query(200, ge=1, le=500),
                    user: dict = Depends(get_current_user),
                    db: AsyncIOMotorDatabase = Depends(get_db)):
    await get_club_or_403(db, club_id, user)
    query = {"clubId": club_id}
    if memberId:
        query["memberId"] = memberId
    cursor = db.logs.find(query, PROJECTION)
    return [log async for log in cursor.sort("createdAt", -1).limit(limit)]
