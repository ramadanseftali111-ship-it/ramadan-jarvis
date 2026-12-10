import httpx


def test_report_section_detail_contract(client: httpx.Client):
    response = client.get("/report/sections/ai-memory")
    assert response.status_code == 200
    payload = response.json()
    assert payload["slug"] == "ai-memory"
    assert payload["score"] == 94
    for field in ("direct", "integration", "external", "custom", "limits"):
        assert payload[field]


def test_unknown_report_section_is_rejected(client: httpx.Client):
    response = client.get("/report/sections/does-not-exist")
    assert response.status_code == 404
