"""Authenticated restaurant creation and tenant-scoped setup imports."""
import hashlib
import json
import re
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.exc import IntegrityError

from app.auth import session
from app.import_files import FileValidationError, MAX_BYTES, MAX_ROWS, MAX_COLUMNS, parse_upload

creation = APIRouter()
router = APIRouter(prefix="/setup")
Text = Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=200,pattern=r'^[^\x00-\x1f\x7f]+$')]
Dataset = Literal["stations","menu","inventory","recipes","staff","tables"]
# Table, key and validated import columns. Identifiers never come from uploaded headers.
SCHEMAS = {
    "stations": ("kitchen_stations", ("id",), "id name capacity"),
    "menu": ("menu", ("id",), "id name price_paise prep_minutes station_id"),
    "inventory": ("inventory", ("id",), "id ingredient unit quantity reorder_level"),
    "recipes": ("recipe_quantities", ("menu_id","ingredient_id"), "menu_id ingredient_id quantity"),
    "staff": ("staff", ("id",), "id name role available"),
    "tables": ("restaurant_tables", ("id",), "id seats"),
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Profile(Strict):
    name: Text
    location: Text
    cuisine: Text
    operating_hours: Text


@creation.post("/restaurants",status_code=201)
def create_restaurant(body: Profile, request: Request):
    with request.app.state.db.begin() as conn:
        actor = session(conn,request)
        rid = conn.exec_driver_sql("""INSERT INTO restaurants(name,location,cuisine,operating_hours)
            VALUES (%s,%s,%s,%s) RETURNING id""",(body.name,body.location,body.cuisine,body.operating_hours)).scalar_one()
        conn.exec_driver_sql("INSERT INTO restaurant_memberships VALUES (%s,%s,'owner')",(actor.user_id,rid))
        conn.exec_driver_sql("UPDATE auth_sessions SET restaurant_id=%s WHERE token_hash=%s",(rid,actor.token_hash))
        return {"restaurant_id":rid}


@router.get("/configuration")
def configuration(request: Request):
    profile = request.state.conn.exec_driver_sql("SELECT id,name,location,cuisine,operating_hours FROM restaurants WHERE id=%s",
                                                (request.state.restaurant_id,)).mappings().one()
    return {"restaurant":profile,"datasets":{k:s[2].split() for k,s in SCHEMAS.items()}}


class Upload(Strict):
    format: Literal["csv","xlsx"]
    content: str = Field(max_length=4*((MAX_BYTES+2)//3))


@router.post("/file")
def inspect_upload(body: Upload):
    try:
        return parse_upload(body.content,body.format)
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
    rows: list[Annotated[list[Cell],Field(max_length=MAX_COLUMNS)]] = Field(min_length=1,max_length=MAX_ROWS)


def value(field, raw, dataset):
    raw = raw.strip()
    if not raw or any(ord(c)<32 for c in raw) or raw.startswith(("=","+","-","@")):
        raise ValueError(f"{field}: enter a plain value.")
    if field in ("name","ingredient","unit","role"):
        return raw
    if field in ("quantity","reorder_level"):
        if not re.fullmatch(r"[0-9]{1,10}(\.[0-9]{1,6})?",raw):
            raise ValueError(f"{field}: enter a non-negative quantity (up to 6 decimals).")
        number = Decimal(raw)
        if dataset=="recipes" and not number:
            raise ValueError("Recipe quantity must be positive.")
        return number
    if not re.fullmatch(r"[0-9]{1,10}",raw):
        raise ValueError(f"{field}: enter an integer.")
    number = int(raw)
    minimum = 0 if field in ("available","price_paise","prep_minutes") else 1
    if not minimum <= number <= (1 if field=="available" else 2147483647):
        raise ValueError(f"{field}: value outside allowed range.")
    return number


def insert_record(conn, table, keys, fields, record):
    conditions = " AND ".join(f"{k}=%s" for k in keys)
    columns = ",".join(fields)
    values = tuple(record[k] for k in fields)
    existing = conn.exec_driver_sql(f"SELECT {columns} FROM {table} WHERE {conditions} FOR SHARE",
                                   tuple(record[k] for k in keys)).first()
    if existing is not None:
        if tuple(existing)!=values:
            raise ValueError("Key already exists with different values.")
        return
    placeholders = ",".join(["%s"]*len(fields))
    conn.exec_driver_sql(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})",values)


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
    conn = request.state.conn
    conn.exec_driver_sql("SELECT pg_advisory_xact_lock(20506,%s)",(rid,))
    positions = [body.headers.index(body.mapping[k]) for k in fields]
    digest = hashlib.sha256(json.dumps([fields,positions,body.rows],ensure_ascii=True).encode()).hexdigest()
    receipt = conn.exec_driver_sql("""SELECT id FROM import_audit WHERE restaurant_id=%s AND dataset=%s
        AND digest=%s AND status='applied'""",(rid,dataset,digest)).scalar()
    if receipt:
        return {"status":"already_applied","audit_id":receipt,"errors":[],"preview":[]}
    errors, preview = [], []
    transaction = conn.begin_nested()
    for number, row in enumerate(body.rows,2):
        try:
            if len(row)!=len(body.headers):
                raise ValueError("Row width differs from header.")
            record = {k:value(k,row[i],dataset) for k,i in zip(fields,positions)}
            with conn.begin_nested():
                insert_record(conn,table,keys,[k for k in fields if k!="station_id"],record)
                if dataset=="menu":
                    insert_record(conn,"menu_stations",("menu_id",),("menu_id","station_id"),
                                  {"menu_id":record["id"],"station_id":record["station_id"]})
            if len(preview)<20:
                preview.append(record)
        except (ValueError,IntegrityError) as exc:
            errors.append({"row":number,"message":str(exc) if isinstance(exc,ValueError)
                           else "Duplicate name or missing reference in this restaurant."})
    if errors or action=="preview":
        transaction.rollback()
    else:
        transaction.commit()
    status = "rejected" if errors else "applied" if action=="commit" else "ready"
    if action=="commit":
        conn.exec_driver_sql("""INSERT INTO import_audit(restaurant_id,user_id,dataset,digest,row_count,status)
            VALUES (%s,%s,%s,%s,%s,%s)""",(rid,request.state.user_id,dataset,digest,len(body.rows),status))
    return {"status":status,"errors":errors,"preview":preview}


@router.get("/imports")
def history(request: Request):
    return request.state.conn.exec_driver_sql("""SELECT id,user_id,dataset,row_count,status,created_at
        FROM import_audit WHERE restaurant_id=%s ORDER BY id DESC LIMIT 100""",
        (request.state.restaurant_id,)).mappings().all()
