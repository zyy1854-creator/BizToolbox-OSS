"""Managed HTTPS links are separate from registered tools."""

from alembic import op

revision = "005_links"
down_revision = "004_identity"


def upgrade():
    op.execute("""CREATE TABLE external_links (
 id uuid PRIMARY KEY,name text NOT NULL,url text NOT NULL,
 enabled boolean NOT NULL,position integer NOT NULL CHECK(position BETWEEN 0 AND 9999)
 )""")


def downgrade():
    op.execute("DROP TABLE external_links")
