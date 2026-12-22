from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.acoustid.client import FixtureAcoustIDClient
from app.acoustid.fixtures import KNOWN_MATCH_RESULT
from app.fingerprint import fingerprint_audio
from app.main import app
from app.routes.tracks import get_acoustid_client
from tests.conftest import AuthedClient, sign_up
from tests.test_tracks_upload import _make_tone


def _upload_held_track(tmp_path: Path, frequency: int, client: TestClient) -> str:
    tone = _make_tone(tmp_path, frequency=frequency)
    known_fp = fingerprint_audio(tone)
    app.dependency_overrides[get_acoustid_client] = lambda: FixtureAcoustIDClient(
        {known_fp.value: KNOWN_MATCH_RESULT}
    )
    try:
        with tone.open("rb") as fh:
            response = client.post(
                "/tracks/upload",
                data={"lane": "A", "attestation_text": "I made this recording"},
                files={"file": ("tone.wav", fh, "audio/wav")},
            )
    finally:
        app.dependency_overrides.pop(get_acoustid_client, None)
    assert response.json()["status"] == "pending_review"
    track_id: str = response.json()["track_id"]
    return track_id


def test_held_track_appears_in_review_queue(tmp_path: Path, authed_client: AuthedClient) -> None:
    client = authed_client.client
    track_id = _upload_held_track(tmp_path, frequency=659, client=client)
    response = client.get("/review-queue")
    assert response.status_code == 200
    ids = [item["track_id"] for item in response.json()]
    assert track_id in ids


def test_uploader_cannot_approve_their_own_track(
    tmp_path: Path, authed_client: AuthedClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ADMIN_API_KEY", "a-key-the-uploader-does-not-have")
    client = authed_client.client
    track_id = _upload_held_track(tmp_path, frequency=784, client=client)

    user_route = client.post(f"/review-queue/{track_id}/resolve", json={"approve": True})
    admin_route = client.post(f"/admin/review-queue/{track_id}/resolve", json={"approve": True})

    assert user_route.status_code == 404
    assert admin_route.status_code == 401
    assert client.post(f"/tracks/{track_id}/separate").status_code == 409
    assert client.get("/tracks").json()[0]["status"] == "pending_review"


def test_admin_sees_every_held_track_and_users_only_their_own(
    tmp_path: Path, authed_client: AuthedClient, admin_client: TestClient
) -> None:
    other = sign_up(TestClient(app))
    mine = _upload_held_track(tmp_path, frequency=831, client=authed_client.client)
    theirs = _upload_held_track(tmp_path, frequency=880, client=other.client)

    admin_ids = {item["track_id"] for item in admin_client.get("/admin/review-queue").json()}
    my_ids = {item["track_id"] for item in authed_client.client.get("/review-queue").json()}

    assert {mine, theirs} <= admin_ids
    assert my_ids == {mine}


@pytest.mark.parametrize(("approve", "status"), [(True, "passed"), (False, "rejected")])
def test_admin_resolves_a_held_track(
    tmp_path: Path,
    authed_client: AuthedClient,
    admin_client: TestClient,
    approve: bool,
    status: str,
) -> None:
    track_id = _upload_held_track(tmp_path, frequency=698, client=authed_client.client)

    response = admin_client.post(
        f"/admin/review-queue/{track_id}/resolve", json={"approve": approve}
    )

    assert response.status_code == 200
    assert response.json() == {"track_id": track_id, "status": status}
    assert authed_client.client.get("/tracks").json()[0]["status"] == status
    again = admin_client.post(f"/admin/review-queue/{track_id}/resolve", json={"approve": True})
    assert again.status_code == 409
