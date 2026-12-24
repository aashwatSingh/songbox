"""The language picked at upload has to outlive the upload.

It used to live only in the browser until the first transcription. "Transcribe again" and every
retry sent no language, so Whisper went back to guessing, which is the step that fails on
non-English songs (docs/STATUS.md).
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.acoustid.client import FixtureAcoustIDClient
from app.db import SessionLocal
from app.main import app
from app.models import Stem, Track
from app.routes.tracks import get_acoustid_client
from app.storage import get_minio_client, save_track_file
from app.transcription import TranscriptionError, TranscriptionResult
from tests.conftest import AuthedClient


def _upload(client: TestClient, wav: Path, language: str | None) -> dict[str, str]:
    data = {"lane": "A", "attestation_text": "I made this recording"}
    if language is not None:
        data["language"] = language
    app.dependency_overrides[get_acoustid_client] = lambda: FixtureAcoustIDClient({})
    try:
        with wav.open("rb") as fh:
            response = client.post(
                "/tracks/upload", data=data, files={"file": ("tone.wav", fh, "audio/wav")}
            )
    finally:
        app.dependency_overrides.pop(get_acoustid_client, None)
    assert response.status_code == 200, response.text
    body: dict[str, str] = response.json()
    return body


def _upload_with_vocals(user: AuthedClient, wav: Path, language: str | None) -> str:
    """Adds the vocals stem directly, so these tests need no separation model."""
    track_id = _upload(user.client, wav, language)["track_id"]
    session = SessionLocal()
    try:
        session.add(
            Stem(
                id=uuid.uuid4(),
                tenant_id=user.tenant_id,
                track_id=uuid.UUID(track_id),
                stem_type="vocals",
                storage_key=save_track_file(get_minio_client(), user.tenant_id, b"unused"),
                model_name="htdemucs",
            )
        )
        session.commit()
    finally:
        session.close()
    return track_id


def _pinned_language(track_id: str) -> str | None:
    session = SessionLocal()
    try:
        track = session.get(Track, uuid.UUID(track_id))
        assert track is not None
        return track.pinned_language
    finally:
        session.close()


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """The language each transcription was told to use, in order."""
    languages: list[object] = []

    def _transcribe(*args: object, **kwargs: object) -> TranscriptionResult:
        languages.append(kwargs["language"])
        return TranscriptionResult(text="", language="en", aligner="whisper_native", words=[])

    monkeypatch.setattr("app.routes.tracks.run_transcription_and_alignment", _transcribe)
    return languages


def test_the_language_chosen_at_upload_is_used_every_time(
    synthetic_wav: Path, authed_client: AuthedClient, heard: list[object]
) -> None:
    track_id = _upload_with_vocals(authed_client, synthetic_wav, "hi")

    # No body at all, and the empty body the website sends: both mean "nothing chosen this time".
    assert authed_client.client.post(f"/tracks/{track_id}/transcribe").status_code == 200
    assert authed_client.client.post(f"/tracks/{track_id}/transcribe", json={}).status_code == 200

    assert heard == ["hi", "hi"]


@pytest.mark.parametrize("language", [None, ""])
def test_no_language_at_upload_still_means_auto_detect(
    synthetic_wav: Path, authed_client: AuthedClient, heard: list[object], language: str | None
) -> None:
    track_id = _upload_with_vocals(authed_client, synthetic_wav, language)

    assert authed_client.client.post(f"/tracks/{track_id}/transcribe", json={}).status_code == 200

    assert heard == [None]


def test_a_language_chosen_later_replaces_the_stored_one(
    synthetic_wav: Path, authed_client: AuthedClient, heard: list[object]
) -> None:
    track_id = _upload_with_vocals(authed_client, synthetic_wav, "hi")
    url = f"/tracks/{track_id}/transcribe"

    assert authed_client.client.post(url, json={"language": "es"}).status_code == 200
    assert authed_client.client.post(url, json={}).status_code == 200
    # An explicit null is how a caller goes back to auto-detect.
    assert authed_client.client.post(url, json={"language": None}).status_code == 200
    assert authed_client.client.post(url, json={}).status_code == 200

    assert heard == ["es", "es", None, None]


def test_a_failed_transcription_does_not_change_the_stored_language(
    monkeypatch: pytest.MonkeyPatch, synthetic_wav: Path, authed_client: AuthedClient
) -> None:
    # Whisper itself rejects a code it doesn't know. Remembering that code would break every retry.
    def _reject(*args: object, **kwargs: object) -> TranscriptionResult:
        raise TranscriptionError("not a valid language code")

    monkeypatch.setattr("app.routes.tracks.run_transcription_and_alignment", _reject)
    track_id = _upload_with_vocals(authed_client, synthetic_wav, "hi")

    response = authed_client.client.post(
        f"/tracks/{track_id}/transcribe", json={"language": "zz"}
    )

    assert response.status_code == 422
    assert _pinned_language(track_id) == "hi"


def test_an_overlong_language_is_refused_rather_than_failing_in_the_database(
    synthetic_wav: Path, authed_client: AuthedClient
) -> None:
    client = authed_client.client
    track_id = _upload(client, synthetic_wav, None)["track_id"]

    with synthetic_wav.open("rb") as fh:
        upload = client.post(
            "/tracks/upload",
            data={"lane": "A", "attestation_text": "mine", "language": "x" * 11},
            files={"file": ("tone.wav", fh, "audio/wav")},
        )
    transcribe = client.post(f"/tracks/{track_id}/transcribe", json={"language": "x" * 11})

    assert upload.status_code == 422
    assert transcribe.status_code == 422
