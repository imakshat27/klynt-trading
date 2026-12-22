"""price history

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-22 12:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0004'
down_revision: str | Sequence[str] | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('daily_bars',
    sa.Column('exchange', sa.String(length=8), nullable=False),
    sa.Column('symbol', sa.String(length=40), nullable=False),
    sa.Column('trading_date', sa.String(length=10), nullable=False),
    sa.Column('open', sa.Numeric(28, 8), nullable=False),
    sa.Column('high', sa.Numeric(28, 8), nullable=False),
    sa.Column('low', sa.Numeric(28, 8), nullable=False),
    sa.Column('close', sa.Numeric(28, 8), nullable=False),
    sa.Column('volume', sa.BigInteger(), nullable=False),
    sa.PrimaryKeyConstraint('exchange', 'symbol', 'trading_date')
    )
    op.create_index(op.f('ix_daily_bars_trading_date'), 'daily_bars', ['trading_date'], unique=False)
    op.create_table('price_history_days',
    sa.Column('trading_date', sa.String(length=10), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('rows', sa.Integer(), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('trading_date')
    )


def downgrade() -> None:
    op.drop_table('price_history_days')
    op.drop_index(op.f('ix_daily_bars_trading_date'), table_name='daily_bars')
    op.drop_table('daily_bars')
