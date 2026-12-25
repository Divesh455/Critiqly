"""add conversations table, task.conversation_id, and encrypted github token"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=140), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_conversations_repository_id"), "conversations", ["repository_id"])
    op.create_index(op.f("ix_conversations_user_id"), "conversations", ["user_id"])

    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("github_access_token_enc", sa.Text(), nullable=True))

    with op.batch_alter_table("tasks") as batch:
        batch.add_column(sa.Column("conversation_id", sa.Uuid(), nullable=True))
        batch.create_index(op.f("ix_tasks_conversation_id"), ["conversation_id"])
        batch.create_foreign_key(
            "fk_tasks_conversation_id_conversations",
            "conversations",
            ["conversation_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    with op.batch_alter_table("tasks") as batch:
        batch.drop_constraint("fk_tasks_conversation_id_conversations", type_="foreignkey")
        batch.drop_index(op.f("ix_tasks_conversation_id"))
        batch.drop_column("conversation_id")

    with op.batch_alter_table("users") as batch:
        batch.drop_column("github_access_token_enc")

    op.drop_index(op.f("ix_conversations_user_id"), table_name="conversations")
    op.drop_index(op.f("ix_conversations_repository_id"), table_name="conversations")
    op.drop_table("conversations")
