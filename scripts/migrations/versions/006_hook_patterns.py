"""Hook intelligence: evidence-backed hook pattern corpus

Revision ID: 006_hook_patterns
Revises: 005_campaigns_identity
Create Date: 2026-07-13 10:00:00

"""
import uuid

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '006_hook_patterns'
down_revision = '005_campaigns_identity'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # String columns, not native Postgres ENUM types — this matches how every other
    # enum in the schema is stored (see 001: scene_type, asset_type are String(50)),
    # and the ORM's SQLEnum handles validation on the Python side. Introducing a native
    # enum here would also make every future archetype an ALTER TYPE migration.
    op.create_table(
        'hook_patterns',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('template', sa.Text(), nullable=False),
        sa.Column('archetype', sa.String(length=50), nullable=False),
        sa.Column('source', sa.String(length=50), nullable=False),
        sa.Column('source_ref', sa.String(length=1024), nullable=True),
        sa.Column('evidence_note', sa.Text(), nullable=True),
        sa.Column('days_running', sa.Integer(), nullable=True),
        sa.Column('prior_score', sa.Float(), nullable=False, server_default='0.5'),
        sa.Column('times_used', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('times_won', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('niche', sa.String(length=100), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('content_hash', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        # Dedupes repeated source refreshes: re-mining Meta must upsert, not pile up.
        sa.UniqueConstraint('content_hash', name='uq_hook_patterns_content_hash'),
    )
    op.create_index('ix_hook_patterns_archetype', 'hook_patterns', ['archetype'])
    op.create_index('ix_hook_patterns_source', 'hook_patterns', ['source'])
    op.create_index('ix_hook_patterns_niche', 'hook_patterns', ['niche'])
    op.create_index('ix_hook_patterns_is_active', 'hook_patterns', ['is_active'])
    op.create_index('ix_hook_patterns_content_hash', 'hook_patterns', ['content_hash'])

    # Seed the curated baseline here rather than leaving it to a manual script.
    # An empty corpus means the planner silently improvises the hook — the single
    # highest-leverage line in the video — so "installed but switched off" is the
    # wrong default. The curated set is static, needs no API key, and upserts on
    # content_hash, so re-running is safe. Meta-mined patterns layer on top later
    # via `python -m scripts.seed_hooks --meta <terms>`.
    from datetime import datetime, timezone

    from backend.app.providers.curated_hooks import _CURATED_PATTERNS

    now = datetime.now(timezone.utc)
    op.bulk_insert(
        sa.table(
            'hook_patterns',
            sa.column('id', sa.UUID()),
            sa.column('template', sa.Text()),
            sa.column('archetype', sa.String()),
            sa.column('source', sa.String()),
            sa.column('evidence_note', sa.Text()),
            sa.column('prior_score', sa.Float()),
            sa.column('times_used', sa.Integer()),
            sa.column('times_won', sa.Integer()),
            sa.column('is_active', sa.Boolean()),
            sa.column('content_hash', sa.String()),
            sa.column('created_at', sa.DateTime(timezone=True)),
            sa.column('updated_at', sa.DateTime(timezone=True)),
        ),
        [
            {
                'id': str(uuid.uuid4()),
                'template': p.template,
                'archetype': p.archetype.value,
                'source': p.source.value,
                'evidence_note': p.evidence_note,
                'prior_score': p.prior_score,
                'times_used': 0,
                'times_won': 0,
                'is_active': True,
                'content_hash': p.content_hash,
                'created_at': now,
                'updated_at': now,
            }
            for p in _CURATED_PATTERNS
        ],
    )


def downgrade() -> None:
    op.drop_index('ix_hook_patterns_content_hash', table_name='hook_patterns')
    op.drop_index('ix_hook_patterns_is_active', table_name='hook_patterns')
    op.drop_index('ix_hook_patterns_niche', table_name='hook_patterns')
    op.drop_index('ix_hook_patterns_source', table_name='hook_patterns')
    op.drop_index('ix_hook_patterns_archetype', table_name='hook_patterns')
    op.drop_table('hook_patterns')
