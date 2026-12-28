"""issues, subscribers, deliveries ve tekillik kısıtları"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "issues",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('draft', 'published')", name="issues_status_check"),
        sa.CheckConstraint(
            "(status = 'published') = (published_at IS NOT NULL)", name="issues_published_at_check"
        ),
    )
    op.create_table(
        "subscribers",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("unsubscribe_token", sa.String(128), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active', 'unsubscribed')", name="subscribers_status_check"),
    )
    op.create_table(
        "deliveries",
        sa.Column("issue_id", sa.String(32), sa.ForeignKey("issues.id"), primary_key=True),
        sa.Column("subscriber_id", sa.String(32), sa.ForeignKey("subscribers.id"), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("claimed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('pending', 'sent')", name="deliveries_status_check"),
    )
    op.create_index("deliveries_pending_idx", "deliveries", ["status"], postgresql_where="status = 'pending'")


def downgrade() -> None:
    op.drop_table("deliveries")
    op.drop_table("subscribers")
    op.drop_table("issues")
