from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_admin_key
from app.db import get_admin_db
from app.deletion import delete_track_content
from app.gate import FingerprintResolution
from app.models import FingerprintMatch, Track
from app.rate_limit import limiter
from app.routes.review_queue import ReviewQueueItem, list_held_tracks


@limiter.limit("10/minute")
def _check_admin_rate_limit(request: Request, response: Response) -> None:
    # Runs before the key check, so it also caps guessing the admin key. With rate_limit.py's
    # key_style="endpoint" the counter belongs to this function, so every admin route shares one
    # bucket per IP, whichever track it names.
    return None


router = APIRouter(
    prefix="/admin",
    dependencies=[Depends(_check_admin_rate_limit), Depends(require_admin_key)],
)


class TakedownRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)


class TakedownResponse(BaseModel):
    track_id: uuid.UUID
    status: str
    takedown_reason: str
    takedown_at: datetime


@router.post(
    "/tracks/{track_id}/takedown",
    response_model=TakedownResponse,
)
def takedown_track(
    track_id: uuid.UUID,
    body: TakedownRequest,
    db: Session = Depends(get_admin_db),
) -> TakedownResponse:
    track = db.get(Track, track_id)
    if track is None:
        raise HTTPException(status_code=404, detail="track not found")

    delete_track_content(db, track)
    track.status = "taken_down"
    track.takedown_reason = body.reason
    track.takedown_at = datetime.now(UTC)

    # Commit before responding, for the same reason as resolve_review() below. It matters more
    # here: the audio is already gone, so a commit that failed after the response would leave the
    # caller believing in a takedown the database never recorded.
    response = TakedownResponse(
        track_id=track.id,
        status=track.status,
        takedown_reason=track.takedown_reason,
        takedown_at=track.takedown_at,
    )
    db.commit()
    return response


class ResolveReviewRequest(BaseModel):
    approve: bool


class ResolveReviewResponse(BaseModel):
    track_id: uuid.UUID
    status: str


@router.get("/review-queue", response_model=list[ReviewQueueItem])
def list_all_held_tracks(db: Session = Depends(get_admin_db)) -> list[ReviewQueueItem]:
    return list_held_tracks(db)


@router.post("/review-queue/{track_id}/resolve", response_model=ResolveReviewResponse)
def resolve_review(
    track_id: uuid.UUID,
    body: ResolveReviewRequest,
    db: Session = Depends(get_admin_db),
) -> ResolveReviewResponse:
    track = db.get(Track, track_id)
    if track is None:
        raise HTTPException(status_code=404, detail="track not found")
    if track.status != "pending_review":
        raise HTTPException(
            status_code=409, detail=f"track is not pending review (status={track.status})"
        )

    match_row = db.execute(
        select(FingerprintMatch)
        .where(FingerprintMatch.track_id == track.id)
        .order_by(FingerprintMatch.id.desc())
    ).scalars().first()
    if match_row is not None:
        match_row.resolution = (
            FingerprintResolution.CONFIRMED if body.approve else FingerprintResolution.MISMATCH
        ).value

    # "rejected" only ever comes from here. The automated gate either passes a track or holds it.
    track.status = "passed" if body.approve else "rejected"

    # Commit before responding: get_admin_db's own commit runs after the response is sent, so a
    # caller that re-reads the queue straight away would still see this track as held.
    response = ResolveReviewResponse(track_id=track.id, status=track.status)
    db.commit()
    return response
