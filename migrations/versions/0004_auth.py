"""Authentication and transaction-local restaurant scope."""
from alembic import op
from sqlalchemy import inspect

revision = "0004"
down_revision = "0003"


def upgrade():
    op.execute("""CREATE TABLE users (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        username text NOT NULL UNIQUE CHECK (username=lower(username)),
        password_hash text NOT NULL)""")
    op.execute("""CREATE TABLE restaurant_memberships (
        user_id bigint REFERENCES users NOT NULL, restaurant_id integer REFERENCES restaurants NOT NULL,
        role text NOT NULL CHECK(role IN ('owner','manager','kitchen_staff','service_staff')),
        PRIMARY KEY(user_id,restaurant_id))""")
    op.execute("CREATE INDEX ix_memberships_restaurant ON restaurant_memberships(restaurant_id,user_id)")
    op.execute("""CREATE TABLE auth_sessions (
        token_hash text PRIMARY KEY, user_id bigint NOT NULL REFERENCES users,
        restaurant_id integer REFERENCES restaurants,
        expires_at timestamptz NOT NULL)""")
    op.execute("CREATE INDEX ix_sessions_expiry ON auth_sessions(expires_at)")
    scope = "nullif(current_setting('arora.restaurant_id', true),'')::integer"
    inspector = inspect(op.get_bind())
    for table in ("menu","inventory","staff","orders","order_items","metadata","balaji_items","balaji_sales",
                  "restaurant_tables","staff_skills","staff_shifts","kitchen_stations","menu_stations",
                  "recipe_quantities","suppliers","inventory_suppliers","inventory_usage"):
        columns = ", ".join(c["name"] for c in inspector.get_columns(table))
        op.execute(f"ALTER TABLE tenant_{table} ALTER restaurant_id SET DEFAULT ({scope})")
        op.execute(f"CREATE OR REPLACE VIEW {table} WITH (security_barrier=true) AS "
                   f"SELECT {columns} FROM tenant_{table} WHERE restaurant_id={scope} WITH LOCAL CHECK OPTION")


def downgrade():
    raise RuntimeError("Forward-only migration preserves accounts and sessions.")
