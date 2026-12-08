"""Read-only SQL reports. Callers can share one transaction across reports."""
from sqlalchemy import text

from app.operations import LOAD


def rows(conn, sql, **params):
    return conn.execute(text(sql), params).mappings().all()


SALES = """
FROM balaji_sales
WHERE (CAST(:start_date AS date) IS NULL OR sale_date >= :start_date)
  AND (CAST(:end_date AS date) IS NULL OR sale_date <= :end_date)
"""
TOTALS = """count(*) AS transactions, coalesce(sum(quantity),0) AS units,
            coalesce(sum(transaction_amount),0) AS revenue_inr"""


def sales(conn, dates):
    return rows(conn, "SELECT " + TOTALS + SALES, **dates)[0]


def demand(conn, dates, period):
    return rows(conn, "SELECT CAST(date_trunc(:period, CAST(sale_date AS timestamp)) AS date) AS period_start, "
                + TOTALS + SALES + " GROUP BY 1 ORDER BY 1", period=period, **dates)


def popular(conn, dates):
    return rows(conn, "SELECT item_name, " + TOTALS + """,
        round(100 * sum(transaction_amount) / nullif(sum(sum(transaction_amount)) OVER (),0), 2)
        AS revenue_percent """ + SALES + " GROUP BY item_name ORDER BY units DESC, item_name", **dates)


def time_categories(conn, dates):
    return rows(conn, "SELECT time_of_sale, " + TOTALS + SALES
                + " GROUP BY time_of_sale ORDER BY time_of_sale", **dates)


def shortages(conn):
    return rows(conn, """SELECT ingredient, unit, quantity, reorder_level,
        reorder_level-quantity AS reorder_quantity FROM inventory
        WHERE quantity < reorder_level ORDER BY id""")


def kitchen(conn):
    return rows(conn, "SELECT s.*, greatest(capacity-occupied,0) AS remaining, "
                "round(100.0*occupied/capacity,2) AS utilization_percent FROM (" + LOAD + ") s ORDER BY id")


def staffing(conn):
    return rows(conn, """SELECT s.role, h.starts_at, h.ends_at, count(*) AS staff_count,
        sum(s.available) AS available_snapshot FROM staff s LEFT JOIN staff_shifts h ON h.staff_id=s.id
        GROUP BY s.role,h.starts_at,h.ends_at ORDER BY h.starts_at,s.role""")


def order_status(conn):
    return dict(conn.execute(text("SELECT status,count(*) FROM orders GROUP BY status")).all())


def blocked_orders(conn):
    return rows(conn, """
        WITH pending AS (
            SELECT i.* FROM order_items i JOIN orders o ON o.id=i.order_id WHERE o.status='pending'
        ), needed AS (
            SELECT p.order_id, r.ingredient_id, sum(p.quantity*r.quantity) AS required
            FROM pending p JOIN recipe_quantities r USING(menu_id) GROUP BY p.order_id,r.ingredient_id
        ), stations AS (""" + LOAD + """)
        SELECT n.order_id, 'insufficient_stock' AS reason, i.ingredient AS resource
        FROM needed n JOIN inventory i ON i.id=n.ingredient_id WHERE i.quantity<n.required
        UNION
        SELECT p.order_id,'station_full',s.name FROM pending p JOIN menu_stations m USING(menu_id)
        JOIN stations s ON s.id=m.station_id WHERE s.occupied>=s.capacity
        UNION
        SELECT p.order_id,'missing_recipe_or_station',m.name FROM pending p JOIN menu m ON m.id=p.menu_id
        WHERE NOT EXISTS (SELECT FROM recipe_quantities r WHERE r.menu_id=p.menu_id)
           OR NOT EXISTS (SELECT FROM menu_stations s WHERE s.menu_id=p.menu_id)
        ORDER BY 1,2,3""")

def sale_records(conn, dates, limit, offset):
    return rows(conn, """SELECT order_id,sale_date,item_name,quantity,item_price AS unit_price_inr,
        transaction_amount AS revenue_inr,transaction_type,time_of_sale """ + SALES +
        " ORDER BY sale_date,order_id LIMIT :limit OFFSET :offset", **dates, limit=limit, offset=offset)
