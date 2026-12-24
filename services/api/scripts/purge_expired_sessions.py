"""Deletes `sessions` rows whose expires_at has passed. Run manually or via an external OS-level
scheduled task, like purge_expired_tracks.py -- this project has no in-process scheduler. It is a
separate script so that a problem purging tracks (which also needs object storage) can't stop
sessions from being purged, or the other way round.

There is no retention window to choose: get_identity() already refuses a session from the moment it
expires and nothing ever renews one, so an expired row can never be used again.

Sweeps every tenant by design, through the unrestricted role. `sessions` is outside row-level
security and songbox_app has no grant on it (alembic/versions/0009_add_users_and_sessions.py).

Run as: cd services/api && python -m scripts.purge_expired_sessions (NOT python
scripts/purge_expired_sessions.py -- see purge_expired_tracks.py for why).
"""
from __future__ import annotations

import sys
from datetime import UTC, datetime

from sqlalchemy import delete

from app.db import SessionLocal
from app.models import UserSession


def purge_expired_sessions() -> int:
    """Returns the number of sessions purged."""
    session = SessionLocal()
    try:
        # The same comparison get_identity() rejects on, so a session it would still accept is
        # never deleted.
        result = session.execute(
            delete(UserSession)
            .where(UserSession.expires_at < datetime.now(UTC))
            .returning(UserSession.id)
        )
        purged = len(result.all())
        session.commit()
        return purged
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


if __name__ == "__main__":
    count = purge_expired_sessions()
    # Only a count -- never a token hash or a user id.
    print(f"Purged {count} expired session(s)")
    sys.exit(0)
