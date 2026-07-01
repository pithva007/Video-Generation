"""Phase 5 scene prompts schema migration

Revision ID: 002_phase5_scene_prompts
Revises: 001_phase3_init
Create Date: 2026-06-30 22:50:00

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '002_phase5_scene_prompts'
down_revision = '001_phase3_init'
branch_labels = None
depends_on = None

def upgrade() -> None:
    # 1. Create scene_prompts table
    op.create_table(
        'scene_prompts',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('scene_id', sa.UUID(), nullable=False),
        sa.Column('visual_prompt', sa.Text(), nullable=False),
        sa.Column('camera_notes', sa.Text(), nullable=True),
        sa.Column('style_notes', sa.Text(), nullable=True),
        sa.Column('duration_seconds', sa.Float(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['scene_id'], ['scenes.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('scene_id')
    )
    op.create_index(op.f('ix_scene_prompts_scene_id'), 'scene_prompts', ['scene_id'], unique=True)

    # 2. Create scene_prompt_artifacts association table
    op.create_table(
        'scene_prompt_artifacts',
        sa.Column('scene_prompt_id', sa.UUID(), nullable=False),
        sa.Column('research_artifact_id', sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(['scene_prompt_id'], ['scene_prompts.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['research_artifact_id'], ['research_artifacts.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('scene_prompt_id', 'research_artifact_id')
    )


def downgrade() -> None:
    op.drop_table('scene_prompt_artifacts')
    op.drop_index(op.f('ix_scene_prompts_scene_id'), table_name='scene_prompts')
    op.drop_table('scene_prompts')
