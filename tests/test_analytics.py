from fastapi.testclient import TestClient
from app.main import create_app


def test_historical_reports(db_engine):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO balaji_items VALUES ('A','Snack'),('B','Snack')")
        conn.exec_driver_sql("""INSERT INTO balaji_sales VALUES
            (1,'2023-12-31','A',10,2,20,NULL,'Mr.','Night'),
            (2,'2024-01-01','B',30,1,30,'Cash','Mr.','Morning'),
            (3,'2024-01-02','A',10,1,10,'Cash','Mr.','Night')""")
    with TestClient(create_app(db_engine)) as client:
        base = "/analytics/historical/"
        dates = {"start_date": "2024-01-01", "end_date": "2024-01-02"}
        assert client.get(base+"sales", params=dates).json() == {"transactions":2,"units":2,"revenue_inr":"40"}
        records = client.get(base+"sales/records", params={**dates, "offset":1, "limit":1}).json()
        assert [r["order_id"] for r in records] == [3]
        assert client.get(base+"sales?end_date=2020-01-01").json()["transactions"] == 0
        assert client.get(base+"sales?start_date=2025-01-01&end_date=2024-01-01").status_code == 422
        for period, starts in {"day":["2023-12-31","2024-01-01","2024-01-02"],
                               "week":["2023-12-25","2024-01-01"],
                               "month":["2023-12-01","2024-01-01"]}.items():
            data = client.get(base+"demand", params={"period":period}).json()
            assert [r["period_start"] for r in data] == starts
            assert sum(r["units"] for r in data) == 4
        assert client.get(base+"demand?period=year").status_code == 422
        dishes = client.get(base+"popular-dishes").json()
        assert [(r["item_name"],r["units"],r["revenue_percent"]) for r in dishes] == [
            ("A",3,"50.00"),("B",1,"50.00")]
        times = client.get(base+"time-of-sale", params=dates).json()
        assert [(r["time_of_sale"],r["revenue_inr"]) for r in times] == [("Morning","30"),("Night","10")]


def test_operational_reports(db_engine):
    with TestClient(create_app(db_engine)) as client:
        base = "/analytics/operations/"
        order = client.post("/orders",json={"items":[{"menu_id":4,"quantity":100}]}).json()["order_id"]
        assert client.get(base+"bottlenecks").json() == [
            {"order_id":order,"reason":"insufficient_stock","resource":"Lentils"},
            {"order_id":order,"reason":"station_full","resource":"Dal range"}]
        alerts = client.get(base+"shortages").json()
        assert [(r["ingredient"],r["reorder_quantity"]) for r in alerts] == [("Paneer","2"),("Chicken","2")]
        stations = client.get(base+"kitchen").json()
        assert stations[-1]["remaining"] == 0 and stations[-1]["utilization_percent"] == "100.00"
        shifts = client.get(base+"staff").json()
        assert sum(r["staff_count"] for r in shifts) == 10
        assert sum(r["available_snapshot"] for r in shifts if r["role"]=="chef") == 2
        orders = client.get(base+"order-status").json()
        assert orders == {"pending":2,"preparing":1,"completed":2,"cancelled":0}
        health = client.get("/analytics/health?end_date=2000-01-01").json()
        assert health["historical_balaji"]["transactions"] == 0
        assert health["synthetic_operations"] == dict(orders=orders,available_staff_snapshot=4,
            ingredients_below_threshold=2,remaining_station_slots=5,full_stations=1,blocked_pending_orders=1)
