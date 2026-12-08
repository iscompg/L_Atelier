"""Synthetic operations. Existing inventory is the opening stock at cutover."""
from alembic import op

revision = "0002"
down_revision = "0001"

SQL = """
ALTER TABLE inventory ALTER COLUMN quantity TYPE numeric USING quantity::text::numeric,
 ALTER COLUMN reorder_level TYPE numeric USING reorder_level::text::numeric;
CREATE TABLE restaurant_tables (
 id integer PRIMARY KEY, seats integer NOT NULL CHECK (seats > 0)
);
CREATE TABLE staff_skills (
 staff_id integer REFERENCES staff, skill text, PRIMARY KEY (staff_id, skill)
);
CREATE TABLE staff_shifts (
 staff_id integer REFERENCES staff, starts_at timestamptz, ends_at timestamptz NOT NULL,
 PRIMARY KEY (staff_id, starts_at), CHECK (ends_at > starts_at)
);
CREATE TABLE kitchen_stations (
 id integer PRIMARY KEY, name text UNIQUE NOT NULL, capacity integer NOT NULL CHECK (capacity > 0)
);
CREATE TABLE menu_stations (
 menu_id integer PRIMARY KEY REFERENCES menu, station_id integer NOT NULL REFERENCES kitchen_stations
);
CREATE TABLE recipe_quantities (
 menu_id integer REFERENCES menu, ingredient_id integer REFERENCES inventory,
 quantity numeric NOT NULL CHECK (quantity > 0), PRIMARY KEY (menu_id, ingredient_id)
);
CREATE TABLE suppliers (id integer PRIMARY KEY, name text UNIQUE NOT NULL);
CREATE TABLE inventory_suppliers (
 ingredient_id integer REFERENCES inventory, supplier_id integer REFERENCES suppliers,
 lead_days integer NOT NULL CHECK (lead_days >= 0), PRIMARY KEY (ingredient_id, supplier_id)
);
CREATE TABLE inventory_usage (
 order_id integer REFERENCES orders, ingredient_id integer REFERENCES inventory,
 quantity numeric NOT NULL CHECK (quantity > 0), PRIMARY KEY (order_id, ingredient_id)
);
INSERT INTO metadata VALUES ('operations_source','synthetic');
INSERT INTO restaurant_tables SELECT i, CASE WHEN i <= 5 THEN 2 WHEN i <= 12 THEN 4 ELSE 6 END
 FROM generate_series(1,15) AS i;
UPDATE staff SET role='waiter' WHERE id IN (4,5) AND role='server';
INSERT INTO staff VALUES (6,'Chef D','chef',0),(7,'Waiter C','waiter',0),
 (8,'Waiter D','waiter',0),(9,'Waiter E','waiter',0),(10,'Manager A','manager',0);
INSERT INTO staff_skills VALUES (1,'grilling'),(2,'curries'),(3,'rice cookery'),(6,'lentil cookery'),
 (4,'table service'),(5,'table service'),(7,'table service'),(8,'table service'),
 (9,'table service'),(10,'shift supervision');
INSERT INTO staff_shifts SELECT id,
 timestamptz '2026-12-05 16:00+05:30' + (1-available)*interval '1 day',
 timestamptz '2026-12-05 23:00+05:30' + (1-available)*interval '1 day' FROM staff;
INSERT INTO kitchen_stations VALUES (1,'Grill',2),(2,'Curry range',2),(3,'Rice cooker',1),(4,'Dal range',1);
INSERT INTO menu_stations VALUES (1,1),(2,2),(3,3),(4,4);
INSERT INTO inventory VALUES (5,'Oil','litre',5,1),(6,'Cumin','kg',1,0.2);
INSERT INTO recipe_quantities VALUES (1,1,0.2),(1,5,0.01),(2,2,0.25),(2,5,0.02),
 (3,3,0.1),(3,6,0.002),(4,4,0.12),(4,5,0.01),(4,6,0.002);
INSERT INTO suppliers VALUES (1,'Demo Fresh Supply'),(2,'Demo Pantry Supply');
INSERT INTO inventory_suppliers VALUES (1,1,1),(2,1,1),(3,2,2),(4,2,2),(5,2,3),(6,2,3);
"""


def upgrade():
    for statement in SQL.split(";"):
        if statement.strip():
            op.execute(statement)


def downgrade():
    raise RuntimeError("Forward-only migration preserves operational records")
