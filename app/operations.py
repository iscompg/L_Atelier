"""Synthetic restaurant operations on the existing demo menu."""
from fastapi import APIRouter, HTTPException, Request

router = APIRouter(prefix="/operations")


def read(request, statement):
    conn = request.state.conn
    return {"source": "synthetic" if request.state.restaurant_id==1 else "restaurant", "records": conn.exec_driver_sql(statement).mappings().all()}


@router.get("/tables")
def tables(request: Request):
    return read(request, "SELECT * FROM restaurant_tables ORDER BY id")


@router.get("/skills")
def skills(request: Request):
    return read(request, "SELECT * FROM staff_skills ORDER BY staff_id, skill")


@router.get("/shifts")
def shifts(request: Request):
    return read(request, "SELECT * FROM staff_shifts ORDER BY starts_at, staff_id")


# Each preparing order occupies one slot at each station its menu lines require.
LOAD = """
SELECT k.id, k.name, k.capacity, count(DISTINCT o.id) AS occupied
FROM kitchen_stations k LEFT JOIN menu_stations m ON m.station_id=k.id
LEFT JOIN order_items i ON i.menu_id=m.menu_id
LEFT JOIN orders o ON o.id=i.order_id AND o.status='preparing'
GROUP BY k.id, k.name, k.capacity
"""


@router.get("/stations")
def stations(request: Request):
    return read(request, LOAD + " ORDER BY k.id")


@router.get("/recipes")
def recipes(request: Request):
    return read(request, """
        SELECT r.*, i.ingredient, i.unit, m.station_id FROM recipe_quantities r
        JOIN inventory i ON i.id=r.ingredient_id JOIN menu_stations m USING(menu_id)
        ORDER BY r.menu_id, r.ingredient_id
    """)


@router.get("/suppliers")
def suppliers(request: Request):
    return read(request, """
        SELECT s.id, s.name, p.ingredient_id, p.lead_days FROM suppliers s
        JOIN inventory_suppliers p ON p.supplier_id=s.id ORDER BY s.id, p.ingredient_id
    """)


def start_preparation(conn, order_id):
    # The caller holds the order lock. Lock shared stations, then stock, in ID order.
    missing = conn.exec_driver_sql("""
        SELECT 1 FROM order_items i WHERE i.order_id=%s AND
        (NOT EXISTS (SELECT FROM recipe_quantities r WHERE r.menu_id=i.menu_id)
         OR NOT EXISTS (SELECT FROM menu_stations m WHERE m.menu_id=i.menu_id))
    """, (order_id,)).first()
    if missing:
        raise HTTPException(409, "Missing recipe or station")

    station_ids = conn.exec_driver_sql("""
        SELECT id FROM kitchen_stations WHERE id IN (
            SELECT station_id FROM order_items JOIN menu_stations USING(menu_id) WHERE order_id=%s
        ) ORDER BY id FOR UPDATE
    """, (order_id,)).scalars().all()
    full = conn.exec_driver_sql(
        LOAD + " HAVING k.id=ANY(%s) AND count(DISTINCT o.id)>=k.capacity", (station_ids,)
    ).first()
    if full:
        raise HTTPException(409, f"Station at capacity: {full.name}")

    needs = conn.exec_driver_sql("""
        SELECT r.ingredient_id, sum(i.quantity*r.quantity) AS required
        FROM order_items i JOIN recipe_quantities r USING(menu_id)
        WHERE i.order_id=%s GROUP BY r.ingredient_id ORDER BY r.ingredient_id
    """, (order_id,))
    for ingredient, required in needs:
        updated = conn.exec_driver_sql("""
            UPDATE inventory SET quantity=quantity-%s WHERE id=%s AND quantity >= %s
            RETURNING id
        """, (required, ingredient, required)).first()
        if not updated:
            raise HTTPException(409, f"Insufficient stock for ingredient {ingredient}")
        conn.exec_driver_sql("INSERT INTO inventory_usage VALUES (%s,%s,%s)",
                             (order_id, ingredient, required))
