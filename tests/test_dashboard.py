from streamlit.testing.v1 import AppTest

from app.db import ROOT
from app.ingest import load_sales
from dashboard import api


def test_dashboard_pages_and_orders(db_engine, monkeypatch, owner_credentials, owner_client):
    from app.llm.ollama import Ollama
    monkeypatch.setattr(Ollama, "native", lambda self, messages, tools: [{"name": "inventory", "arguments": {}}])
    with db_engine.begin() as conn:
        load_sales(conn)
    with owner_client() as client:
        monkeypatch.setenv("RESTAURANT_API_URL", "http://testserver")
        monkeypatch.setattr(api.httpx, "request", client.request)
        app = AppTest.from_file(ROOT / "dashboard/main.py", default_timeout=30).run()
        app.text_input[0].set_value(owner_credentials["username"])
        app.text_input[1].set_value(owner_credentials["password"])
        app.button[0].click().run()
        assert not app.exception and not app.error
        assert app.metric[1].value == "1000"
        app.switch_page("pages/ai_manager.py").run()
        app.radio[0].set_value("Specialized agent").run()
        assert not app.exception and not app.error
        assert app.selectbox[0].options == ["Inventory Agent", "Kitchen Agent", "Staff Agent", "Demand Agent"]
        app.radio[0].set_value("Manager agent").run()
        app.chat_input[0].set_value("Show stock shortages and forecast sales for next month").run()
        assert not app.exception and not app.error
        assert any("Delegation trace" in e.label for e in app.expander)
        assert "forecast sales for next month" in app.warning[0].value
        for page in ("sales", "inventory", "kitchen", "staff", "ai_manager", "agent_memory", "operations_center", "orders"):
            app.switch_page(f"pages/{page}.py").run()
            assert not app.exception and not app.error
        app.multiselect[0].set_value([1]).run()
        app.button[0].click().run()
        assert app.success and len(client.get("/orders").json()) == 5
        app.button[1].click().run()
        assert client.get("/orders").json()[0]["status"] == "preparing"


def test_dashboard_switch_clears_conversation(db_engine, owner_credentials, monkeypatch):
    import streamlit as st
    from unittest.mock import Mock
    from fastapi.testclient import TestClient
    from app.main import create_app

    # Exercise entrypoint reruns independently of AppTest switching to a page script.
    monkeypatch.setattr(st, "navigation", lambda pages, **options: Mock())
    with db_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO restaurants(name) VALUES ('Second')")
        conn.exec_driver_sql("INSERT INTO restaurant_memberships SELECT id,2,'manager' FROM users")
    with TestClient(create_app(db_engine)) as client:
        monkeypatch.setattr(api.httpx,"request",client.request)
        app = AppTest.from_file(ROOT / "dashboard/main.py", default_timeout=30).run()
        app.text_input[0].set_value(owner_credentials["username"])
        app.text_input[1].set_value(owner_credentials["password"])
        app.button[0].click().run()
        app.session_state["ai_conversation"] = [{"role":"user","content":"Private first restaurant turn"}]
        token = app.session_state["access_token"]
        app.sidebar.selectbox[0].set_value(2)
        app.sidebar.button[1].click().run()
        assert not app.exception and app.session_state["active_scope"][1] == 2
        assert "ai_conversation" not in app.session_state
        app.sidebar.button[0].click().run()
        assert "access_token" not in app.session_state
        assert client.get("/auth/me",headers={"Authorization":"Bearer "+token}).status_code == 401


def test_login_detects_stale_backend(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import pytest

    with TestClient(FastAPI()) as stale:
        assert stale.post("/auth/login",json={}).status_code == 404
        paths = []
        def send(method, url, **kwargs):
            paths.append((method, url))
            return stale.request(method, url, **kwargs)
        monkeypatch.setattr(api.httpx,"request",send)
        monkeypatch.setenv("RESTAURANT_API_URL","http://testserver")
        with pytest.raises(api.APIError,match="lacks the Phase 2E"):
            api.login("unused","unused")
        assert paths == [("GET","http://testserver/openapi.json")]


def test_live_http_dashboard_login(db_engine, owner_credentials, monkeypatch):
    import socket
    import threading
    import time
    import httpx
    import uvicorn
    from app.main import create_app

    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(create_app(db_engine),log_level="error"))
        thread = threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            deadline = time.monotonic()+10
            while not server.started and thread.is_alive() and time.monotonic()<deadline:
                time.sleep(0.05)
            assert server.started
            monkeypatch.setenv("RESTAURANT_API_URL",base)
            app = AppTest.from_file(ROOT / "dashboard/main.py",default_timeout=30).run()
            app.text_input[0].set_value(owner_credentials["username"])
            app.text_input[1].set_value(owner_credentials["password"])
            app.button[0].click().run()
            assert not app.error and not app.exception and app.metric
            token = app.session_state["access_token"]
            headers = {"Authorization":"Bearer "+token}
            assert httpx.get(base+"/auth/me",headers=headers).json()["memberships"][0]["role"]=="owner"
            assert httpx.post(base+"/auth/logout",headers=headers).is_success
            assert httpx.get(base+"/analytics/health",headers=headers).status_code==401
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def test_ai_manager_shows_tool_trace(db_engine, monkeypatch, owner_credentials, owner_client):
    from app.llm.ollama import Ollama
    monkeypatch.setattr(Ollama, "native", lambda *a: [{"name": "kitchen", "arguments": {}},
                                                     {"name": "inventory", "arguments": {}}])
    with owner_client() as client:
        monkeypatch.setenv("RESTAURANT_API_URL", "http://testserver")
        monkeypatch.setattr(api.httpx, "request", client.request)
        app = AppTest.from_file(ROOT / "dashboard/main.py", default_timeout=30).run()
        app.text_input[0].set_value(owner_credentials["username"])
        app.text_input[1].set_value(owner_credentials["password"])
        app.button[0].click().run()
        app.switch_page("pages/ai_manager.py").run()
        app.radio[0].set_value("Tool calling").run()
        app.chat_input[0].set_value("Kitchen and stock?").run()
        assert not app.exception and not app.error
        assert app.expander[0].label == "Tool trace (2 read-only calls)"
        assert list(app.dataframe[0].value["Tool"]) == ["kitchen", "inventory"]
        app.radio[0].set_value("Stateful agent").run()
        app.chat_input[0].set_value("Kitchen and stock?").run()
        assert not app.exception and not app.error
        assert any(panel.label == "Agent execution trace" for panel in app.expander)
        assert any("outcome" in frame.value.columns for frame in app.dataframe)
