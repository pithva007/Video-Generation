"""Persist TTS word timings on voiceover assets

Without this column the renderer has no per-word timing to work from and spaces
caption words uniformly across each clip, which visibly desyncs them from the
speech. The TTS engines already produce real timings; this is where they land.

Revision ID: 007_asset_word_timestamps
Revises: 006_hook_patterns
Create Date: 2026-07-13 11:00:00

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '007_asset_word_timestamps'
down_revision = '006_hook_patterns'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # JSONB rather than JSON: these are read on every render and JSONB avoids
    # reparsing the document on each access.
    op.add_column(
        'generated_assets',
        sa.Column('word_timestamps', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('generated_assets', 'word_timestamps')
