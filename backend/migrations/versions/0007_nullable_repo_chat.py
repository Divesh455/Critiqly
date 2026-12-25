"""allow null repository_id on conversations and tasks for general chat"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.alter_column("repository_id", existing_type=sa.Uuid(), nullable=True)
    with op.batch_alter_table("tasks") as batch:
        batch.alter_column("repository_id", existing_type=sa.Uuid(), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("tasks") as batch:
        batch.alter_column("repository_id", existing_type=sa.Uuid(), nullable=False)
    with op.batch_alter_table("conversations") as batch:
        batch.alter_column("repository_id", existing_type=sa.Uuid(), nullable=False)
