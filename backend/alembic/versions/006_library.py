"""Private long-lived assets, software releases, moderated shares and downloads."""

from alembic import op

revision = "006_library"
down_revision = "005_links"


def upgrade():
    op.execute("""CREATE TABLE library_assets (
 id uuid PRIMARY KEY, owner_id bigint NOT NULL REFERENCES users(id),
 module text NOT NULL CHECK(module IN ('software','sharing')),
 extension text NOT NULL, size_bytes bigint NOT NULL CHECK(size_bytes>0),
 resource_id uuid, bound_revision integer, sha256 text, expires_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(expires_at IS NOT NULL OR (sha256 IS NOT NULL AND resource_id IS NOT NULL AND bound_revision IS NOT NULL))
 )""")
    op.execute(
        "CREATE INDEX asset_expiry ON library_assets(expires_at) WHERE expires_at IS NOT NULL"
    )
    op.execute("""CREATE TABLE software_categories (
 id uuid PRIMARY KEY, name text NOT NULL UNIQUE
 )""")
    op.execute("""CREATE TABLE software_releases (
 id uuid PRIMARY KEY, category_id uuid NOT NULL REFERENCES software_categories(id),
 name text NOT NULL, version text NOT NULL, description text NOT NULL, license_note text NOT NULL,
 enabled boolean NOT NULL, asset_id uuid UNIQUE REFERENCES library_assets(id), website text,
 revision integer NOT NULL DEFAULT 1, updated_at timestamptz NOT NULL DEFAULT now(),
 CHECK ((asset_id IS NULL) <> (website IS NULL)), UNIQUE(name,version)
 )""")
    op.execute("""CREATE TABLE shared_tools (
 id uuid PRIMARY KEY, author_id bigint NOT NULL REFERENCES users(id),
 name text NOT NULL, description text NOT NULL,
 asset_id uuid NOT NULL UNIQUE REFERENCES library_assets(id),
 state text NOT NULL CHECK(state IN ('pending','published','rejected','removed')),
 reason text NOT NULL DEFAULT '', revision integer NOT NULL DEFAULT 1,
 updated_at timestamptz NOT NULL DEFAULT now()
 )""")
    op.execute("CREATE INDEX share_visibility ON shared_tools(state,author_id)")
    op.execute("""CREATE TABLE download_logs (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 actor_id bigint NOT NULL REFERENCES users(id), module text NOT NULL,
 resource_id uuid NOT NULL, revision integer NOT NULL, asset_id uuid REFERENCES library_assets(id),
 created_at timestamptz NOT NULL DEFAULT now()
 )""")
    op.execute("CREATE INDEX downloads_by_time ON download_logs(created_at)")
    op.execute("CREATE INDEX jobs_by_finish ON jobs(finished_at,processor)")


def downgrade():
    op.execute("DROP INDEX jobs_by_finish")
    for table in (
        "download_logs",
        "shared_tools",
        "software_releases",
        "software_categories",
        "library_assets",
    ):
        op.execute(f"DROP TABLE {table}")
