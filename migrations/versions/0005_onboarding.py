"""Restaurant onboarding profiles and import receipts."""
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    op.execute("ALTER TABLE restaurants ADD location text, ADD cuisine text, ADD operating_hours text")
    op.execute("""CREATE TABLE import_audit (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        restaurant_id integer NOT NULL REFERENCES restaurants,
        user_id bigint NOT NULL REFERENCES users,
        dataset text NOT NULL, digest text NOT NULL, row_count integer NOT NULL,
        status text NOT NULL CHECK(status IN ('applied','rejected')),
        created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("CREATE UNIQUE INDEX import_receipt ON import_audit(restaurant_id,dataset,digest) WHERE status='applied'")
    op.execute("CREATE INDEX import_history ON import_audit(restaurant_id,id DESC)")


def downgrade():
    raise RuntimeError("Forward-only migration preserves profiles and import history.")
