"""add pinned_language to tracks

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-24

The language chosen for a track, so that transcribing it again uses the same one. Null means
auto-detect, which is also what every existing track gets: transcriptions.language can't be used to
fill this in, because it holds what Whisper used without saying whether it was chosen or guessed.

No policy or grant is needed. `tracks` already has row-level security and songbox_app's grant covers
the whole table (0002).
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tracks", sa.Column("pinned_language", sa.String(10), nullable=True))


def downgrade() -> None:
    op.drop_column("tracks", "pinned_language")
