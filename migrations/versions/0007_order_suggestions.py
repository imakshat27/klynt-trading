"""order suggestions

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-22 17:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0007'
down_revision: str | Sequence[str] | None = '0006'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('strategy_runs', sa.Column('live_budget', sa.Numeric(28, 8), nullable=True))
    op.create_table('order_suggestions',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('workspace_id', sa.String(length=40), nullable=False),
    sa.Column('run_id', sa.String(length=40), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('symbol', sa.String(length=40), nullable=False),
    sa.Column('side', sa.String(length=4), nullable=False),
    sa.Column('signal_date', sa.String(length=10), nullable=False),
    sa.Column('close', sa.Numeric(28, 8), nullable=False),
    sa.Column('expires_on', sa.String(length=10), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('client_order_id', sa.String(length=64), nullable=True),
    sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['run_id'], ['strategy_runs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('run_id', 'signal_date')
    )
    op.create_index(op.f('ix_order_suggestions_workspace_id'), 'order_suggestions', ['workspace_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_order_suggestions_workspace_id'), table_name='order_suggestions')
    op.drop_table('order_suggestions')
    op.drop_column('strategy_runs', 'live_budget')
