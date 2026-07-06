"""Phase B: campaigns, identity kits, and project consistency columns

Revision ID: 005_campaigns_identity
Revises: 004_fix_settings_created_at
Create Date: 2026-07-06 10:00:00

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '005_campaigns_identity'
down_revision = '004_fix_settings_created_at'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Identity Kits — the single source of character/style/voice truth
    op.create_table(
        'identity_kits',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('workspace_id', sa.UUID(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('character_card', sa.Text(), nullable=False),
        sa.Column('style_bible', sa.Text(), nullable=False),
        sa.Column('negative_prompt', sa.Text(), nullable=False),
        sa.Column('reference_image_url', sa.String(length=512), nullable=True),
        sa.Column('voice_id', sa.String(length=100), nullable=True),
        sa.Column('seed', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    )
    op.create_index('ix_identity_kits_workspace_id', 'identity_kits', ['workspace_id'])

    # 2. Campaigns — one topic fanned out into N variation projects
    op.create_table(
        'campaigns',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('workspace_id', sa.UUID(), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('identity_kit_id', sa.UUID(), nullable=True),
        sa.Column('topic', sa.Text(), nullable=False),
        sa.Column('variation_count', sa.Integer(), nullable=False),
        sa.Column('duration', sa.Float(), nullable=False),
        sa.Column('aspect_ratio', sa.String(length=10), nullable=False),
        sa.Column('style', sa.String(length=50), nullable=False),
        sa.Column('lane', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('failure_reason', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['identity_kit_id'], ['identity_kits.id'], ondelete='SET NULL'),
    )
    op.create_index('ix_campaigns_workspace_id', 'campaigns', ['workspace_id'])
    op.create_index('ix_campaigns_user_id', 'campaigns', ['user_id'])

    # 3. Project linkage + per-variation hook label
    op.add_column('projects', sa.Column('campaign_id', sa.UUID(), nullable=True))
    op.add_column('projects', sa.Column('identity_kit_id', sa.UUID(), nullable=True))
    op.add_column('projects', sa.Column('hook_label', sa.String(length=100), nullable=True))
    op.create_foreign_key('fk_projects_campaign_id', 'projects', 'campaigns', ['campaign_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key('fk_projects_identity_kit_id', 'projects', 'identity_kits', ['identity_kit_id'], ['id'], ondelete='SET NULL')
    op.create_index('ix_projects_campaign_id', 'projects', ['campaign_id'])


def downgrade() -> None:
    op.drop_index('ix_projects_campaign_id', table_name='projects')
    op.drop_constraint('fk_projects_identity_kit_id', 'projects', type_='foreignkey')
    op.drop_constraint('fk_projects_campaign_id', 'projects', type_='foreignkey')
    op.drop_column('projects', 'hook_label')
    op.drop_column('projects', 'identity_kit_id')
    op.drop_column('projects', 'campaign_id')

    op.drop_index('ix_campaigns_user_id', table_name='campaigns')
    op.drop_index('ix_campaigns_workspace_id', table_name='campaigns')
    op.drop_table('campaigns')

    op.drop_index('ix_identity_kits_workspace_id', table_name='identity_kits')
    op.drop_table('identity_kits')
