"""Phase 9 history metadata schema migration

Revision ID: 003_phase9_history_metadata
Revises: 002_phase5_scene_prompts
Create Date: 2026-07-01 10:00:00

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '003_phase9_history_metadata'
down_revision = '002_phase5_scene_prompts'
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.add_column('job_status_histories', sa.Column('stage_metadata', sa.JSON(), nullable=True))
    op.add_column('cost_ledgers', sa.Column('cache_type', sa.String(length=50), nullable=True))

def downgrade() -> None:
    op.drop_column('cost_ledgers', 'cache_type')
    op.drop_column('job_status_histories', 'stage_metadata')
