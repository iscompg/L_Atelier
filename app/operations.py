"""Synthetic restaurant operations on the existing demo menu."""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import IntegrityError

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


class Movement(BaseModel):
    """Stock that arrived or was thrown away, as a person saw it."""
    model_config = ConfigDict(extra="forbid")
    ingredient_id: int = Field(gt=0)
    kind: Literal["delivery", "waste"]
    quantity: Decimal = Field(gt=0, le=10 ** 7, decimal_places=6)
    occurred_at: AwareDatetime | None = None  # None: now
    ordered_at: AwareDatetime | None = None  # deliveries only; gives the actual lead time
    supplier_id: int | None = Field(default=None, gt=0)
    cost_paise: int | None = Field(default=None, ge=0, le=10 ** 12)
    reference: Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$")] | None = None  # delivery note; the same one cannot be recorded twice
    reason: Literal["spoiled", "expired", "damaged", "preparation_error", "other"] | None = None

    @model_validator(mode="after")
    def consistent(self):
        if self.kind == "waste" and (self.ordered_at or self.supplier_id or self.cost_paise is not None):
            raise ValueError("Only a delivery has an order time, supplier or cost.")
        if (self.kind == "waste") != (self.reason is not None):
            raise ValueError("Waste needs a reason; a delivery takes none.")
        now = datetime.now(timezone.utc)
        if (self.occurred_at or now) > now or (self.ordered_at and self.ordered_at > (self.occurred_at or now)):
            raise ValueError("Times must be in the past and in order.")
        return self


@router.get("/movements")
def movements(request: Request):
    return read(request, """SELECT m.id,i.ingredient,m.kind,m.quantity,i.unit,m.occurred_at,m.ordered_at,s.name AS supplier,m.cost_paise,m.reference,m.reason
        FROM inventory_movements m JOIN inventory i ON i.id=m.ingredient_id LEFT JOIN suppliers s ON s.id=m.supplier_id ORDER BY m.occurred_at DESC,m.id DESC LIMIT 200""")


@router.post("/movements", status_code=201)
def record_movement(body: Movement, request: Request):
    """Record a delivery or waste and adjust the stock level by the same amount, in one transaction."""
    conn, change = request.state.conn, body.quantity if body.kind == "delivery" else -body.quantity
    stock = conn.exec_driver_sql("SELECT quantity FROM inventory WHERE id=%s FOR UPDATE", (body.ingredient_id,)).scalar()
    if stock is None:
        raise HTTPException(404, "Ingredient not found.")
    if stock + change < 0:
        raise HTTPException(409, "More waste than the recorded stock. Check the stock level first.")
    try:
        with conn.begin_nested():
            number = conn.exec_driver_sql("""INSERT INTO inventory_movements(ingredient_id,kind,quantity,occurred_at,ordered_at,supplier_id,cost_paise,reference,reason,recorded_by)
                VALUES (%s,%s,%s,coalesce(%s,now()),%s,%s,%s,%s,%s,%s) RETURNING id""", (body.ingredient_id, body.kind, body.quantity, body.occurred_at,
                body.ordered_at, body.supplier_id, body.cost_paise, body.reference, body.reason, request.state.user_id)).scalar_one()
    except IntegrityError:
        raise HTTPException(409, "This reference is already recorded for the ingredient, or the supplier is unknown.") from None
    quantity = conn.exec_driver_sql("UPDATE inventory SET quantity=quantity+%s WHERE id=%s RETURNING quantity", (change, body.ingredient_id)).scalar_one()
    return {"id": number, "quantity": quantity}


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
