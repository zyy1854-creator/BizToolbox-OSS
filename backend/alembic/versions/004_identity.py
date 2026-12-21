"""Enterprise identities and browser-bound, single-use authorization flows."""

from alembic import op

revision = "004_identity"
down_revision = "003_file_jobs"


def upgrade():
    op.execute("ALTER TABLE users ALTER COLUMN password_hash DROP NOT NULL")
    op.execute("ALTER TABLE sessions ADD COLUMN authenticated_at timestamptz")
    op.execute("ALTER TABLE sessions ALTER COLUMN authenticated_at SET DEFAULT now()")
    op.execute("""
    CREATE TABLE user_identities (
      user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      provider text NOT NULL CHECK (provider IN ('dingtalk','feishu','wecom')),
      tenant text NOT NULL, application text NOT NULL, subject text NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY(provider,tenant,application,subject),
      UNIQUE(user_id,provider,tenant,application)
    )""")
    op.execute("""
    CREATE TABLE auth_flows (
      state_hash char(64) PRIMARY KEY, browser_hash char(64) NOT NULL,
      provider text NOT NULL, tenant text NOT NULL, application text NOT NULL,
      channel text NOT NULL, return_to text NOT NULL,
      bind_user bigint REFERENCES users(id) ON DELETE CASCADE,
      session_hash char(64) NOT NULL,
      expires_at timestamptz NOT NULL DEFAULT now()+interval '5 minutes'
    )""")
    op.execute("CREATE INDEX auth_flow_expiry ON auth_flows(expires_at)")


def downgrade():
    # Restore the constraint first. Refuse a lossy downgrade with SSO-only users.
    op.execute("ALTER TABLE users ALTER COLUMN password_hash SET NOT NULL")
    op.drop_table("auth_flows")
    op.drop_table("user_identities")
    op.execute("ALTER TABLE sessions DROP COLUMN authenticated_at")
