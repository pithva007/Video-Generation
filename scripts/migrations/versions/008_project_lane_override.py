"""Per-project lane override, for promoting a proven video to a premium lane

Lets one winning variation be re-rendered on the expensive image-to-video lane
without dragging its whole (cheaply fanned-out) campaign along with it.

Revision ID: 008_project_lane_override
Revises: 007_asset_word_timestamps
Create Date: 2026-07-13 12:00:00

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '008_project_lane_override'
down_revision = '007_asset_word_timestamps'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('projects', sa.Column('lane_override', sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column('projects', 'lane_override')
