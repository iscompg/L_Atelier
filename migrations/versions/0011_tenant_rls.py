"""Row-level security on every restaurant-owned table, keyed to the request's restaurant.

A defence in depth beneath the application's own checks: a query that forgets its restaurant filter, reads a base table
directly, or runs with no restaurant selected sees and changes no other restaurant's rows. Rows are visible and writable
only when restaurant_id equals arora.restaurant_id, which authorize() sets for the request's transaction after checking
membership. With no setting, nothing is visible and every insert is refused.

This does not stop a holder of the application role's password: that role may still choose any arora.restaurant_id
(docs/security.md). Table owners (the migration role) are not filtered, so migrations and the document index still work.

The monitoring worker must find the next due restaurant before it can select one; latelier_claim_due_monitor() does that
as the table owner and returns only the restaurant id, with the row locked for the worker's transaction.
Reversible: downgrade removes the policies and the two functions and leaves every row as it was.
"""
from alembic import op

revision = "0011"
down_revision = "0010"

TENANT = ("menu", "inventory", "inventory_movements", "inventory_suppliers", "inventory_usage", "staff", "staff_skills",
          "staff_shifts", "orders", "order_items", "order_events", "order_log", "metadata", "balaji_items", "balaji_sales",
          "restaurant_tables", "kitchen_stations", "menu_stations", "recipe_quantities", "suppliers")
DIRECT = ("kb_document", "kb_chunk", "agent_memory", "agent_run", "monitor_config", "monitor_alert", "monitor_proposal",
          "monitor_audit", "import_audit")
TABLES = tuple("tenant_" + t for t in TENANT) + DIRECT
POLICY = "restaurant_isolation"


def upgrade():
    schema = op.get_bind().exec_driver_sql("SELECT current_schema()").scalar_one()
    # Malformed values fail the query instead of matching anything.
    op.execute("""CREATE FUNCTION latelier_restaurant() RETURNS integer LANGUAGE sql STABLE PARALLEL SAFE
        AS $$ SELECT nullif(current_setting('arora.restaurant_id', true), '')::integer $$""")
    for table in TABLES:
        # kb_chunk is created by python -m app.knowledge_index, which adds this policy itself when it runs later.
        if op.get_bind().exec_driver_sql("SELECT to_regclass(%s)", (table,)).scalar() is None:
            continue
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {POLICY} ON {table}
            USING (restaurant_id = latelier_restaurant()) WITH CHECK (restaurant_id = latelier_restaurant())""")
    op.execute(f"""CREATE FUNCTION latelier_claim_due_monitor() RETURNS integer LANGUAGE sql SECURITY DEFINER
        SET search_path = "{schema}", pg_temp AS $$
        SELECT c.restaurant_id FROM monitor_config c WHERE c.enabled AND c.next_run <= clock_timestamp()
          AND EXISTS (SELECT FROM restaurant_memberships m WHERE m.restaurant_id = c.restaurant_id
                      AND m.user_id = c.granted_by AND m.role IN ('owner', 'manager'))
        ORDER BY c.next_run, c.restaurant_id LIMIT 1 FOR UPDATE OF c SKIP LOCKED $$""")
    op.execute("REVOKE ALL ON FUNCTION latelier_claim_due_monitor() FROM PUBLIC")


def downgrade():
    op.execute("DROP FUNCTION latelier_claim_due_monitor()")
    for table in TABLES:
        if op.get_bind().exec_driver_sql("SELECT to_regclass(%s)", (table,)).scalar() is None:
            continue
        op.execute(f"DROP POLICY IF EXISTS {POLICY} ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION latelier_restaurant()")
