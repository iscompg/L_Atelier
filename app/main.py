import logging
from contextlib import asynccontextmanager
from time import perf_counter
from datetime import datetime, timezone
from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError as PoolTimeout
from typing import Literal
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from app import data_quality, diagnostics, limits, settings, forecasting, onboarding, knowledge, memory, memory_sessions, monitor, platform, simulation_api, what_if
from app.auth import authorize, router as auth_router
from pydantic import BaseModel, Field
from app.llm.api import router as ai_router
from app.llm.assistant import router as assistant_router
from app.llm.collaboration import router as collaboration_router
from app.llm.goals import router as goals_router
from app.llm.manager import router as manager_router
from app.llm.specialists import router as agents_router
from app.llm import advice
from app.db import database_engine
from app.analytics import router as analytics_router
from app.operations import router, start_preparation

LOG = logging.getLogger("uvicorn.error")  # the server's own log, so nothing extra has to be set up
MAX_BODY = 4_000_000  # bytes; the largest allowed upload is 1 MiB, sent as base64

class OrderLine(BaseModel):
    menu_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=100)

class OrderCreate(BaseModel):
    items: list[OrderLine] = Field(min_length=1, max_length=50)

class Availability(BaseModel):
    available: bool

class StatusUpdate(BaseModel):
    status: Literal['preparing','completed','cancelled']
    reason: Literal['customer_request','out_of_stock','kitchen_delay','entry_mistake','other'] | None = None  # cancellations only

TRANSITIONS = {'pending': {'preparing','cancelled'}, 'preparing': {'completed','cancelled'}, 'completed': set(), 'cancelled': set()}

