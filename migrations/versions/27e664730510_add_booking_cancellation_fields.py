"""add booking cancellation fields

Revision ID: 27e664730510
Revises: 5a6b7c8d9e10
Create Date: 2026-10-14 19:19:54.670338

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '27e664730510'
down_revision = '5a6b7c8d9e10'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "bookings",
        sa.Column(
            "cancelled_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
    )
    op.add_column(
        "bookings",
        sa.Column(
            "refund_amount",
            sa.Numeric(10, 2),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "bookings",
        sa.Column(
            "refund_status",
            sa.String(length=20),
            server_default="none",
            nullable=False,
        ),
    )
    op.add_column(
        "bookings",
        sa.Column("refund_note", sa.Text(), nullable=True),
    )


def downgrade():
    pass
