"""Every endpoint that writes must have committed by the time the client gets its response.

FastAPI runs a yield-dependency's exit code after the response is sent, so a write left to get_db's
or get_admin_db's own commit can still be invisible when the client sends its next request. That
was a real intermittent failure in the /separate -> /transcribe chain (docs/STATUS.md).

Rather than trying to win that race, these tests take the late commit away: both dependencies are
replaced with versions that never commit. Whatever another connection can see afterwards was
committed by the endpoint itself.
"""

from __future__ import annotations

import tempfile
import uuid
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.acoustid.client import FixtureAcoustIDClient
from app.auth import Identity, get_identity
from app.db import SessionLocal, db_session_for_tenant, get_admin_db, get_db
from app.main import app
from app.models import RightsDeclaration, Stem, Track, Transcription
from app.packaging import PackageResult, PitchFrame
from app.routes.tracks import get_acoustid_client
from app.storage import get_minio_client, save_track_file
from app.transcription import TranscriptionResult, Word
from tests.conftest import AuthedClient

WORDS = [Word(idx=0, text="hello", start_ms=0, end_ms=400, confidence=0.9)]


def _get_db_without_commit(
    identity: Identity = Depends(get_identity),
) -> Generator[Session, None, None]:
    session = db_session_for_tenant(identity.tenant_id)
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _get_admin_db_without_commit() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture(autouse=True)
def _no_commit_after_the_response() -> Iterator[None]:
    app.dependency_overrides[get_db] = _get_db_without_commit
    app.dependency_overrides[get_admin_db] = _get_admin_db_without_commit
    app.dependency_overrides[get_acoustid_client] = lambda: FixtureAcoustIDClient({})
    yield
    for dependency in (get_db, get_admin_db, get_acoustid_client):
        app.dependency_overrides.pop(dependency, None)


