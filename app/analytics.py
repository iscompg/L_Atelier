from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.engine import Connection

from app import analytics_service as reports
from app.llm.planning import read_records, replenishments, work_item

router = APIRouter(prefix="/analytics", tags=["Analytics"])


def connection(request: Request):
    return request.state.conn


def date_range(start_date: date | None = None, end_date: date | None = None):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(422, "start_date must be on or before end_date")
    return {"start_date": start_date, "end_date": end_date}


DB = Annotated[Connection, Depends(connection)]
Dates = Annotated[dict, Depends(date_range)]


class Sales(BaseModel):
    transactions: int
    units: int
    revenue_inr: Decimal


class Demand(Sales):
    period_start: date


class Dish(Sales):
    item_name: str
    revenue_percent: Decimal | None


class Category(Sales):
    time_of_sale: str


class Shortage(BaseModel):
    ingredient: str
    unit: str
    quantity: Decimal
    reorder_level: Decimal
    reorder_quantity: Decimal  # only up to the reorder level
    order_quantity: Decimal | None = None  # also covers pending orders; the amount plans and answers use


class Station(BaseModel):
    id: int
    name: str
    capacity: int
    occupied: int
    remaining: int
    utilization_percent: Decimal


class Shift(BaseModel):
    role: str
    starts_at: datetime | None
    ends_at: datetime | None
    staff_count: int
    available_snapshot: int


class Block(BaseModel):
    order_id: int
    reason: Literal["insufficient_stock", "station_full", "missing_recipe_or_station"]
    resource: str


class Orders(BaseModel):
    pending: int = 0
    preparing: int = 0
    completed: int = 0
    cancelled: int = 0


class Operations(BaseModel):
    orders: Orders
    available_staff_snapshot: int
    ingredients_below_threshold: int
    remaining_station_slots: int
    full_stations: int
    blocked_pending_orders: int


class Health(BaseModel):
    historical_balaji: Sales
    synthetic_operations: Operations


@router.get("/historical/sales")
def sales(db: DB, dates: Dates) -> Sales:
    return reports.sales(db, dates)


@router.get("/historical/demand")
def demand(db: DB, dates: Dates, period: Literal["day", "week", "month"] = "day") -> list[Demand]:
    return reports.demand(db, dates, period)


@router.get("/historical/popular-dishes")
def popular(db: DB, dates: Dates) -> list[Dish]:
    return reports.popular(db, dates)


@router.get("/historical/time-of-sale")
def categories(db: DB, dates: Dates) -> list[Category]:
    return reports.time_categories(db, dates)


@router.get("/operations/shortages")
def shortages(db: DB, request: Request) -> list[Shortage]:
    records = read_records(db, request.state.restaurant_id)
    amounts = replenishments(records, [work_item(records, str(o), str(o), lines) for o, lines in records["pending"].items()])
    return [{**r, "order_quantity": amounts.get(r["ingredient"])} for r in reports.shortages(db)]


@router.get("/operations/kitchen")
def kitchen(db: DB) -> list[Station]:
    return reports.kitchen(db)


@router.get("/operations/staff")
def staff(db: DB) -> list[Shift]:
    return reports.staffing(db)


@router.get("/operations/order-status")
def order_status(db: DB) -> Orders:
    return reports.order_status(db)


@router.get("/operations/bottlenecks")
def bottlenecks(db: DB) -> list[Block]:
    return reports.blocked_orders(db)


@router.get("/health")
def health(db: DB, dates: Dates) -> Health:
    stations = reports.kitchen(db)
    blocks = reports.blocked_orders(db)
    return Health(historical_balaji=reports.sales(db, dates), synthetic_operations=Operations(
        orders=reports.order_status(db),
        available_staff_snapshot=db.exec_driver_sql("SELECT count(*) FROM staff WHERE available=1").scalar_one(),
        ingredients_below_threshold=len(reports.shortages(db)),
        remaining_station_slots=sum(s.remaining for s in stations),
        full_stations=sum(s.remaining == 0 for s in stations),
        blocked_pending_orders=len({b.order_id for b in blocks}),
    ))

class SaleRecord(BaseModel):
    order_id: int
    sale_date: date
    item_name: str
    quantity: int
    unit_price_inr: Decimal
    revenue_inr: Decimal
    transaction_type: str | None
    time_of_sale: str


@router.get("/historical/sales/records")
def records(db: DB, dates: Dates, limit: Annotated[int, Query(ge=1, le=500)] = 100,
            offset: Annotated[int, Query(ge=0)] = 0) -> list[SaleRecord]:
    return reports.sale_records(db, dates, limit, offset)
