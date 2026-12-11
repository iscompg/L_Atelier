"""Approved scoped memories and sanitized recoverable agent runs."""
from alembic import op

revision = "0007"
down_revision = "0006"

def upgrade():
    op.execute("""CREATE TABLE agent_memory (
      id uuid PRIMARY KEY, restaurant_id integer NOT NULL REFERENCES restaurants,
      author bigint NOT NULL REFERENCES users, editor bigint NOT NULL REFERENCES users,
      audience text NOT NULL CHECK(audience IN ('personal','management','owner')),
      kind text NOT NULL CHECK(kind IN ('preference','goal','decision','feedback')),
      topic text NOT NULL, secondary text NOT NULL, choice text NOT NULL,
      revision integer NOT NULL DEFAULT 1, approved_by bigint REFERENCES users,
      approved_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now(), expires_at timestamptz NOT NULL,
      embedding public.vector(768), UNIQUE(restaurant_id,id))""")
    op.execute("""CREATE UNIQUE INDEX agent_memory_duplicate ON agent_memory
      (restaurant_id,audience,(CASE WHEN audience='personal' THEN author ELSE 0 END),kind,topic,secondary,choice)""")
    op.execute("""CREATE TABLE agent_run (
      id uuid PRIMARY KEY, restaurant_id integer NOT NULL, user_id bigint NOT NULL REFERENCES users,
      goal_id uuid NOT NULL, goal_revision integer NOT NULL, attempt integer NOT NULL DEFAULT 0,
      status text NOT NULL DEFAULT 'ready', node text NOT NULL DEFAULT 'planner',
      plan jsonb NOT NULL DEFAULT '{}', tools text[] NOT NULL DEFAULT '{}', outcomes text[] NOT NULL DEFAULT '{}',
      updated_at timestamptz NOT NULL DEFAULT now(), lease_until timestamptz,
      expires_at timestamptz NOT NULL,
      FOREIGN KEY(restaurant_id,goal_id) REFERENCES agent_memory(restaurant_id,id) ON DELETE CASCADE)""")

def downgrade():
    op.execute("DROP TABLE agent_run")
    op.execute("DROP TABLE agent_memory")