@pytest.fixture(autouse=True)
def _fake_inference(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests are about the database, so no model has to be downloaded or run."""

    def _separate(path: Path, model_name: str) -> dict[str, Path]:
        out_dir = Path(tempfile.mkdtemp(prefix="songbox-test-stems-"))
        stems = {name: out_dir / f"{name}.wav" for name in ("vocals", "drums", "bass", "other")}
        for stem_path in stems.values():
            stem_path.write_bytes(path.read_bytes())
        return stems

    monkeypatch.setattr("app.routes.tracks.separate_audio", _separate)
    monkeypatch.setattr(
        "app.routes.tracks.run_transcription_and_alignment",
        lambda *a, **k: TranscriptionResult(
            text="hello", language="en", aligner="wav2vec2", words=WORDS
        ),
    )
    monkeypatch.setattr("app.routes.tracks.align_words", lambda *a, **k: WORDS)
    monkeypatch.setattr(
        "app.routes.tracks.build_package",
        lambda *a, **k: PackageResult(
            pitch_model="tiny",
            pitch=[PitchFrame(time_ms=0, hz=220.0, confidence=0.9)],
            tempo_bpm=120.0,
            beats_ms=[0, 500],
            sections_ms=[0],
        ),
    )


def _make_track(owner: AuthedClient, wav: bytes, *, status: str, processed: bool) -> uuid.UUID:
    """Writes a track straight to the database. `processed` adds its stems and a transcription."""
    storage = get_minio_client()
    session = SessionLocal()
    try:
        declaration = RightsDeclaration(
            id=uuid.uuid4(),
            tenant_id=owner.tenant_id,
            user_id=owner.user_id,
            lane="A",
            attestation_text="I made this recording",
            ip_address="testclient",
            created_at=datetime.now(UTC),
        )
        session.add(declaration)
        session.flush()
        track = Track(
            id=uuid.uuid4(),
            tenant_id=owner.tenant_id,
            rights_declaration_id=declaration.id,
            status=status,
            storage_key=save_track_file(storage, owner.tenant_id, wav),
            bookmarked=False,
        )
        session.add(track)
        session.flush()
        if processed:
            for stem_type in ("vocals", "drums", "bass", "other"):
                session.add(
                    Stem(
                        id=uuid.uuid4(),
                        tenant_id=owner.tenant_id,
                        track_id=track.id,
                        stem_type=stem_type,
                        storage_key=save_track_file(storage, owner.tenant_id, wav),
                        model_name="htdemucs",
                    )
                )
            session.add(
                Transcription(
                    id=uuid.uuid4(),
                    tenant_id=owner.tenant_id,
                    track_id=track.id,
                    whisper_model="base",
                    aligner="wav2vec2",
                    language="en",
                    lyrics_display_allowed=True,
                    words=[
                        {"idx": 0, "text": "helo", "start_ms": 0, "end_ms": 400, "confidence": 0.9}
                    ],
                    created_at=datetime.now(UTC),
                )
            )
        session.commit()
        return track.id
    finally:
        session.close()


@dataclass(frozen=True)
class Write:
    # Makes the request. Gets the owner's client, the admin's client, the track id and a WAV file.
    send: Callable[[TestClient, TestClient, uuid.UUID, bytes], Any]
    # True once the write is committed, and false before the request.
    committed: str
    status: str = "passed"
    processed: bool = False


WRITES = {
    "POST /tracks/upload": Write(
        lambda user, admin, track, wav: user.post(
            "/tracks/upload",
            data={"lane": "A", "attestation_text": "I made this recording", "title": "uploaded"},
            files={"file": ("tone.wav", wav, "audio/wav")},
        ),
        # The only write that makes a new track, so find it through the one its owner already has.
        "SELECT EXISTS (SELECT 1 FROM tracks new JOIN tracks old USING (tenant_id) "
        "WHERE old.id = :track_id AND new.title = 'uploaded')",
    ),
    "DELETE /tracks/{track_id}": Write(
        lambda user, admin, track, wav: user.delete(f"/tracks/{track}"),
        "SELECT NOT EXISTS (SELECT 1 FROM tracks WHERE id = :track_id)",
        processed=True,
    ),
    "POST /tracks/{track_id}/bookmark": Write(
        lambda user, admin, track, wav: user.post(f"/tracks/{track}/bookmark"),
        "SELECT bookmarked FROM tracks WHERE id = :track_id",
    ),
    "POST /tracks/{track_id}/confirm-attestation": Write(
        lambda user, admin, track, wav: user.post(
            f"/tracks/{track}/confirm-attestation", json={"release_name": "My release"}
        ),
        "SELECT EXISTS (SELECT 1 FROM rights_declarations WHERE track_id = :track_id)",
        status="pending_review",
    ),
    "POST /tracks/{track_id}/separate": Write(
        lambda user, admin, track, wav: user.post(f"/tracks/{track}/separate"),
        "SELECT count(*) = 4 FROM stems WHERE track_id = :track_id",
    ),
    "POST /tracks/{track_id}/transcribe": Write(
        lambda user, admin, track, wav: user.post(f"/tracks/{track}/transcribe"),
        "SELECT count(*) = 2 FROM transcriptions WHERE track_id = :track_id",
        processed=True,
    ),
    "POST /tracks/{track_id}/realign": Write(
        lambda user, admin, track, wav: user.post(
            f"/tracks/{track}/realign", json={"text": "hello"}
        ),
        "SELECT count(*) = 2 FROM transcriptions WHERE track_id = :track_id",
        processed=True,
    ),
    "POST /tracks/{track_id}/package": Write(
        lambda user, admin, track, wav: user.post(f"/tracks/{track}/package"),
        "SELECT count(*) = 1 FROM karaoke_packages WHERE track_id = :track_id",
        processed=True,
    ),
    "POST /admin/tracks/{track_id}/takedown": Write(
        lambda user, admin, track, wav: admin.post(
            f"/admin/tracks/{track}/takedown", json={"reason": "rights holder request"}
        ),
        "SELECT status = 'taken_down' FROM tracks WHERE id = :track_id",
        processed=True,
    ),
    "POST /admin/review-queue/{track_id}/resolve": Write(
        lambda user, admin, track, wav: admin.post(
            f"/admin/review-queue/{track}/resolve", json={"approve": True}
        ),
        "SELECT status = 'passed' FROM tracks WHERE id = :track_id",
        status="pending_review",
    ),
}


def _is_committed(sql: str, track_id: uuid.UUID) -> bool:
    session = SessionLocal()
    try:
        return bool(session.execute(text(sql), {"track_id": track_id}).scalar_one())
    finally:
        session.close()


@pytest.mark.parametrize("endpoint", WRITES)
def test_write_is_committed_before_the_response(
    endpoint: str,
    authed_client: AuthedClient,
    admin_client: TestClient,
    synthetic_wav_bytes: bytes,
) -> None:
    write = WRITES[endpoint]
    track_id = _make_track(
        authed_client, synthetic_wav_bytes, status=write.status, processed=write.processed
    )
    assert not _is_committed(write.committed, track_id)

    response = write.send(authed_client.client, admin_client, track_id, synthetic_wav_bytes)

    assert response.is_success, response.text
    assert _is_committed(write.committed, track_id), f"{endpoint} answered before committing"


def test_every_writing_endpoint_is_covered_here() -> None:
    # /auth/* is left out because it opens and commits its own sessions, never through get_db.
    writes = {
        f"{method.upper()} {path}"
        for path, operations in app.openapi()["paths"].items()
        for method in operations
        if method != "get" and not path.startswith("/auth/")
    }
    assert writes == set(WRITES)
