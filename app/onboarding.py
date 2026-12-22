"""Tenant-scoped restaurant setup: profile, imports and readiness. Restaurants are created by platform administrators (app/platform.py)."""
import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.exc import IntegrityError

from app.forecasting import local_today
from app.import_files import FileValidationError, MAX_BYTES, MAX_HISTORY_ROWS, MAX_ROWS, MAX_COLUMNS, parse_upload

router = APIRouter(prefix="/setup")
Text = Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=200,pattern=r'^[^\x00-\x1f\x7f]+$')]
Dataset = Literal["stations","menu","inventory","recipes","staff","tables","suppliers","supplier_items","sales_history","order_log"]
# Table, key and validated import columns. Identifiers never come from uploaded headers.
SCHEMAS = {
    "stations": ("kitchen_stations", ("id",), "id name capacity"),
    "menu": ("menu", ("id",), "id name price_paise prep_minutes station_id"),
    "inventory": ("inventory", ("id",), "id ingredient unit quantity reorder_level"),
    "recipes": ("recipe_quantities", ("menu_id","ingredient_id"), "menu_id ingredient_id quantity"),
    "staff": ("staff", ("id",), "id name role available"),
    "tables": ("restaurant_tables", ("id",), "id seats"),
    "suppliers": ("suppliers", ("id",), "id name"),
    "supplier_items": ("inventory_suppliers", ("ingredient_id","supplier_id"), "ingredient_id supplier_id lead_days"),
    "sales_history": ("balaji_sales", ("order_id",), "order_id sale_date item_name item_price quantity transaction_amount"),
    "order_log": ("order_log", ("order_ref","menu_id"), "order_ref menu_id quantity received_at started_at completed_at cancelled_at"),
}
HISTORY = ("sales_history","order_log")
OPTIONAL = ("started_at","completed_at","cancelled_at")
MAX_ERRORS = 100
LONGEST = timedelta(hours=24)  # an order open longer than this is taken as a mistake in the file


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Profile(Strict):
    name: Text
    location: Text
    cuisine: Text
    operating_hours: Text


@router.put("/profile")
def update_profile(body: Profile, request: Request):
    """The owner completes or corrects the restaurant's details."""
    if request.state.role != "owner":
        raise HTTPException(403, "Owner permission required.")
    request.state.conn.exec_driver_sql("UPDATE restaurants SET name=%s,location=%s,cuisine=%s,operating_hours=%s WHERE id=%s",
                                      (body.name, body.location, body.cuisine, body.operating_hours, request.state.restaurant_id))
    return {"ok": True}


# What a restaurant needs before the daily pages are useful, in the order an owner would add it. Counts only; nothing is filled in.
READINESS = [
    ("profile", "Restaurant details", True, "Add the name, location, cuisine and opening hours."),
    ("stations", "Kitchen stations", True, "Add the kitchen stations and how many dishes each can prepare at once."),
    ("menu", "Menu", True, "Add the dishes, their prices and preparation times."),
    ("inventory", "Ingredients and stock", True, "Add the ingredients you keep, with current stock and reorder levels."),
    ("recipes", "Recipes", True, "Say how much of each ingredient a dish uses, so stock and kitchen checks work."),
    ("staff", "Team", True, "Add the people who work in the restaurant and their roles."),
    ("tables", "Tables", False, "Optional: add tables and seats."),
    ("suppliers", "Suppliers", False, "Optional: add suppliers and delivery times, for reorder advice."),
    ("sales_history", "Past sales", False, "Optional: upload past sales. Expected Sales needs about 200 days of history."),
]
COUNTS = {"stations": "kitchen_stations", "menu": "menu", "inventory": "inventory", "recipes": "recipe_quantities", "staff": "staff",
          "tables": "restaurant_tables", "suppliers": "suppliers", "sales_history": "balaji_sales"}


@router.get("/readiness")
def readiness(request: Request):
    conn = request.state.conn
    profile = conn.exec_driver_sql("SELECT name,location,cuisine,operating_hours FROM restaurants WHERE id=%s", (request.state.restaurant_id,)).one()
    items = []
    for key, label, required, hint in READINESS:
        count = sum(1 for v in profile if v and str(v).strip()) if key == "profile" else conn.exec_driver_sql(f"SELECT count(*) FROM {COUNTS[key]}").scalar_one()
        ready = count == 4 if key == "profile" else count > 0
        items.append({"key": key, "label": label, "required": required, "count": count, "ready": ready, "hint": None if ready else hint})
    missing = [i["label"] for i in items if i["required"] and not i["ready"]]
    return {"ready": not missing, "missing": missing, "items": items}


@router.get("/configuration")
def configuration(request: Request):
    profile = request.state.conn.exec_driver_sql("SELECT id,name,location,cuisine,operating_hours FROM restaurants WHERE id=%s",
                                                (request.state.restaurant_id,)).mappings().one()
    return {"restaurant":profile,"datasets":{k:s[2].split() for k,s in SCHEMAS.items()}}


