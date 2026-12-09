from contextlib import asynccontextmanager
from datetime import datetime, timezone
from sqlalchemy import text
from typing import Literal
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from app.llm.api import router as ai_router
from app.db import database_engine
from app.analytics import router as analytics_router
from app.operations import router, start_preparation

class OrderLine(BaseModel):
    menu_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=100)

class OrderCreate(BaseModel):
    items: list[OrderLine] = Field(min_length=1, max_length=50)

class StatusUpdate(BaseModel):
    status: Literal['preparing','completed','cancelled']

TRANSITIONS = {'pending': {'preparing','cancelled'}, 'preparing': {'completed','cancelled'}, 'completed': set(), 'cancelled': set()}

def create_app(engine=None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.db = engine if engine is not None else database_engine()
        try:
            yield
        finally:
            if engine is None:
                app.state.db.dispose()

    app = FastAPI(title="L’Atelier Arora — Phase 2A", version="0.2.0", lifespan=lifespan)

    app.include_router(ai_router)
    app.include_router(router)
    app.include_router(analytics_router)

    def query(sql):
        with app.state.db.connect() as conn:
            return [dict(row) for row in conn.execute(text(sql)).mappings()]

    @app.get('/health')
    def health():
        return {'status':'ok', 'mode':'synthetic_demo'}

    @app.get('/menu')
    def menu():
        return query('SELECT * FROM menu ORDER BY id')

    @app.get('/inventory')
    def inventory():
        return query('SELECT * FROM inventory ORDER BY id')

    @app.get('/inventory/alerts')
    def inventory_alerts():
        return query('SELECT *, reorder_level - quantity AS gap_to_reorder_level FROM inventory WHERE quantity < reorder_level ORDER BY id')

    @app.get('/staff')
    def staff():
        return query('SELECT * FROM staff ORDER BY id')

    @app.get('/orders')
    def orders():
        return query('''SELECT o.id, o.created_at, o.status, SUM(i.quantity*i.unit_price_paise) AS total_paise
                        FROM orders o JOIN order_items i ON o.id=i.order_id GROUP BY o.id, o.created_at, o.status ORDER BY o.id DESC''')

    @app.get('/analytics/summary')
    def summary():
        with app.state.db.connect() as conn:
            counts = dict(conn.exec_driver_sql('SELECT status, COUNT(*) FROM orders GROUP BY status').fetchall())
            revenue = conn.exec_driver_sql("SELECT COALESCE(SUM(i.quantity*i.unit_price_paise),0) FROM orders o JOIN order_items i ON o.id=i.order_id WHERE o.status='completed'").fetchone()[0]
            low_stock = conn.exec_driver_sql('SELECT COUNT(*) FROM inventory WHERE quantity < reorder_level').fetchone()[0]
            available_staff = conn.exec_driver_sql('SELECT COUNT(*) FROM staff WHERE available=1').fetchone()[0]
            return {'scope':'all_demo_orders','currency':'INR','total_orders':sum(counts.values()),'completed_orders':counts.get('completed',0),'pending_orders':counts.get('pending',0),'preparing_orders':counts.get('preparing',0),'cancelled_orders':counts.get('cancelled',0),'completed_order_revenue_paise':revenue,'available_staff':available_staff,'low_stock_items':low_stock}

    @app.post('/orders', status_code=201)
    def create_order(body: OrderCreate):
        quantities = {}
        for line in body.items:
            quantities[line.menu_id] = quantities.get(line.menu_id,0) + line.quantity
        if any(q > 100 for q in quantities.values()):
            raise HTTPException(422,'Maximum 100 units per menu item')
        with app.state.db.begin() as conn:
            priced = []
            for menu_id, qty in quantities.items():
                row = conn.exec_driver_sql('SELECT price_paise FROM menu WHERE id=%s',(menu_id,)).fetchone()
                if row is None:
                    raise HTTPException(404,f'Menu item {menu_id} not found')
                priced.append((menu_id,qty,row[0]))
            order_id = conn.exec_driver_sql('INSERT INTO orders(created_at,status) VALUES (%s,%s) RETURNING id',(datetime.now(timezone.utc).isoformat(),'pending')).scalar_one()
            conn.exec_driver_sql('INSERT INTO order_items VALUES (%s,%s,%s,%s)',[(order_id,*line) for line in priced])
            return {'order_id':order_id,'status':'pending','total_paise':sum(q*p for _,q,p in priced)}

    @app.patch('/orders/{order_id}/status')
    def update_status(order_id: int, body: StatusUpdate):
        with app.state.db.begin() as conn:

            row = conn.exec_driver_sql('SELECT status FROM orders WHERE id=%s FOR UPDATE',(order_id,)).fetchone()
            if row is None:
                raise HTTPException(404,'Order not found')
            if body.status not in TRANSITIONS[row[0]]:
                raise HTTPException(409,f'Cannot transition from {row[0]} to {body.status}')
            if body.status == 'preparing':
                start_preparation(conn, order_id)
            conn.exec_driver_sql('UPDATE orders SET status=%s WHERE id=%s',(body.status,order_id))
            return {'order_id':order_id,'status':body.status}

    return app

app = create_app()
