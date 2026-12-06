"""Add prediction outcome reconciliation fields."""
from alembic import op
import sqlalchemy as sa

revision = "0004_prediction_intelligence"
down_revision = "0003_unique_prediction_version"
branch_labels = None
depends_on = None


def upgrade():
    columns = {item["name"] for item in sa.inspect(op.get_bind()).get_columns("prediction_history")}
    with op.batch_alter_table("prediction_history") as batch:
        if "signed_error" not in columns:
            batch.add_column(sa.Column("signed_error", sa.Numeric(18, 6), nullable=True))
        if "reconciled_at" not in columns:
            batch.add_column(sa.Column("reconciled_at", sa.DateTime(), nullable=True))


def downgrade():
    with op.batch_alter_table("prediction_history") as batch:
        batch.drop_column("reconciled_at")
        batch.drop_column("signed_error")