class Upload(Strict):
    format: Literal["csv","xlsx"]
    content: str = Field(max_length=4*((MAX_BYTES+2)//3))
    dataset: Dataset | None = None


@router.post("/file")
def inspect_upload(body: Upload):
    try:
        return parse_upload(body.content,body.format,MAX_HISTORY_ROWS if body.dataset in HISTORY else MAX_ROWS)
    except FileValidationError as exc:
        raise HTTPException(422,str(exc)) from None
    except Exception:
        # Workbook parser errors may contain arbitrary file contents.
        raise HTTPException(422,"Invalid file. Use one plain-value worksheet or UTF-8 CSV within the template limits.") from None


Cell = Annotated[str,Field(max_length=200)]
class Batch(Strict):
    restaurant_id: int = Field(gt=0)  # stale-preview guard; authorization comes from the session
    headers: list[Text] = Field(min_length=1,max_length=MAX_COLUMNS)
    mapping: dict[Text,Text] = Field(max_length=MAX_COLUMNS)
    rows: list[Annotated[list[Cell],Field(max_length=MAX_COLUMNS)]] = Field(min_length=1,max_length=MAX_HISTORY_ROWS)


def value(field, raw, dataset):
    raw = raw.strip()
    if not raw and field in OPTIONAL:
        return None
    if not raw or any(ord(c)<32 for c in raw) or raw.startswith(("=","+","-","@")):
        raise ValueError(f"{field}: enter a plain value.")
    if field in ("name","ingredient","unit","role","item_name","order_ref"):
        return raw
    if field=="sale_date":
        try:
            day = date.fromisoformat(raw.removesuffix(" 00:00:00"))  # how Excel date cells arrive
        except ValueError:
            raise ValueError("sale_date: use YYYY-MM-DD.") from None
        if not date(2000,1,1)<=day<local_today():
            raise ValueError("sale_date: enter a finished day since 2000. Today's sales are not complete.")
        return day
    if field.endswith("_at"):
        try:
            moment = datetime.fromisoformat(raw)
        except ValueError:
            moment = None
        if moment is None or moment.tzinfo is None:
            raise ValueError(f"{field}: use a date and time with its UTC offset, such as 2026-12-05T18:00:00+05:30.")
        if not datetime(2000,1,1,tzinfo=timezone.utc)<=moment<=datetime.now(timezone.utc):
            raise ValueError(f"{field}: time is in the future or before 2000.")
        return moment
    if field in ("item_price","transaction_amount"):
        if not re.fullmatch(r"[0-9]{1,10}(\.[0-9]{1,2})?",raw):
            raise ValueError(f"{field}: enter a non-negative amount with up to 2 decimals.")
        return Decimal(raw)
    if field in ("quantity","reorder_level") and dataset not in HISTORY:
        if not re.fullmatch(r"[0-9]{1,10}(\.[0-9]{1,6})?",raw):
            raise ValueError(f"{field}: enter a non-negative quantity (up to 6 decimals).")
        number = Decimal(raw)
        if dataset=="recipes" and not number:
            raise ValueError("Recipe quantity must be positive.")
        return number
    if not re.fullmatch(r"[0-9]{1,10}",raw):
        raise ValueError(f"{field}: enter an integer.")
    number = int(raw)
    minimum = 0 if field in ("available","price_paise","prep_minutes","lead_days") else 1
    if not minimum <= number <= (1 if field=="available" else 2147483647):
        raise ValueError(f"{field}: value outside allowed range.")
    return number


def check_record(conn, dataset, record):
    """Rules that involve several columns or earlier rows."""
    if dataset=="sales_history":
        if record["transaction_amount"]!=record["item_price"]*record["quantity"]:
            raise ValueError(f"transaction_amount: {record['transaction_amount']} is not item_price x quantity ({record['item_price']*record['quantity']}).")
        # Category, receiver and time of day are not asked for, so they are stored as not recorded.
        conn.exec_driver_sql("INSERT INTO balaji_items(name,item_type) VALUES (%s,'Not recorded') ON CONFLICT DO NOTHING",(record["item_name"],))
        record.update(received_by="Not recorded",time_of_sale="Not recorded")
    if dataset=="order_log":
        times = {k:record[k] for k in ("received_at","started_at","completed_at","cancelled_at")}
        if record["completed_at"] and record["cancelled_at"]:
            raise ValueError("An order cannot be both completed and cancelled.")
        known = [(k,t) for k,t in times.items() if t]
        for (a,early),(b,late) in zip(known,known[1:]):
            if late<early:
                raise ValueError(f"{b} is before {a}.")
        if known[-1][1]-known[0][1]>LONGEST:
            raise ValueError("The order stays open for more than 24 hours. Check the dates.")
        other = conn.exec_driver_sql("SELECT received_at,started_at,completed_at,cancelled_at FROM order_log WHERE order_ref=%s LIMIT 1",(record["order_ref"],)).first()
        if other is not None and tuple(other)!=tuple(times.values()):
            raise ValueError("Another row of this order has different times.")


def insert_record(conn, table, keys, fields, record):
    """True when a row was added, False when the same row is already stored. Stored rows are never changed."""
    conditions = " AND ".join(f"{k}=%s" for k in keys)
    columns = ",".join(fields)
    values = tuple(record[k] for k in fields)
    existing = conn.exec_driver_sql(f"SELECT {columns} FROM {table} WHERE {conditions} FOR SHARE",
                                   tuple(record[k] for k in keys)).first()
    if existing is not None:
        if tuple(existing)!=values:
            raise ValueError("Key already exists with different values.")
        return False
    placeholders = ",".join(["%s"]*len(fields))
    conn.exec_driver_sql(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})",values)
    return True


@router.post("/imports/{dataset}/{action}")
def import_rows(dataset: Dataset, action: Literal["preview","commit"], body: Batch, request: Request):
    rid = request.state.restaurant_id
    if body.restaurant_id != rid:
        raise HTTPException(409,"Restaurant changed. Preview again.")
    table, keys, names = SCHEMAS[dataset]
    fields = names.split()
    if (len(set(body.headers))!=len(body.headers) or set(body.mapping)!=set(fields)
            or len(set(body.mapping.values()))!=len(fields) or not set(body.mapping.values())<=set(body.headers)):
        raise HTTPException(422,"Map each required field to a distinct source column.")
    if dataset not in HISTORY and len(body.rows)>MAX_ROWS:
        raise HTTPException(422,f"Limit this dataset to {MAX_ROWS} rows at a time.")
    if dataset=="sales_history" and rid==1:
        raise HTTPException(409,"The demo restaurant keeps its reference sales dataset. Import sales into your own restaurant.")
    conn = request.state.conn
    conn.exec_driver_sql("SELECT pg_advisory_xact_lock(20506,%s)",(rid,))
    positions = [body.headers.index(body.mapping[k]) for k in fields]
    digest = hashlib.sha256(json.dumps([fields,positions,body.rows],ensure_ascii=True).encode()).hexdigest()
    receipt = conn.exec_driver_sql("""SELECT id FROM import_audit WHERE restaurant_id=%s AND dataset=%s
        AND digest=%s AND status='applied'""",(rid,dataset,digest)).scalar()
    if receipt:
        return {"status":"already_applied","audit_id":receipt,"errors":[],"error_count":0,"preview":[],"added":0,"unchanged":len(body.rows),"warnings":[]}
    errors, preview, warnings, added = [], [], [], 0
    transaction = conn.begin_nested()
    for number, row in enumerate(body.rows,2):
        try:
            if len(row)!=len(body.headers):
                raise ValueError("Row width differs from header.")
            record = {k:value(k,row[i],dataset) for k,i in zip(fields,positions)}
            with conn.begin_nested():
                check_record(conn,dataset,record)
                added += insert_record(conn,table,keys,[k for k in record if k!="station_id"],record)
                if dataset=="menu":
                    insert_record(conn,"menu_stations",("menu_id",),("menu_id","station_id"),
                                  {"menu_id":record["id"],"station_id":record["station_id"]})
            if len(preview)<20:
                preview.append({k:record[k] for k in fields})
        except (ValueError,IntegrityError) as exc:
            errors.append({"row":number,"message":str(exc) if isinstance(exc,ValueError)
                           else "Duplicate name or missing reference in this restaurant."})
    if dataset=="sales_history":
        repeats = conn.exec_driver_sql("""SELECT coalesce(sum(n-1),0)::int FROM (SELECT count(*) n FROM balaji_sales
            GROUP BY sale_date,item_name,item_price,quantity) d""").scalar_one()
        if repeats:
            warnings.append(f"{repeats} sales match another one in everything but order_id. They may be real repeat sales or a file exported twice.")
    if errors or action=="preview":
        transaction.rollback()
    else:
        transaction.commit()
    status = "rejected" if errors else "applied" if action=="commit" else "ready"
    if action=="commit":
        conn.exec_driver_sql("""INSERT INTO import_audit(restaurant_id,user_id,dataset,digest,row_count,status)
            VALUES (%s,%s,%s,%s,%s,%s)""",(rid,request.state.user_id,dataset,digest,len(body.rows),status))
    return {"status":status,"errors":errors[:MAX_ERRORS],"error_count":len(errors),"preview":preview,
            "added":0 if errors else added,"unchanged":0 if errors else len(body.rows)-added,"warnings":warnings}


@router.get("/imports")
def history(request: Request):
    return request.state.conn.exec_driver_sql("""SELECT id,user_id,dataset,row_count,status,created_at
        FROM import_audit WHERE restaurant_id=%s ORDER BY id DESC LIMIT 100""",
        (request.state.restaurant_id,)).mappings().all()
