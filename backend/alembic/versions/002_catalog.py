"""Public tool overrides and anonymous daily counters."""

from alembic import op

revision = "002_catalog"
down_revision = "001_foundation"


def upgrade():
    op.execute("""
        CREATE TABLE tool_settings (
            tool_id text PRIMARY KEY, enabled boolean NOT NULL,
            position integer NOT NULL CHECK (position BETWEEN 0 AND 9999)
        )
    """)
    op.execute("""
        CREATE TABLE usage_daily (
            day date NOT NULL, tool_id text NOT NULL, uses bigint NOT NULL DEFAULT 0,
            PRIMARY KEY(day, tool_id)
        )
    """)
    op.execute("""
        CREATE TABLE usage_receipts (
            event_id uuid PRIMARY KEY, day date NOT NULL
        )
    """)
    op.execute("CREATE INDEX receipts_by_day ON usage_receipts(day)")


def downgrade():
    for table in ("usage_receipts", "usage_daily", "tool_settings"):
        op.drop_table(table)
