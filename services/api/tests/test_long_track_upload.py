"""Guards the two bugs that made every real-length song fail to upload.

Both were invisible to the rest of the suite because every other test uses a 3-second synthetic
tone, whose chromaprint fingerprint is a few hundred characters. A ~4 minute song fingerprints to
~6.2k characters, and that difference is the entire bug.
"""

from __future__ import annotations

import base64
import secrets
import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.acoustid.client import FixtureAcoustIDClient
from app.acoustid.fixtures import ERROR_RESULT
from app.db import db_session_for_tenant
from app.fingerprint import fingerprint_audio
from app.main import app
from app.routes.tracks import get_acoustid_client
from tests.conftest import AuthedClient


def test_a_full_length_fingerprint_can_be_stored(authed_client: AuthedClient) -> None:
    """A realistic fingerprint must be insertable.

    `ix_tracks_fingerprint` used to be a plain btree over the whole fingerprint column. Postgres
    caps a btree entry near 1/3 of an 8KB page (2704 bytes), so inserting a real song's
    fingerprint raised ProgramLimitExceeded and /tracks/upload returned 500 for every genuine
    track -- while passing for every short test clip.
    """
    session = db_session_for_tenant(authed_client.tenant_id)
    try:
        # Must be HIGH-ENTROPY, not a repeated pattern. Postgres compresses a btree entry before
        # applying the size limit, so a repetitive string like "AQAB" * 1600 shrinks to well under
        # the ceiling and passes even against the broken index -- a green test proving nothing.
        # A real chromaprint fingerprint is dense base64 that does not compress, so mimic that.
        fingerprint = base64.b64encode(secrets.token_bytes(4800)).decode()  # ~6400 chars
        declaration_id = uuid.uuid4()
        track_id = uuid.uuid4()
        session.execute(
            text(
                "INSERT INTO rights_declarations (id, tenant_id, user_id, lane, attestation_text,"
                " ip_address, created_at) VALUES (:id, :tenant, :user, 'A', 'test', '127.0.0.1',"
                " now())"
            ),
            {
                "id": declaration_id,
                "tenant": authed_client.tenant_id,
                "user": authed_client.user_id,
            },
        )
        session.execute(
            text(
                "INSERT INTO tracks (id, tenant_id, duration_seconds, fingerprint,"
                " rights_declaration_id, status, storage_key, bookmarked)"
                " VALUES (:id, :tenant, 231.9, :fp, :decl, 'pending_review', 'k', false)"
            ),
            {
                "id": track_id,
                "tenant": authed_client.tenant_id,
                "fp": fingerprint,
                "decl": declaration_id,
            },
        )
        # The INSERT must actually be committed to prove the index accepts it.
        session.commit()
    finally:
        session.close()

    # Clean up through a NEW session, not the one above. db_session_for_tenant() sets the RLS
    # tenant with set_config(..., is_local => true), which is transaction-scoped, so the commit
    # just above ends that transaction and drops the setting. Reusing the session afterwards makes
    # the tenant_isolation policy evaluate current_setting('app.tenant_id') as '' and fail with
    # `invalid input syntax for type uuid: ""`. Cleaning up matters because this suite runs against
    # whatever DATABASE_URL points at -- including the local demo database, where an earlier
    # version of this test left orphan rows sitting in the visible track library.
    cleanup = db_session_for_tenant(authed_client.tenant_id)
    try:
        cleanup.execute(text("DELETE FROM tracks WHERE id = :id"), {"id": track_id})
        cleanup.execute(
            text("DELETE FROM rights_declarations WHERE id = :id"), {"id": declaration_id}
        )
        cleanup.commit()
    finally:
        cleanup.close()


def test_cors_headers_survive_an_unhandled_error(authed_client: AuthedClient) -> None:
    """A 500 must still carry CORS headers, or the browser hides the real error.

    Starlette's ServerErrorMiddleware sits outside every user middleware, CORS included, so a 500
    it renders has no Access-Control-Allow-Origin. The browser then discards the response and the
    frontend only ever sees the generic TypeError "Failed to fetch" -- which is precisely what
    masked the fingerprint bug above.
    """
    client = authed_client.client

    @client.app.get("/_boom_for_test")  # type: ignore[attr-defined]
    def _boom() -> None:
        raise RuntimeError("deliberate failure")

    response = client.get("/_boom_for_test", headers={"Origin": "http://localhost:3000"})

    assert response.status_code == 500
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_cors_allows_the_delete_the_frontend_actually_sends(authed_client: AuthedClient) -> None:
    """lib/api.ts's deleteTrack issues DELETE; allow_methods listed only GET and POST, so the
    browser preflight rejected it and the delete button failed with the same opaque error."""
    response = authed_client.client.options(
        f"/tracks/{uuid.uuid4()}",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "DELETE",
        },
    )

    assert response.status_code == 200
    allowed = response.headers.get("access-control-allow-methods", "")
    assert "DELETE" in allowed


def test_resolve_review_is_visible_to_other_connections(
    synthetic_wav: Path, authed_client: AuthedClient, admin_client: TestClient
) -> None:
    """An approval must be committed, not just visible inside its own transaction."""
    # A failed lookup holds the track, the same way a missing API key does.
    failing_lookup = FixtureAcoustIDClient({fingerprint_audio(synthetic_wav).value: ERROR_RESULT})
    app.dependency_overrides[get_acoustid_client] = lambda: failing_lookup
    try:
        with synthetic_wav.open("rb") as fh:
            upload = authed_client.client.post(
                "/tracks/upload",
                data={"lane": "A", "attestation_text": "mine"},
                files={"file": ("tone.wav", fh, "audio/wav")},
            )
    finally:
        app.dependency_overrides.pop(get_acoustid_client, None)
    assert upload.json()["status"] == "pending_review"
    track_id = upload.json()["track_id"]

    resolved = admin_client.post(f"/admin/review-queue/{track_id}/resolve", json={"approve": True})
    assert resolved.status_code == 200

    # An independent connection: the request's own session would show its own uncommitted rows.
    other = db_session_for_tenant(authed_client.tenant_id)
    try:
        status = other.execute(
            text("SELECT status FROM tracks WHERE id = :id"), {"id": track_id}
        ).scalar_one()
    finally:
        other.close()
    assert status == "passed"
