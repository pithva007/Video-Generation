"""Fix settings table missing created_at column

Revision ID: 004_fix_settings_created_at
Revises: 003_phase9_history_metadata
Create Date: 2026-07-02 12:00:00

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '004_fix_settings_created_at'
down_revision = '003_phase9_history_metadata'
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.add_column(
        'settings',
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )

def downgrade() -> None:
    op.drop_column('settings', 'created_at')
