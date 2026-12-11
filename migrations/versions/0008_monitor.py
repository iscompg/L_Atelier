"""Tenant monitoring configuration, alert episodes and human decisions."""
from alembic import op
revision = "0008"
down_revision = "0007"

def upgrade():
    op.execute("""CREATE TABLE monitor_config (
        restaurant_id integer PRIMARY KEY REFERENCES restaurants, granted_by bigint NOT NULL REFERENCES users,
        enabled boolean NOT NULL, interval_seconds integer NOT NULL, cooldown_seconds integer NOT NULL,
        expiry_minutes integer NOT NULL, kitchen_percent integer NOT NULL, staffing jsonb NOT NULL,
        include_context boolean NOT NULL, next_run timestamptz NOT NULL DEFAULT now())""")
    op.execute("""CREATE TABLE monitor_alert (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, restaurant_id integer NOT NULL REFERENCES restaurants,
        kind text NOT NULL, resource text NOT NULL, severity text NOT NULL, evidence jsonb NOT NULL,
        first_seen timestamptz NOT NULL DEFAULT now(), last_seen timestamptz NOT NULL DEFAULT now(),
        resolved_at timestamptz, next_review timestamptz NOT NULL DEFAULT now(), UNIQUE(restaurant_id,id))""")
    op.execute("CREATE UNIQUE INDEX monitor_open ON monitor_alert(restaurant_id,kind,resource) WHERE resolved_at IS NULL")
    op.execute("""CREATE TABLE monitor_proposal (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,restaurant_id integer NOT NULL,alert_id bigint NOT NULL,
        action text NOT NULL,evidence jsonb NOT NULL,trace jsonb NOT NULL,status text NOT NULL DEFAULT 'pending',
        created_at timestamptz NOT NULL DEFAULT now(),expires_at timestamptz NOT NULL,
        reviewer bigint REFERENCES users,reviewed_at timestamptz,feedback text NOT NULL DEFAULT '',
        FOREIGN KEY(restaurant_id,alert_id) REFERENCES monitor_alert(restaurant_id,id))""")
    op.execute("CREATE UNIQUE INDEX monitor_pending ON monitor_proposal(alert_id) WHERE status='pending'")
    op.execute("""CREATE TABLE monitor_audit (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,restaurant_id integer NOT NULL REFERENCES restaurants,
        actor bigint REFERENCES users, event text NOT NULL, alert_id bigint, proposal_id bigint,
        detail jsonb NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp())""")
    op.execute("CREATE INDEX monitor_due ON monitor_config(next_run) WHERE enabled")
    op.execute("CREATE INDEX monitor_audit_tenant ON monitor_audit(restaurant_id,id DESC)")

def downgrade():
    for table in ("monitor_audit","monitor_proposal","monitor_alert","monitor_config"):
        op.execute("DROP TABLE "+table)
