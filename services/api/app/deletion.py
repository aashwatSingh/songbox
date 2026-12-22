from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import (
    FingerprintMatch,
    KaraokePackage,
    RightsDeclaration,
    Stem,
    Track,
    Transcription,
)
from app.storage import delete_track_file, get_minio_client


def delete_track_content(session: Session, track: Track) -> None:
    """Delete everything derived from a track, plus its audio files, but keep the Track row and its
    rights declarations. Takedown uses this, because it leaves a tombstone behind."""
    storage_keys = _delete_content_rows(session, track)
    _delete_files(storage_keys)


def purge_track(session: Session, track: Track) -> None:
    """Delete a track completely: its content, its rights declarations and the Track row."""
    storage_keys = _delete_content_rows(session, track)
    original_declaration_id = track.rights_declaration_id

    # The foreign keys point both ways, so the order matters: declarations that point at the track,
    # then the track, then the original declaration the track points at.
    session.execute(delete(RightsDeclaration).where(RightsDeclaration.track_id == track.id))
    session.delete(track)
    session.flush()
    session.execute(
        delete(RightsDeclaration).where(RightsDeclaration.id == original_declaration_id)
    )

    _delete_files(storage_keys)


def _delete_content_rows(session: Session, track: Track) -> list[str]:
    """Delete the rows derived from a track and return the storage keys of its files.

    Callers delete the files last. That can't be rolled back, so a database error has to surface
    while the audio still exists.
    """
    stem_keys = select(Stem.storage_key).where(Stem.track_id == track.id)
    storage_keys = [track.storage_key, *session.execute(stem_keys).scalars()]
    session.execute(delete(Stem).where(Stem.track_id == track.id))
    session.execute(delete(FingerprintMatch).where(FingerprintMatch.track_id == track.id))
    session.execute(delete(Transcription).where(Transcription.track_id == track.id))
    session.execute(delete(KaraokePackage).where(KaraokePackage.track_id == track.id))
    return storage_keys


def _delete_files(storage_keys: list[str]) -> None:
    minio_client = get_minio_client()
    for storage_key in storage_keys:
        delete_track_file(minio_client, storage_key)
