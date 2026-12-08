from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient

from app.main import create_app


def order(client, menu_id, quantity=1):
    response = client.post("/orders", json={"items": [{"menu_id": menu_id, "quantity": quantity}]})
    assert response.status_code == 201
    return response.json()["order_id"]


def prepare(client, order_id):
    return client.patch(f"/orders/{order_id}/status", json={"status": "preparing"}).status_code


def test_operations(db_engine):
    with TestClient(create_app(db_engine)) as client:
        for path, count in {"tables": 15, "skills": 10, "shifts": 10, "stations": 4,
                            "recipes": 9, "suppliers": 6}.items():
            data = client.get("/operations/" + path).json()
            assert data["source"] == "synthetic" and len(data["records"]) == count
        roles = [r["role"] for r in client.get("/staff").json()]
        assert [roles.count(r) for r in ("chef", "waiter", "manager")] == [4, 5, 1]


def test_capacity_and_once_only(db_engine):
    with TestClient(create_app(db_engine)) as client, ThreadPoolExecutor(2) as pool:
        first, second = [order(client, 3) for _ in range(2)]
        results = list(pool.map(lambda oid: prepare(client, oid), [first, second]))
        assert sorted(results) == [200, 409]
        winner, loser = (first, second) if results[0] == 200 else (second, first)
        assert prepare(client, winner) == 409
        assert client.patch(f"/orders/{winner}/status", json={"status": "cancelled"}).is_success
        assert sorted(pool.map(lambda _: prepare(client, loser), range(2))) == [200, 409]
        with db_engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT quantity=14.8 FROM inventory WHERE id=3").scalar_one()
            assert conn.exec_driver_sql("SELECT count(*) FROM inventory_usage").scalar_one() == 4


def test_shortage_rolls_back(db_engine):
    with TestClient(create_app(db_engine)) as client:
        with db_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE inventory SET quantity=0 WHERE id=5")
        oid = order(client, 1)
        assert prepare(client, oid) == 409
        with db_engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT quantity FROM inventory WHERE id=1").scalar_one() == 2
            assert conn.exec_driver_sql("SELECT count(*) FROM inventory_usage").scalar_one() == 0
            assert conn.exec_driver_sql("SELECT status FROM orders WHERE id=%s", (oid,)).scalar_one() == "pending"
