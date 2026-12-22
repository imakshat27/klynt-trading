"""strategy runs

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-22 16:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0006'
down_revision: str | Sequence[str] | None = '0005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('strategy_runs',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('workspace_id', sa.String(length=40), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('strategy', sa.String(length=40), nullable=False),
    sa.Column('strategy_version', sa.Integer(), nullable=False),
    sa.Column('params', sa.JSON(), nullable=False),
    sa.Column('symbol', sa.String(length=40), nullable=False),
    sa.Column('capital', sa.Numeric(28, 8), nullable=False),
    sa.Column('slippage_pct', sa.Numeric(28, 8), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('schedule', sa.JSON(), nullable=False),
    sa.Column('stop_from', sa.String(length=10), nullable=True),
    sa.Column('prices_from', sa.String(length=10), nullable=False),
    sa.Column('last_day', sa.String(length=10), nullable=False),
    sa.Column('last_price_day', sa.String(length=10), nullable=False),
    sa.Column('last_close', sa.Numeric(28, 8), nullable=False),
    sa.Column('equity', sa.Numeric(28, 8), nullable=False),
    sa.Column('benchmark', sa.Numeric(28, 8), nullable=False),
    sa.Column('book', sa.JSON(), nullable=False),
    sa.Column('problem', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_strategy_runs_workspace_id'), 'strategy_runs', ['workspace_id'], unique=False)
    op.create_index(op.f('ix_strategy_runs_status'), 'strategy_runs', ['status'], unique=False)
    op.create_table('strategy_run_days',
    sa.Column('run_id', sa.String(length=40), nullable=False),
    sa.Column('trading_date', sa.String(length=10), nullable=False),
    sa.Column('close', sa.Numeric(28, 8), nullable=False),
    sa.Column('equity', sa.Numeric(28, 8), nullable=False),
    sa.Column('benchmark', sa.Numeric(28, 8), nullable=False),
    sa.Column('signal', sa.String(length=4), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['run_id'], ['strategy_runs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('run_id', 'trading_date')
    )
    op.create_table('strategy_run_events',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('run_id', sa.String(length=40), nullable=False),
    sa.Column('trading_date', sa.String(length=10), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('quantity', sa.Integer(), nullable=True),
    sa.Column('price', sa.Numeric(28, 8), nullable=True),
    sa.Column('charges', sa.Numeric(28, 8), nullable=True),
    sa.Column('pnl', sa.Numeric(28, 8), nullable=True),
    sa.Column('detail', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['run_id'], ['strategy_runs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_strategy_run_events_run_id'), 'strategy_run_events', ['run_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_strategy_run_events_run_id'), table_name='strategy_run_events')
    op.drop_table('strategy_run_events')
    op.drop_table('strategy_run_days')
    op.drop_index(op.f('ix_strategy_runs_status'), table_name='strategy_runs')
    op.drop_index(op.f('ix_strategy_runs_workspace_id'), table_name='strategy_runs')
    op.drop_table('strategy_runs')
