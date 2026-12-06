"""Prevent duplicate predictions per stock, as-of date, and model version."""
from alembic import op
import sqlalchemy as sa


revision = "0003_unique_prediction_version"
down_revision = "0002_verified_nse_stocks"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "uq_prediction_stock_date_version",
        "prediction_history",
        ["stock_id", "as_of_date", "model_version"],
        unique=True,
        sqlite_where=sa.text("stock_id IS NOT NULL AND model_version IS NOT NULL"),
    )


def downgrade():
    op.drop_index("uq_prediction_stock_date_version", table_name="prediction_history")
