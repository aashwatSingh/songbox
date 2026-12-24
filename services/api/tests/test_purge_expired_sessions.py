from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth import SESSION_COOKIE_NAME
from app.db import SessionLocal
from app.main import app
from app.models import User, UserSession
from scripts.purge_expired_sessions import purge_expired_sessions
from tests.conftest import AuthedClient, sign_up


def _set_expiry(user_id: uuid.UUID, expires_at: datetime) -> None:
    session = SessionLocal()
    try:
        row = session.execute(
            select(UserSession).where(UserSession.user_id == user_id)
        ).scalar_one()
        row.expires_at = expires_at
        session.commit()
    finally:
        session.close()


def _session_count(user_id: uuid.UUID) -> int:
    session = SessionLocal()
    try:
        return len(
            session.execute(select(UserSession.id).where(UserSession.user_id == user_id)).all()
        )
    finally:
        session.close()


def _email_of(user_id: uuid.UUID) -> str:
    session = SessionLocal()
    try:
        user = session.get(User, user_id)
        assert user is not None
        return user.email
    finally:
        session.close()


def test_purge_deletes_an_expired_session_but_not_its_user(authed_client: AuthedClient) -> None:
    _set_expiry(authed_client.user_id, datetime.now(UTC) - timedelta(seconds=1))

    # Not an exact count: this sweeps the whole table, and other tests leave expired rows behind.
    assert purge_expired_sessions() >= 1

    assert _session_count(authed_client.user_id) == 0
    session = SessionLocal()
    try:
        assert session.get(User, authed_client.user_id) is not None
    finally:
        session.close()


def test_purge_keeps_a_live_session_that_is_about_to_expire(authed_client: AuthedClient) -> None:
    _set_expiry(authed_client.user_id, datetime.now(UTC) + timedelta(minutes=5))

    purge_expired_sessions()

    # Through the real cookie, not just the row: a purge must never sign anyone out early.
    assert authed_client.client.get("/auth/me").status_code == 200


def test_purge_only_removes_the_expired_one_of_a_users_sessions(
    authed_client: AuthedClient,
) -> None:
    _set_expiry(authed_client.user_id, datetime.now(UTC) - timedelta(days=1))
    email = _email_of(authed_client.user_id)
    second_device = TestClient(app)
    login = second_device.post(
        "/auth/login", json={"email": email, "password": "correct horse battery staple"}
    )
    assert login.status_code == 200
    assert SESSION_COOKIE_NAME in login.cookies
    assert _session_count(authed_client.user_id) == 2

    purge_expired_sessions()

    assert _session_count(authed_client.user_id) == 1
    assert second_device.get("/auth/me").status_code == 200


def test_purge_reaches_every_tenant() -> None:
    users = [sign_up(TestClient(app)) for _ in range(2)]
    assert users[0].tenant_id != users[1].tenant_id
    for user in users:
        _set_expiry(user.user_id, datetime.now(UTC) - timedelta(days=1))

    purge_expired_sessions()

    assert [_session_count(user.user_id) for user in users] == [0, 0]
