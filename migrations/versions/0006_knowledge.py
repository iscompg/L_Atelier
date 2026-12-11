"""Restaurant documents; the optional vector index is provisioned after pgvector installation."""
from alembic import op

revision = "0006"
down_revision = "0005"

def upgrade():
    op.execute("""CREATE TABLE kb_document (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        restaurant_id integer NOT NULL REFERENCES restaurants(id), name text NOT NULL,
        audience text NOT NULL CHECK (audience IN ('owner','management','team')),
        sections jsonb NOT NULL, digest text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
        indexed_at timestamptz, UNIQUE(restaurant_id,id), UNIQUE(restaurant_id,digest,audience))""")

def downgrade():
    op.execute("DROP TABLE IF EXISTS kb_chunk")
    op.execute("DROP TABLE kb_document")
