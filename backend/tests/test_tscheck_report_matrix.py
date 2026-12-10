import httpx


def test_report_matrix_contains_filterable_capabilities(client: httpx.Client):
    response = client.get("/report")
    assert response.status_code == 200
    sections = response.json()["sections"]
    windows = [item for item in sections if "Windows" in item["title"]]
    assert len(windows) == 1
    assert windows[0]["slug"] == "windows-control"
    assert [item for item in sections if item["score"] < 80]
    assert [item for item in sections if item["score"] >= 90]
