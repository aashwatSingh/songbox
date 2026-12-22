from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import Identity, get_identity
from app.db import get_db
from app.models import FingerprintMatch, RightsDeclaration, Track

router = APIRouter()


class ReviewQueueItem(BaseModel):
    track_id: uuid.UUID
    status: str
    match_id: uuid.UUID
    resolution: str
    matched_release: str | None
    lane: str
    attestation_text: str
    user_id: uuid.UUID
    uploaded_at: datetime
    title: str | None
    artist: str | None


def list_held_tracks(db: Session) -> list[ReviewQueueItem]:
    """Every held track the session can see: one tenant's for a user, all of them for an admin."""
    stmt = (
        select(Track, FingerprintMatch, RightsDeclaration)
        .join(FingerprintMatch, FingerprintMatch.track_id == Track.id)
        .join(RightsDeclaration, RightsDeclaration.id == Track.rights_declaration_id)
        .where(Track.status == "pending_review")
    )
    return [
        ReviewQueueItem(
            track_id=track.id,
            status=track.status,
            match_id=match.id,
            resolution=match.resolution,
            matched_release=match.matched_release,
            lane=declaration.lane,
            attestation_text=declaration.attestation_text,
            user_id=declaration.user_id,
            uploaded_at=declaration.created_at,
            title=track.title,
            artist=track.artist,
        )
        for track, match, declaration in db.execute(stmt).all()
    ]


@router.get("/review-queue", response_model=list[ReviewQueueItem])
def list_review_queue(
    identity: Identity = Depends(get_identity),
    db: Session = Depends(get_db),
) -> list[ReviewQueueItem]:
    """The caller's own held tracks, read-only. Every user is the only member of their tenant, so
    letting them resolve a hold would let uploaders approve themselves. Admins do it in admin.py."""
    return list_held_tracks(db)
