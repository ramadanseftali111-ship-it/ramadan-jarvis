import httpx


def test_report_overview_contract(client: httpx.Client):
    response = client.get("/report")
    assert response.status_code == 200
    payload = response.json()
    assert payload["title"] == "RAMADAN J.A.R.V.I.S."
    assert payload["overall_score"] == 88
    assert len(payload["sections"]) == 8
    assert payload["services"]
