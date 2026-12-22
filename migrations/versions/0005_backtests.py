"""backtests

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-22 14:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0005'
down_revision: str | Sequence[str] | None = '0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('backtests',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('workspace_id', sa.String(length=40), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('strategy', sa.String(length=40), nullable=False),
    sa.Column('strategy_version', sa.Integer(), nullable=False),
    sa.Column('params', sa.JSON(), nullable=False),
    sa.Column('symbol', sa.String(length=40), nullable=False),
    sa.Column('start_date', sa.String(length=10), nullable=False),
    sa.Column('end_date', sa.String(length=10), nullable=False),
    sa.Column('capital', sa.Numeric(28, 8), nullable=False),
    sa.Column('slippage_pct', sa.Numeric(28, 8), nullable=False),
    sa.Column('summary', sa.JSON(), nullable=False),
    sa.Column('detail', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_backtests_workspace_id'), 'backtests', ['workspace_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_backtests_workspace_id'), table_name='backtests')
    op.drop_table('backtests')
