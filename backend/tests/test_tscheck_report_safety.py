import httpx


def test_report_architecture_roadmap_security_contract(client: httpx.Client):
    response = client.get("/report")
    assert response.status_code == 200
    payload = response.json()
    assert {node["id"] for node in payload["architecture_nodes"]} >= {"hud", "api", "agent"}
    assert len(payload["roadmap"]) == 3
    assert len(payload["risks"]) >= 4
    assert any("fail-closed" in risk["mitigation"].lower() for risk in payload["risks"])
    assert all("MOCKED" in service["status"] for service in payload["services"])
