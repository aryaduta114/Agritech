"""create users table for single operator

Revision ID: d6e78f6ba46b
Revises: 38f0ae468ea5
Create Date: 2026-12-15 10:38:12.977364

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd6e78f6ba46b'
down_revision: Union[str, Sequence[str], None] = '38f0ae468ea5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create single-operator users table additively."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table('users'):
        op.create_table(
            'users',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('username', sa.String(length=64), nullable=False),
            sa.Column('password_hash', sa.String(length=255), nullable=False),
            sa.Column('role', sa.String(length=32), nullable=False),
            sa.Column('is_active', sa.Boolean(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            mysql_charset='utf8mb4',
            mysql_collate='utf8mb4_unicode_ci',
            mysql_engine='InnoDB',
        )
        op.create_index(op.f('ix_users_username'), 'users', ['username'], unique=True)


def downgrade() -> None:
    """Drop users table."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table('users'):
        indexes = {idx['name'] for idx in inspector.get_indexes('users')}
        if 'ix_users_username' in indexes:
            op.drop_index(op.f('ix_users_username'), table_name='users')
        op.drop_table('users')
