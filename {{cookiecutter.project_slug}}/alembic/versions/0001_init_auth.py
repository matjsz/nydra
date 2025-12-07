"""init auth

Revision ID: 0001_init_auth
Revises:
Create Date: 2024-05-26
"""

from alembic import op
import sqlalchemy as sa

revision = "0001_init_auth"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "api_keys",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("owner_email", sa.String(), nullable=True),
        sa.Column("key_prefix", sa.String(), nullable=False, index=True),
        sa.Column("key_hash", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False, default="consumer"),
        sa.Column("is_active", sa.Boolean(), nullable=False, default=True),
        sa.Column("rate_limit_per_sec", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("valid_from", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("rotated_from", sa.Integer(), nullable=True),
    )


def downgrade():
    op.drop_table("api_keys")
