"""add github refresh token and expiry columns on users"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("github_refresh_token_enc", sa.Text(), nullable=True))
        batch.add_column(sa.Column("github_token_expires_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("github_refresh_token_expires_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("github_refresh_token_expires_at")
        batch.drop_column("github_token_expires_at")
        batch.drop_column("github_refresh_token_enc")
