from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from app.db import ROOT
from app.ingest import load_sales
from app.main import create_app
from dashboard import api


def test_dashboard_pages_and_orders(db_engine, monkeypatch):
    with db_engine.begin() as conn:
        load_sales(conn)
    with TestClient(create_app(db_engine)) as client:
        monkeypatch.setenv("RESTAURANT_API_URL", "http://testserver")
        monkeypatch.setattr(api.httpx, "request", client.request)
        app = AppTest.from_file(ROOT / "dashboard/main.py", default_timeout=30).run()
        assert not app.exception and not app.error
        assert app.metric[1].value == "1000"
        for page in ("sales", "inventory", "kitchen", "staff", "ai_manager", "orders"):
            app.switch_page(f"pages/{page}.py").run()
            assert not app.exception and not app.error
        app.multiselect[0].set_value([1]).run()
        app.button[0].click().run()
        assert app.success and len(client.get("/orders").json()) == 5
        app.button[1].click().run()
        assert client.get("/orders").json()[0]["status"] == "preparing"
