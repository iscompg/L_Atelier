"""Load and reconcile the two independent source datasets."""
import argparse
import csv
from datetime import datetime
from decimal import Decimal

from app.db import ROOT, database_engine

RAW = ROOT / "data" / "raw"


def records(path, header):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != header.split():
            raise ValueError(f"Unexpected header in {path.name}")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"Malformed record at {path.name}:{reader.line_num}")
            yield [value.strip() for value in row.values()]


def reconcile(conn, table, columns, rows):
    # Identifiers come exclusively from the fixed loader definitions below.
    placeholders = ", ".join(["%s"] * len(columns.split(",")))
    if rows:
        conn.exec_driver_sql(
            f"INSERT INTO {table} ({columns}) VALUES ({placeholders}) ON CONFLICT DO NOTHING",
            sorted(rows, key=lambda row: row[0]),
        )
    stored = set(conn.exec_driver_sql(f"SELECT {columns} FROM {table}"))
    if stored != set(rows):
        raise ValueError(f"Source and stored rows differ in {table}. Import rolled back.")


def load_sales(conn, directory=RAW):
    items, sales = set(), []
    for order, date, item, category, price, qty, amount, payment, receiver, period in records(
        directory / "Balaji Fast Food Sales.txt",
        "order_id date item_name item_type item_price quantity transaction_amount transaction_type received_by time_of_sale",
    ):
        items.add((item, category))
        day = datetime.strptime(date.replace("-", "/"), "%m/%d/%Y").date()
        sales.append((int(order), day, item, Decimal(price), int(qty), Decimal(amount),
                      payment or None, receiver, period))
    if len({row[0] for row in sales}) != len(sales):
        raise ValueError("Duplicate Balaji order ID")
    reconcile(conn, "balaji_items", "name,item_type", items)
    reconcile(conn, "balaji_sales", "order_id,sale_date,item_name,item_price,quantity,transaction_amount,transaction_type,received_by,time_of_sale", sales)
    count, revenue = conn.exec_driver_sql(
        "SELECT count(*), coalesce(sum(transaction_amount),0) FROM balaji_sales"
    ).one()
    if (count, revenue) != (len(sales), sum(row[5] for row in sales)):
        raise ValueError("Balaji revenue reconciliation failed")
    return count, revenue


def load_recipes(conn, directory=RAW):
    dishes, links, ingredients = [], [], set()
    for name, raw, diet, prep, cook, flavor, course, state, region in records(
        directory / "indian_food.csv", "name ingredients diet prep_time cook_time flavor_profile course state region"
    ):
        prep, cook, flavor, state, region = [
            None if value in ("", "-1") else value for value in (prep, cook, flavor, state, region)
        ]
        dishes.append((name, diet, int(prep) if prep else None, int(cook) if cook else None,
                       flavor, course, state, region))
        for position, token in enumerate(raw.split(","), 1):
            ingredient = token.strip()
            if not ingredient:
                raise ValueError(f"Empty ingredient in {name}")
            ingredients.add((ingredient,))
            links.append((name, position, ingredient))
    if len({row[0] for row in dishes}) != len(dishes):
        raise ValueError("Duplicate dish name")
    reconcile(conn, "indian_dishes", "name,diet,prep_time,cook_time,flavor_profile,course,state,region", dishes)
    reconcile(conn, "indian_ingredients", "name", ingredients)
    reconcile(conn, "indian_dish_ingredients", "dish,position,ingredient", links)
    return len(dishes), len(ingredients), len(links)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=["sales", "recipes", "both"], default="both", nargs="?")
    dataset = parser.parse_args().dataset
    engine = database_engine()
    for label, loader in [("sales", load_sales), ("recipes", load_recipes)]:
        if dataset in (label, "both"):
            with engine.begin() as connection:
                connection.exec_driver_sql("SET LOCAL arora.restaurant_id = '1'")
                result = loader(connection)
            print(label, *result)
