"""Initial, single-organization database."""

from alembic import op

revision = "001_foundation"
down_revision = None


def upgrade():
    op.execute("""
        CREATE TABLE settings (
            id integer PRIMARY KEY CHECK (id = 1),
            initialized boolean NOT NULL DEFAULT false,
            name text NOT NULL DEFAULT 'BizToolbox',
            logo text NOT NULL DEFAULT '',
            retention_minutes int NOT NULL DEFAULT 30 CHECK (retention_minutes BETWEEN 1 AND 10080),
            audit_days int NOT NULL DEFAULT 90 CHECK (audit_days BETWEEN 1 AND 3650),
            max_upload_mb int NOT NULL DEFAULT 50 CHECK (max_upload_mb BETWEEN 1 AND 1024),
            software boolean NOT NULL DEFAULT false,
            sharing boolean NOT NULL DEFAULT false,
            dingtalk boolean NOT NULL DEFAULT false,
            feishu boolean NOT NULL DEFAULT false,
            wecom boolean NOT NULL DEFAULT false,
            auto_register boolean NOT NULL DEFAULT false
        )
    """)
    op.execute("INSERT INTO settings(id) VALUES (1)")
    op.execute("""
        CREATE TABLE users (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            username text UNIQUE NOT NULL,
            display_name text NOT NULL,
            password_hash text NOT NULL,
            admin boolean NOT NULL DEFAULT false,
            active boolean NOT NULL DEFAULT true,
            must_change boolean NOT NULL DEFAULT true,
            failures integer NOT NULL DEFAULT 0,
            retry_after timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE sessions (
            digest char(64) PRIMARY KEY,
            user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at timestamptz NOT NULL
        )
    """)
    op.execute("CREATE INDEX sessions_by_user ON sessions(user_id)")
    op.execute("CREATE INDEX sessions_by_expiry ON sessions(expires_at)")
    op.execute("""
        CREATE TABLE heartbeats (
            service text PRIMARY KEY,
            seen_at timestamptz NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE audit_logs (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            actor_id bigint NOT NULL REFERENCES users(id),
            action text NOT NULL,
            target_id bigint REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX audit_logs_by_time ON audit_logs(created_at)")


def downgrade():
    for table in ("audit_logs", "heartbeats", "sessions", "users", "settings"):
        op.drop_table(table)
