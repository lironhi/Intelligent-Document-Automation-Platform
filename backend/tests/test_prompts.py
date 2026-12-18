from __future__ import annotations

from fastapi.testclient import TestClient


def _prompt(client: TestClient) -> dict:
    prompts = client.get("/api/prompts").json()
    assert len(prompts) == 1
    return prompts[0]


def test_default_prompts_are_seeded_with_one_active_and_one_draft(client: TestClient) -> None:
    prompt = _prompt(client)
    assert prompt["key"] == "document_extraction"
    assert prompt["active_version"]["version_number"] == 1
    versions = client.get(f"/api/prompts/{prompt['id']}/versions").json()
    assert [(v["version_number"], v["status"]) for v in versions] == [(2, "draft"), (1, "active")]
    assert "Hebrew" in versions[1]["content"] or "עברית" in versions[1]["content"]


def test_saving_creates_a_draft_without_activating(client: TestClient) -> None:
    prompt = _prompt(client)
    base = prompt["active_version"]["content"]
    response = client.post(
        f"/api/prompts/{prompt['id']}/versions",
        json={"content": base + "\n- Extra rule for tests.", "change_note": "test", "created_by": "finance"},
    )
    assert response.status_code == 201
    created = response.json()
    assert created["status"] == "draft" and created["version_number"] == 3
    assert _prompt(client)["active_version"]["version_number"] == 1


def test_identical_content_and_too_short_prompts_are_rejected(client: TestClient) -> None:
    prompt = _prompt(client)
    same = client.post(f"/api/prompts/{prompt['id']}/versions", json={"content": prompt["active_version"]["content"]})
    assert same.status_code == 409 and same.json()["error"]["code"] == "prompt_unchanged"
    short = client.post(f"/api/prompts/{prompt['id']}/versions", json={"content": "too short"})
    assert short.status_code == 400


def test_activation_and_rollback_keep_exactly_one_active(client: TestClient) -> None:
    prompt = _prompt(client)
    versions = {v["version_number"]: v for v in client.get(f"/api/prompts/{prompt['id']}/versions").json()}
    assert client.post(f"/api/prompts/versions/{versions[2]['id']}/activate").json()["status"] == "active"
    statuses = {v["version_number"]: v["status"] for v in client.get(f"/api/prompts/{prompt['id']}/versions").json()}
    assert statuses == {1: "archived", 2: "active"}
    # Roll back to v1
    client.post(f"/api/prompts/versions/{versions[1]['id']}/activate")
    statuses = {v["version_number"]: v["status"] for v in client.get(f"/api/prompts/{prompt['id']}/versions").json()}
    assert statuses == {1: "active", 2: "archived"}
    history = client.get(f"/api/prompts/{prompt['id']}/activations").json()
    assert [h["action"] for h in history[:2]] == ["rollback", "activate"]
    assert history[0]["previous_version_number"] == 2


def test_processing_records_the_prompt_version(client: TestClient) -> None:
    from tests.conftest import ingest

    prompt = _prompt(client)
    versions = {v["version_number"]: v for v in client.get(f"/api/prompts/{prompt['id']}/versions").json()}
    client.post(f"/api/prompts/versions/{versions[2]['id']}/activate")
    email = ingest(client, "e01_sharon_sep.eml")
    doc = client.get(f"/api/documents/{email['attachments'][0]['document_id']}").json()
    assert doc["metadata"]["prompt_version_id"] == versions[2]["id"]
    assert doc["metadata"]["prompt_label"] == "document_extraction v2"
    updated = {v["version_number"]: v for v in client.get(f"/api/prompts/{prompt['id']}/versions").json()}
    assert updated[2]["documents_processed"] == 1


def test_guardrail_is_exposed_read_only(client: TestClient) -> None:
    body = client.get("/api/prompts/guardrail").json()
    assert "untrusted" in body["guardrail"]
    assert "total_amount" in body["document_fields"]
