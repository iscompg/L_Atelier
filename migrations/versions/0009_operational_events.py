"""When orders were started and finished, what was delivered or wasted, and imported order logs.

Nothing is filled in for existing orders: their times were not recorded and are not estimated.
"""
from alembic import op

revision = "0009"
down_revision = "0008"

SCOPE = "nullif(current_setting('arora.restaurant_id', true),'')::integer"
OWNER = f"restaurant_id integer NOT NULL DEFAULT ({SCOPE}) REFERENCES restaurants"
TABLES = {
    # The time a status change was saved. Received time is orders.created_at. Each status can occur once per order.
    "order_events": ("order_id, status, occurred_at, recorded_by, reason", f"""{OWNER}, order_id integer NOT NULL,
        status text NOT NULL CHECK(status IN ('preparing','completed','cancelled')),
        occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(), recorded_by bigint REFERENCES users, reason text,
        PRIMARY KEY(restaurant_id,order_id,status),
        FOREIGN KEY(restaurant_id,order_id) REFERENCES tenant_orders(restaurant_id,id),
        CHECK(reason IS NULL OR status='cancelled')"""),
    # Stock received or thrown away, as entered by a person. ordered_at gives the actual lead time of a delivery.
    "inventory_movements": ("id, ingredient_id, kind, quantity, occurred_at, ordered_at, supplier_id, cost_paise, reference, reason, recorded_by, recorded_at",
        f"""{OWNER}, id bigint GENERATED ALWAYS AS IDENTITY, ingredient_id integer NOT NULL,
        kind text NOT NULL CHECK(kind IN ('delivery','waste')), quantity numeric NOT NULL CHECK(quantity > 0),
        occurred_at timestamptz NOT NULL, ordered_at timestamptz CHECK(ordered_at <= occurred_at), supplier_id integer,
        cost_paise bigint CHECK(cost_paise >= 0), reference text, reason text, recorded_by bigint REFERENCES users,
        recorded_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(restaurant_id,id),
        FOREIGN KEY(restaurant_id,ingredient_id) REFERENCES tenant_inventory(restaurant_id,id),
        FOREIGN KEY(restaurant_id,supplier_id) REFERENCES tenant_suppliers(restaurant_id,id),
        CHECK(kind='delivery' OR (ordered_at IS NULL AND supplier_id IS NULL AND cost_paise IS NULL))"""),
    # Past orders from another system, one row per dish. Kept apart from orders, so an import never creates live work.
    "order_log": ("order_ref, menu_id, quantity, received_at, started_at, completed_at, cancelled_at", f"""{OWNER}, order_ref text NOT NULL,
        menu_id integer NOT NULL, quantity integer NOT NULL CHECK(quantity > 0), received_at timestamptz NOT NULL,
        started_at timestamptz CHECK(started_at >= received_at), completed_at timestamptz CHECK(completed_at >= coalesce(started_at,received_at)),
        cancelled_at timestamptz CHECK(cancelled_at >= coalesce(started_at,received_at)), PRIMARY KEY(restaurant_id,order_ref,menu_id),
        FOREIGN KEY(restaurant_id,menu_id) REFERENCES tenant_menu(restaurant_id,id), CHECK(completed_at IS NULL OR cancelled_at IS NULL)"""),
}


def upgrade():
    for name, (columns, body) in TABLES.items():
        op.execute(f"CREATE TABLE tenant_{name} ({body})")
        op.execute(f"CREATE VIEW {name} WITH (security_barrier=true) AS SELECT {columns} FROM tenant_{name} "
                   f"WHERE restaurant_id={SCOPE} WITH LOCAL CHECK OPTION")
    op.execute("CREATE UNIQUE INDEX inventory_movement_reference ON tenant_inventory_movements(restaurant_id,kind,reference,ingredient_id) WHERE reference IS NOT NULL")
    op.execute("CREATE INDEX order_log_received ON tenant_order_log(restaurant_id,received_at)")


def downgrade():
    raise RuntimeError("Forward-only migration preserves recorded events.")
