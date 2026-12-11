import pytest
from sqlalchemy.exc import IntegrityError

from app.ingest import load_sales
from app.llm.ollama import Ollama


def test_two_restaurants(db_engine, monkeypatch, owner_client):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO restaurants(name) VALUES ('Isolation test')")
        # Both business keys and restaurant-local identifiers intentionally collide.
        conn.exec_driver_sql("""INSERT INTO tenant_inventory(id,ingredient,unit,quantity,reorder_level,restaurant_id)
            VALUES (1,'Paneer','kg',0,999,2),(99,'Private ingredient','kg',0,9,2)""")
        conn.exec_driver_sql("INSERT INTO tenant_menu VALUES (1,'Paneer Tikka',1,1,2),(99,'Private dish',1,1,2)")
        conn.exec_driver_sql("INSERT INTO tenant_orders VALUES (3,'private','pending',2),(99,'private','pending',2)")
        conn.exec_driver_sql("INSERT INTO tenant_order_items VALUES (3,1,1,1,2)")
        conn.exec_driver_sql("INSERT INTO tenant_balaji_items VALUES ('Frankie','Private category',2)")
        conn.exec_driver_sql("INSERT INTO tenant_balaji_sales VALUES (1,'2000-01-01','Frankie',999,1,999,NULL,'X','Morning',2)")
        assert load_sales(conn) == (1000, 275230)
    monkeypatch.setattr(Ollama, "native", lambda *args: [{"name": "inventory", "arguments": {}},
        {"name": "sales", "arguments": {"metrics": ["revenue_inr"]}}, {"name": "orders", "arguments": {}}])
    with owner_client(headers={"X-Restaurant-ID": "2"}) as client:
        for path in ("/menu", "/orders", "/inventory", "/analytics/operations/shortages"):
            result = client.get(path, params={"restaurant_id": 2})
            assert result.is_success and "private" not in result.text.lower()
        result = client.post("/ai/chat?restaurant_id=2", json={"message": "Summarize."}).json()
        assert "275230" in result["reply"] and "999" not in result["reply"] and "Private" not in result["reply"]
        assert client.get("/analytics/summary").json()["total_orders"] == 4
        assert client.patch("/orders/99/status", json={"status": "preparing"}).status_code == 404
        assert client.post("/orders", json={"restaurant_id": 2, "items": [{"menu_id": 99, "quantity": 1}]}).status_code == 404
        assert client.patch("/orders/3/status", json={"status": "preparing", "restaurant_id": 2}).is_success
    with db_engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT status FROM tenant_orders WHERE restaurant_id=2 AND id=3").scalar_one() == "pending"
        assert conn.exec_driver_sql("SELECT count(*) FROM tenant_inventory_usage WHERE restaurant_id=2").scalar_one() == 0
        assert conn.exec_driver_sql("SELECT quantity FROM tenant_inventory WHERE restaurant_id=2 AND id=1").scalar_one() == 0


@pytest.mark.parametrize("statement", [
    "INSERT INTO tenant_order_items VALUES (3,1,1,50,2)",
    "INSERT INTO tenant_recipe_quantities VALUES (1,1,1,2)",
    "INSERT INTO tenant_staff_skills VALUES (1,'grilling',2)",
    "INSERT INTO tenant_balaji_sales VALUES (1,'2024-01-01','A',1,1,1,NULL,'X','Night',2)",
])
def test_reject_foreign_parent(db_engine, statement):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO restaurants(name) VALUES ('Second')")
        conn.exec_driver_sql("INSERT INTO balaji_items VALUES ('A','Snack')")
    with pytest.raises(IntegrityError) as exc, db_engine.begin() as conn:
        conn.exec_driver_sql(statement)
    assert exc.value.orig.sqlstate == "23503"
