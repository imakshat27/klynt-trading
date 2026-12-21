"""broker api usage

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-21 13:30:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0002'
down_revision: str | Sequence[str] | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('broker_api_usage',
    sa.Column('connection_id', sa.String(length=40), nullable=False),
    sa.Column('trading_date', sa.String(length=10), nullable=False),
    sa.Column('bucket', sa.String(length=20), nullable=False),
    sa.Column('used', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['connection_id'], ['broker_connections.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('connection_id', 'trading_date', 'bucket')
    )


def downgrade() -> None:
    op.drop_table('broker_api_usage')
