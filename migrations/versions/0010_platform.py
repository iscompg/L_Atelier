"""Platform administration: administrators, invitations, restaurant requests and an audit of administrative actions.

Platform administrators are global and separate from the restaurant-scoped roles. Nobody becomes one through the API:
the first and later administrators are created from a terminal with database access (python -m app.platform create-admin).
No existing account is promoted. Administrators hold no restaurant membership, so they cannot read a restaurant's operations.
"""
from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade():
    op.execute("""CREATE TABLE platform_admins (
        user_id bigint PRIMARY KEY REFERENCES users,
        granted_at timestamptz NOT NULL DEFAULT now(),
        granted_via text NOT NULL CHECK (granted_via IN ('console')))""")
    op.execute("""CREATE TABLE invitations (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        token_hash text NOT NULL UNIQUE,
        restaurant_id integer NOT NULL REFERENCES restaurants,
        role text NOT NULL CHECK (role IN ('owner','manager','kitchen_staff','service_staff')),
        username text NOT NULL CHECK (username = lower(username)),
        created_by bigint NOT NULL REFERENCES users,
        created_at timestamptz NOT NULL DEFAULT now(),
        expires_at timestamptz NOT NULL,
        accepted_at timestamptz, accepted_by bigint REFERENCES users,
        revoked_at timestamptz,
        CHECK (accepted_at IS NULL OR revoked_at IS NULL))""")
    op.execute("CREATE INDEX ix_invitations_restaurant ON invitations(restaurant_id, id DESC)")
    op.execute("""CREATE TABLE restaurant_requests (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        user_id bigint NOT NULL REFERENCES users,
        name text NOT NULL, location text NOT NULL, cuisine text NOT NULL, operating_hours text NOT NULL,
        status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
        created_at timestamptz NOT NULL DEFAULT now(),
        decided_by bigint REFERENCES users, decided_at timestamptz, note text,
        restaurant_id integer REFERENCES restaurants)""")
    op.execute("CREATE UNIQUE INDEX one_pending_request ON restaurant_requests(user_id) WHERE status='pending'")
    op.execute("""CREATE TABLE platform_audit (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        actor bigint REFERENCES users,
        action text NOT NULL,
        restaurant_id integer REFERENCES restaurants,
        subject_user bigint REFERENCES users,
        detail jsonb NOT NULL DEFAULT '{}'::jsonb,
        recorded_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX ix_platform_audit_recent ON platform_audit(id DESC)")


def downgrade():
    raise RuntimeError("Forward-only migration preserves administrators, invitations, requests and the audit log.")
