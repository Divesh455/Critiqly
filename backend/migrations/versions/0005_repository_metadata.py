"""add phase 2 repository metadata columns"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("repositories") as batch:
        batch.add_column(sa.Column("github_repo_id", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("repository_full_name", sa.String(length=201), nullable=True))
        batch.add_column(sa.Column("default_branch", sa.String(length=100), nullable=True))
        batch.add_column(sa.Column("last_indexed_commit", sa.String(length=64), nullable=True))
        batch.add_column(
            sa.Column("is_private", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.add_column(sa.Column("updated_at", sa.DateTime(), nullable=True))
        batch.create_index(op.f("ix_repositories_github_repo_id"), ["github_repo_id"])
    op.execute("UPDATE repositories SET updated_at = created_at WHERE updated_at IS NULL")


def downgrade() -> None:
    with op.batch_alter_table("repositories") as batch:
        batch.drop_index(op.f("ix_repositories_github_repo_id"))
        batch.drop_column("updated_at")
        batch.drop_column("is_private")
        batch.drop_column("last_indexed_commit")
        batch.drop_column("default_branch")
        batch.drop_column("repository_full_name")
        batch.drop_column("github_repo_id")
