"""Phase 9.5.1: one restaurant's working day end to end in a throwaway restaurant, and how the app behaves when things go wrong.

CSV files go through upload, preview and commit; figures shown afterwards are checked against the rows imported; malformed files,
an empty restaurant, an expired session and an unavailable model are each tried. Restaurant 1 (the demo seed) is never changed.
"""
import base64

import pytest

from app.llm.ollama import Ollama, ProviderError
from conftest import make_restaurant

FILES = {
    "stations": "id,name,capacity\n1,Tandoor,1\n",
    "menu": "id,name,price_paise,prep_minutes,station_id\n1,Butter Naan,5000,5,1\n2,Plain Naan,4000,4,1\n",
    "inventory": "id,ingredient,unit,quantity,reorder_level\n1,Flour,kg,3,5\n2,Butter,kg,10,2\n",
    "recipes": "menu_id,ingredient_id,quantity\n1,1,0.25\n1,2,0.05\n2,1,0.2\n",
    "staff": "id,name,role,available\n1,Ravi,chef,1\n2,Meera,waiter,0\n",
}


def upload(client, dataset, text, action="commit"):
    """The browser's path: parse the file, map its columns one to one, then preview or commit."""
    parsed = client.post("/setup/file", json={"format": "csv", "content": base64.b64encode(text.encode()).decode(), "dataset": dataset})
    if parsed.status_code != 200:
        return parsed
    rid = client.get("/auth/me").json()["restaurant_id"]
    body = {**parsed.json(), "mapping": {h: h for h in parsed.json()["headers"]}, "restaurant_id": rid}
    return client.post(f"/setup/imports/{dataset}/{action}", json=body)


@pytest.fixture
def fresh(db_engine, owner_client):
    with owner_client() as client:
        make_restaurant(db_engine, client, "Disposable Kitchen")
        yield client


def test_import_preview_commit_and_a_working_day(fresh):
    preview = upload(fresh, "inventory", FILES["inventory"], "preview").json()
    assert preview["status"] != "applied" and fresh.get("/inventory").json() == []  # a preview writes nothing
    for dataset, text in FILES.items():
        assert upload(fresh, dataset, text).json()["status"] == "applied", dataset
    stock = {r["ingredient"]: r["quantity"] for r in fresh.get("/inventory").json()}
    assert stock == {"Flour": 3, "Butter": 10}
    assert "Paneer" not in str(fresh.get("/inventory").json())  # restaurant 1's records stay out of sight

    order = fresh.post("/orders", json={"items": [{"menu_id": 1, "quantity": 2}, {"menu_id": 2, "quantity": 1}]}).json()
    assert order["total_paise"] == 2 * 5000 + 4000
    assert fresh.patch(f"/orders/{order['order_id']}/status", json={"status": "preparing"}).status_code == 200
    stock = {r["ingredient"]: r["quantity"] for r in fresh.get("/inventory").json()}
    assert stock["Flour"] == pytest.approx(3 - 2 * 0.25 - 0.2) and stock["Butter"] == pytest.approx(10 - 2 * 0.05)
    second = fresh.post("/orders", json={"items": [{"menu_id": 2, "quantity": 1}]}).json()
    assert fresh.patch(f"/orders/{second['order_id']}/status", json={"status": "preparing"}).status_code == 409  # the tandoor holds one order

    answer = fresh.post("/agents/assistant", json={"message": "How much flour do we have?"}).json()
    assert "2.3 kg of Flour" in answer["reply"] and "below the reorder level of 5 kg" in answer["reply"]
    staff = fresh.post("/agents/assistant", json={"message": "How many chefs are available?"}).json()
    assert "1 of 1 chef" in staff["reply"]


@pytest.mark.parametrize("text, problem", [
    ("id,ingredient,unit,quantity,reorder_level\n1,Flour,kg,lots,5\n", "number"),
    ("id,ingredient,unit,quantity,reorder_level\n1,Flour,kg,-3,5\n", "negative"),
    ("id,ingredient,unit,quantity,reorder_level\n1,Flour,kg,3,5\n1,Flour,kg,4,5\n", "duplicate"),
    ("id,ingredient,unit,quantity,reorder_level\n1,=HYPERLINK(\"x\"),kg,3,5\n", "formula"),
])
def test_a_malformed_row_rejects_the_whole_file_and_writes_nothing(fresh, text, problem):
    result = upload(fresh, "inventory", text)
    assert result.status_code in (200, 422), problem
    if result.status_code == 200:
        assert result.json()["status"] == "rejected" and result.json()["errors"], problem
    assert fresh.get("/inventory").json() == []


@pytest.mark.parametrize("content", ["", base64.b64encode(b"\x89PNG\r\n\x1a\n\x00\x00").decode(), "not base64!"])
def test_empty_binary_or_garbled_uploads_are_refused_plainly(fresh, content):
    response = fresh.post("/setup/file", json={"format": "csv", "content": content})
    assert response.status_code == 422 and "Traceback" not in response.text


def test_an_empty_restaurant_gets_plain_answers_and_useful_suggestions(fresh):
    for question in ("How much flour do we have?", "What sells best?", "How busy will tomorrow be?", "Are we ready for tonight?", "Who is available today?"):
        response = fresh.post("/agents/assistant", json={"message": question})
        assert response.status_code == 200, question
        assert response.json()["completion"] in ("missing", "partial", "clarify"), question
    assert "How do I add our past sales?" in fresh.get("/agents/assistant/suggestions").json()["questions"]
    sales = fresh.post("/agents/assistant", json={"message": "What sells best?"}).json()
    assert "no sales records yet" in sales["reply"].lower()


def test_an_expired_session_is_refused_and_the_next_sign_in_works(db_engine, owner_client, owner_credentials):
    with owner_client() as client:
        assert client.get("/auth/me").status_code == 200
        with db_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE auth_sessions SET expires_at=clock_timestamp()-interval '1 minute'")
        assert client.get("/auth/me").status_code == 401
        assert client.post("/agents/assistant", json={"message": "How much paneer do we have?"}).status_code == 401
        token = client.post("/auth/login", json=owner_credentials).json()["access_token"]
        client.headers["Authorization"] = "Bearer " + token
        assert client.get("/auth/me").status_code == 200


def test_without_the_local_model_answers_still_come_from_the_records(db_engine, owner_client, monkeypatch):
    def down(self, path, payload=None):
        raise ProviderError(503, "Ollama unavailable.")
    monkeypatch.setattr(Ollama, "request", down)
    with owner_client() as client:
        assert client.get("/ai/health").status_code == 503  # the page shows "The local language model is not available"
        clear = client.post("/agents/assistant", json={"message": "How much paneer do we have?"}).json()
        assert clear["completion"] == "complete" and "2 kg of Paneer" in clear["reply"]
        unclear = client.post("/agents/assistant", json={"message": "hmm, thoughts on the vibe?"})
        assert unclear.status_code == 200 and unclear.json()["completion"] in ("clarify", "missing")
        assert client.get("/agents/assistant/suggestions").status_code == 200
