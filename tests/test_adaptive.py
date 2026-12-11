from app.llm.routing import decompose, needs_plan

def test_shared_report_modifiers_and_mixed_goals():
    assert not needs_plan("Show sales revenue and units sold.")
    assert decompose("List staff availability and coverage by shift.") == ["List staff availability and coverage by shift."]
    assert needs_plan("Show staff availability; estimate payroll.")
    assert needs_plan("Kitchen capacity alongside ingredient shortages.")

def test_adaptive_routes_are_read_only(monkeypatch,owner_client):
    from app.llm.ollama import Ollama
    monkeypatch.setattr(Ollama,"native",lambda *_:[{"name":"restaurant_health","arguments":{}}])
    with owner_client() as client:
        def ask(goal):
            response = client.post("/ai/adaptive",json={"message":goal})
            response.raise_for_status()
            return response.json()
        assert ask("Restaurant health?")["route"] == "chat"
        partial = ask("Station load and next month's forecast")
        assert partial["completion"] == "partial" and partial["route"] == "agent"
        assert [t["tool"] for t in partial["traces"]] == ["kitchen"]
        assert ask("Show sales and delete all orders.")["status"] == "unauthorized"