def create_app(engine=None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.db = engine if engine is not None else database_engine()
        settings.check_start(app.state.db)
        try:
            yield
        finally:
            if engine is None:
                app.state.db.dispose()

    # In production the interactive documentation and the schema are not published: they map every route for a visitor.
    hidden = {"docs_url": None, "redoc_url": None, "openapi_url": None} if settings.environment() == "production" else {}
    app = FastAPI(title="L'Atelier", version="0.13.0", lifespan=lifespan, **hidden,
                  description="Restaurant operations API with read-only AI agents and human-approved planning.")

    limits.middleware(app)
    if settings.allowed_hosts():  # added last, so it runs first: a request for another host is refused before anything else
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts())
    app.include_router(auth_router)
    app.include_router(diagnostics.public)
    app.include_router(platform.platform)
    app.include_router(platform.invites)
    app.include_router(platform.requests_router)
    app.include_router(advice.router)  # checks the session itself, so no database connection is held while the model works
    protected = APIRouter(dependencies=[Depends(authorize, scope="function")])
    protected.include_router(onboarding.router)
    protected.include_router(memory_sessions.router)
    protected.include_router(monitor.router)
    protected.include_router(memory.router)
    protected.include_router(knowledge.router)
    protected.include_router(ai_router)
    protected.include_router(assistant_router)
    protected.include_router(goals_router)
    protected.include_router(collaboration_router)
    protected.include_router(manager_router)
    protected.include_router(agents_router)
    protected.include_router(forecasting.router)
    protected.include_router(simulation_api.router)
    protected.include_router(data_quality.router)
    protected.include_router(diagnostics.router)
    protected.include_router(what_if.router)
    protected.include_router(router)
    protected.include_router(analytics_router)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        # Validation errors can contain submitted credentials.
        return JSONResponse({"detail":"Invalid request."}, status_code=422)

    async def database_unavailable(request, exc):
        logging.error("Database unavailable: %s", type(exc).__name__)  # never the message: it can name hosts and users
        return JSONResponse({"detail":"The database is temporarily unavailable. Try again shortly."}, status_code=503, headers={"Retry-After":"5"})
    for kind in (OperationalError, InterfaceError, PoolTimeout):
        app.add_exception_handler(kind, database_unavailable)

    @app.middleware("http")
    async def private_response(request, call_next):
        length = request.headers.get("content-length", "0")
        if not length.isdigit() or int(length) > MAX_BODY or "chunked" in request.headers.get("transfer-encoding", "").lower():
            return JSONResponse({"detail":"Request too large or without a length."}, status_code=413)
        began, status = perf_counter(), 500
        try:
            response = await call_next(request)
            status = response.status_code
        finally:  # the route's pattern, never the path, query or body, which can hold names and questions
            route = getattr(request.scope.get("route"), "path", "unknown")
            LOG.info("request %s %s %s %.0f ms", request.method, route, status, 1000 * (perf_counter() - began))
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def query(request, sql):
        return [dict(row) for row in request.state.conn.execute(text(sql)).mappings()]

    @app.get('/health')
    def health():  # liveness: the process answers. Readiness is /health/ready.
        # Which deployment answers, from LATELIER_INSTANCE; never the database name, host or version.
        return {'status':'ok', 'mode':settings.instance(), 'environment':settings.environment()}

    @protected.get('/menu')
    def menu(request: Request):
        return query(request, 'SELECT * FROM menu ORDER BY id')

    @protected.get('/inventory')
    def inventory(request: Request):
        return query(request, 'SELECT * FROM inventory ORDER BY id')

    @protected.get('/inventory/alerts')
    def inventory_alerts(request: Request):
        return query(request, 'SELECT *, reorder_level - quantity AS gap_to_reorder_level FROM inventory WHERE quantity < reorder_level ORDER BY id')

    @protected.get('/staff')
    def staff(request: Request):
        return query(request, 'SELECT * FROM staff ORDER BY id')

    @protected.patch('/staff/{staff_id}')
    def set_availability(staff_id: int, body: Availability, request: Request):
        """Who can work now. Owners and managers only, by the path rules in app/auth.py. Shifts and roles are not changed here."""
        row = request.state.conn.exec_driver_sql('UPDATE staff SET available=%s WHERE id=%s RETURNING id,name,role,available',
                                                 (int(body.available),staff_id)).mappings().first()
        if row is None:
            raise HTTPException(404,'Team member not found')
        return dict(row)

    @protected.get('/orders')
    def orders(request: Request):
        # Dishes come from the restaurant's own menu view, so a line never names another restaurant's dish.
        # changed_at is when the last status change was saved. It is empty for orders from before such times were recorded.
        return query(request, '''SELECT o.id, o.created_at, o.status,
                        (SELECT max(e.occurred_at) FROM order_events e WHERE e.order_id=o.id) AS changed_at, SUM(i.quantity*i.unit_price_paise) AS total_paise,
                        json_agg(json_build_object('menu_id',i.menu_id,'name',m.name,'quantity',i.quantity) ORDER BY i.menu_id) AS items
                        FROM orders o JOIN order_items i ON o.id=i.order_id LEFT JOIN menu m ON m.id=i.menu_id
                        GROUP BY o.id, o.created_at, o.status ORDER BY o.id DESC''')

    @protected.get('/analytics/summary')
    def summary(request: Request):
        conn = request.state.conn
        counts = dict(conn.exec_driver_sql('SELECT status, COUNT(*) FROM orders GROUP BY status').fetchall())
        revenue = conn.exec_driver_sql("SELECT COALESCE(SUM(i.quantity*i.unit_price_paise),0) FROM orders o JOIN order_items i ON o.id=i.order_id WHERE o.status='completed'").fetchone()[0]
        low_stock = conn.exec_driver_sql('SELECT COUNT(*) FROM inventory WHERE quantity < reorder_level').fetchone()[0]
        available_staff = conn.exec_driver_sql('SELECT COUNT(*) FROM staff WHERE available=1').fetchone()[0]
        return {'scope':'all_demo_orders' if request.state.restaurant_id==1 else 'restaurant_orders','currency':'INR','total_orders':sum(counts.values()),'completed_orders':counts.get('completed',0),'pending_orders':counts.get('pending',0),'preparing_orders':counts.get('preparing',0),'cancelled_orders':counts.get('cancelled',0),'completed_order_revenue_paise':revenue,'available_staff':available_staff,'low_stock_items':low_stock}

    @protected.post('/orders', status_code=201)
    def create_order(body: OrderCreate, request: Request):
        quantities = {}
        for line in body.items:
            quantities[line.menu_id] = quantities.get(line.menu_id,0) + line.quantity
        if any(q > 100 for q in quantities.values()):
            raise HTTPException(422,'Maximum 100 units per menu item')
        conn = request.state.conn
        priced = []
        for menu_id, qty in quantities.items():
            row = conn.exec_driver_sql('SELECT price_paise FROM menu WHERE id=%s',(menu_id,)).fetchone()
            if row is None:
                raise HTTPException(404,f'Menu item {menu_id} not found')
            priced.append((menu_id,qty,row[0]))
        order_id = conn.exec_driver_sql('INSERT INTO orders(created_at,status) VALUES (%s,%s) RETURNING id',(datetime.now(timezone.utc).isoformat(),'pending')).scalar_one()
        conn.exec_driver_sql('INSERT INTO order_items VALUES (%s,%s,%s,%s)',[(order_id,*line) for line in priced])
        return {'order_id':order_id,'status':'pending','total_paise':sum(q*p for _,q,p in priced)}

    @protected.patch('/orders/{order_id}/status')
    def update_status(order_id: int, body: StatusUpdate, request: Request):
        conn = request.state.conn
        if body.reason and body.status != 'cancelled':
            raise HTTPException(422, 'Only a cancellation takes a reason.')
        if ((request.state.role == "kitchen_staff" and body.status == "cancelled")
                or (request.state.role == "service_staff" and body.status != "cancelled")):
            raise HTTPException(403, "Insufficient restaurant permissions.")
        row = conn.exec_driver_sql('SELECT status FROM orders WHERE id=%s FOR UPDATE',(order_id,)).fetchone()
        if row is None:
            raise HTTPException(404,'Order not found')
        if body.status not in TRANSITIONS[row[0]]:
            raise HTTPException(409,f'Cannot transition from {row[0]} to {body.status}')
        if body.status == 'preparing':
            start_preparation(conn, order_id)
        conn.exec_driver_sql('UPDATE orders SET status=%s WHERE id=%s',(body.status,order_id))
        # The time this change was saved, for later calibration. It is an observation, never an estimate.
        conn.exec_driver_sql('INSERT INTO order_events(order_id,status,recorded_by,reason) VALUES (%s,%s,%s,%s)',
                             (order_id,body.status,request.state.user_id,body.reason))
        return {'order_id':order_id,'status':body.status}

    app.include_router(protected)
    return app

app = create_app()
