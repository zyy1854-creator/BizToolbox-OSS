"""Private uploads, durable queue, attempts and per-job event numbers."""

from alembic import op

revision = "003_file_jobs"
down_revision = "002_catalog"


def upgrade():
    op.execute("""
 CREATE TABLE files (
  id uuid PRIMARY KEY, owner_id bigint NOT NULL REFERENCES users(id),
  kind text NOT NULL CHECK(kind IN ('input','output')),
  mime text NOT NULL, size_bytes bigint NOT NULL CHECK(size_bytes>=0),
  sha256 text, created_at timestamptz NOT NULL DEFAULT now(),
  -- A reservation is committed before any bytes are written. Linked files
  -- derive their lifetime exclusively from all referencing jobs.
  expires_at timestamptz, revoked_at timestamptz, purged_at timestamptz
 )""")
    op.execute("CREATE INDEX files_pending ON files(owner_id) WHERE purged_at IS NULL")
    op.execute("""
 CREATE TABLE jobs (
  id uuid PRIMARY KEY, owner_id bigint NOT NULL REFERENCES users(id),
  request_id uuid NOT NULL, parent_id uuid REFERENCES jobs(id),
  processor text NOT NULL, version text NOT NULL, params jsonb NOT NULL DEFAULT '{}',
  state text NOT NULL DEFAULT 'queued' CHECK(state IN
  ('queued','running','cancelling','succeeded','failed','cancelled')),
  created_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz, expires_at timestamptz, deleted_at timestamptz,
  generation integer NOT NULL DEFAULT 0, lease_until timestamptz,
  priority integer NOT NULL DEFAULT 0, heartbeat_at timestamptz,
  progress integer CHECK(progress BETWEEN 0 AND 100), error_code text,
  seq integer NOT NULL DEFAULT 1,
  UNIQUE(owner_id,request_id)
 )""")
    op.execute("CREATE INDEX jobs_queue ON jobs(state,priority DESC,created_at)")
    op.execute("CREATE INDEX jobs_user ON jobs(owner_id,created_at DESC)")
    op.execute("""
 CREATE TABLE job_files (
   job_id uuid NOT NULL REFERENCES jobs(id), file_id uuid NOT NULL REFERENCES files(id),
   position integer NOT NULL CHECK(position>=0),
   PRIMARY KEY(job_id,position), UNIQUE(job_id,file_id)
 )""")
    # Position zero is reserved for the single published output.
    op.execute("CREATE INDEX file_refs ON job_files(file_id)")
    op.execute("""
 CREATE TABLE job_events (
   job_id uuid NOT NULL REFERENCES jobs(id), seq integer NOT NULL,
   state text NOT NULL, progress integer, error_code text,
   created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(job_id,seq)
 )""")
    op.execute("""
 CREATE FUNCTION job_transition() RETURNS trigger LANGUAGE plpgsql AS $$
 BEGIN
   IF (NEW.state,NEW.progress,NEW.deleted_at) IS DISTINCT FROM
      (OLD.state,OLD.progress,OLD.deleted_at) THEN NEW.seq:=OLD.seq+1; END IF;
   IF OLD.finished_at IS NULL AND NEW.state IN ('succeeded','failed','cancelled') THEN
     NEW.finished_at:=clock_timestamp();
     NEW.expires_at:=NEW.finished_at+(SELECT retention_minutes FROM settings WHERE id=1)*interval '1 minute';
     NEW.lease_until:=NULL;
   END IF;
   RETURN NEW;
 END $$""")
    op.execute(
        "CREATE TRIGGER set_job_state BEFORE UPDATE ON jobs FOR EACH ROW EXECUTE FUNCTION job_transition()"
    )
    op.execute("""
 CREATE FUNCTION record_job_event() RETURNS trigger LANGUAGE plpgsql AS $$
 BEGIN
   IF TG_OP='INSERT' OR NEW.seq<>OLD.seq THEN
     INSERT INTO job_events(job_id,seq,state,progress,error_code)
       VALUES(NEW.id,NEW.seq,NEW.state,NEW.progress,NEW.error_code);
   END IF;
   RETURN NULL;
 END $$""")
    op.execute(
        "CREATE TRIGGER job_event AFTER INSERT OR UPDATE ON jobs FOR EACH ROW EXECUTE FUNCTION record_job_event()"
    )


def downgrade():
    for table in ("job_events", "job_files", "jobs", "files"):
        op.execute(f"DROP TABLE {table}")
    op.execute("DROP FUNCTION record_job_event()")
    op.execute("DROP FUNCTION job_transition()")
