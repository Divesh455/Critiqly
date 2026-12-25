"""add github oauth profile fields and repository github link"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.alter_column("password_hash", existing_type=sa.Text(), nullable=True)
        batch.add_column(sa.Column("github_id", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("github_login", sa.String(length=100), nullable=True))
        batch.add_column(sa.Column("display_name", sa.String(length=120), nullable=True))
        batch.add_column(sa.Column("avatar_url", sa.Text(), nullable=True))
        batch.create_index(op.f("ix_users_github_id"), ["github_id"], unique=True)

    with op.batch_alter_table("repositories") as batch:
        batch.add_column(sa.Column("github_owner", sa.String(length=100), nullable=True))
        batch.add_column(sa.Column("github_repo", sa.String(length=100), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("repositories") as batch:
        batch.drop_column("github_repo")
        batch.drop_column("github_owner")

    with op.batch_alter_table("users") as batch:
        batch.drop_index(op.f("ix_users_github_id"))
        batch.drop_column("avatar_url")
        batch.drop_column("display_name")
        batch.drop_column("github_login")
        batch.drop_column("github_id")
        batch.alter_column("password_hash", existing_type=sa.Text(), nullable=False)
