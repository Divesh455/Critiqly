"""add phase 3 chunk isolation metadata columns"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("code_chunks") as batch:
        batch.add_column(sa.Column("user_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("repository_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("commit_sha", sa.String(length=64), nullable=True))
        batch.add_column(
            sa.Column(
                "content_type",
                sa.String(length=30),
                nullable=False,
                server_default="source_code",
            )
        )
        batch.add_column(sa.Column("embedding_model", sa.String(length=100), nullable=True))
        batch.create_index(op.f("ix_code_chunks_user_id"), ["user_id"])
        batch.create_index(op.f("ix_code_chunks_repository_id"), ["repository_id"])
        batch.create_foreign_key(
            "fk_code_chunks_user_id_users", "users", ["user_id"], ["id"], ondelete="CASCADE"
        )
        batch.create_foreign_key(
            "fk_code_chunks_repository_id_repositories",
            "repositories",
            ["repository_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    with op.batch_alter_table("code_chunks") as batch:
        batch.drop_constraint("fk_code_chunks_repository_id_repositories", type_="foreignkey")
        batch.drop_constraint("fk_code_chunks_user_id_users", type_="foreignkey")
        batch.drop_index(op.f("ix_code_chunks_repository_id"))
        batch.drop_index(op.f("ix_code_chunks_user_id"))
        batch.drop_column("embedding_model")
        batch.drop_column("content_type")
        batch.drop_column("commit_sha")
        batch.drop_column("repository_id")
        batch.drop_column("user_id")
