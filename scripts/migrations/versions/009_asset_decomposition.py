"""Split scene prompts into still / motion / overlay artifacts

One prompt cannot serve both a diffusion model and a video model. Feeding the same
string to both means the image model discards the camera verbs, the video model gains
nothing from lens jargon, and any hologram/UI/text language gets rendered into the
still as garbled pseudo-lettering — the loudest "AI generated" tell there is.

Revision ID: 009_asset_decomposition
Revises: 008_project_lane_override
Create Date: 2026-07-14 10:00:00

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '009_asset_decomposition'
down_revision = '008_project_lane_override'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nullable: scenes planned before decomposition existed still render off
    # visual_prompt, and the stage can be switched off via ASSET_DECOMPOSITION_ENABLED.
    op.add_column('scene_prompts', sa.Column('image_prompt', sa.Text(), nullable=True))
    op.add_column('scene_prompts', sa.Column('video_prompt', sa.Text(), nullable=True))
    op.add_column(
        'scene_prompts',
        sa.Column('overlay_instructions', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('scene_prompts', 'overlay_instructions')
    op.drop_column('scene_prompts', 'video_prompt')
    op.drop_column('scene_prompts', 'image_prompt')
