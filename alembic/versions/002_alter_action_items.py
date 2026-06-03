"""alter action_items: meeting_id nullable, add user_id

Revision ID: 002
Revises: 001
Create Date: 2026-06-03 00:01:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("action_items") as batch_op:
        batch_op.alter_column("meeting_id", nullable=True)
        batch_op.add_column(sa.Column("user_id", sa.Integer(), nullable=True))

    op.create_index("ix_action_items_user_id", "action_items", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_action_items_user_id", table_name="action_items")

    with op.batch_alter_table("action_items") as batch_op:
        batch_op.drop_column("user_id")
        batch_op.alter_column("meeting_id", nullable=False)
