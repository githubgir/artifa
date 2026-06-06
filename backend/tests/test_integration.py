from __future__ import annotations

import io
import json
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from app.models import Provenance
from app.registry import ArtefactRegistry
from app.session import SessionManager


def test_load_test_data_registers_4_artefacts(test_client):
    response = test_client.post("/api/load-test-data?session_id=test1")
    assert response.status_code == 200
    data = response.json()
    assert data["count"] == 4
    assert "daily_returns" in data["manifest"]
    assert "position_history" in data["manifest"]
    assert "factor_exposures" in data["manifest"]
    assert "external_benchmark" in data["manifest"]


def test_get_manifest_returns_string(test_client):
    test_client.post("/api/load-test-data?session_id=test2")
    response = test_client.get("/api/manifest?session_id=test2")
    assert response.status_code == 200
    data = response.json()
    assert "manifest" in data
    assert isinstance(data["manifest"], str)
    assert "daily_returns" in data["manifest"]


def test_delete_registry_clears_it(test_client):
    test_client.post("/api/load-test-data?session_id=test3")
    manifest_before = test_client.get("/api/manifest?session_id=test3").json()["manifest"]
    assert "daily_returns" in manifest_before

    response = test_client.delete("/api/registry?session_id=test3")
    assert response.status_code == 200

    manifest_after = test_client.get("/api/manifest?session_id=test3").json()["manifest"]
    assert manifest_after == "No artefacts registered."


def test_upload_csv_via_chat_registers_artefact(test_client):
    csv_content = "returns,date\n0.01,2021-01-01\n-0.02,2021-01-02\n0.03,2021-01-03\n"
    csv_bytes = csv_content.encode()

    mock_sse_text = 'event: text\ndata: {"text": "File uploaded."}\n\n'

    # Patch chat_turn at the main module import site and disable llm_describe.
    with patch("app.main.chat_turn") as mock_chat, \
         patch("app.main._get_llm_describe", return_value=None):
        mock_chat.return_value = iter([mock_sse_text])
        response = test_client.post(
            "/api/chat",
            data={"message": "I uploaded a returns file", "session_id": "test4"},
            files={"file": ("returns_data.csv", io.BytesIO(csv_bytes), "text/csv")},
        )

    assert response.status_code == 200

    manifest_resp = test_client.get("/api/manifest?session_id=test4")
    manifest = manifest_resp.json()["manifest"]
    assert "returns_data" in manifest


def test_chain_register_derived_shows_parents(test_client, fake_redis_server):
    from app.session import SessionManager

    session_id = "test5"
    sm = SessionManager.__new__(SessionManager)
    sm._redis = fake_redis_server

    reg = ArtefactRegistry()
    df_a = pd.DataFrame({"val": [1.0, 2.0, 3.0]})
    df_b = pd.DataFrame({"val": [4.0, 5.0, 6.0]})
    reg.register("artefact_a", df_a, "artefact a", provenance=Provenance.ENGINE)
    reg.register("artefact_b", df_b, "artefact b", provenance=Provenance.ENGINE)
    sm.save(session_id, reg)

    derived_df = pd.DataFrame({"combined": [5.0, 7.0, 9.0]})
    execution_id = "exec-test-id-123"
    sm.store_execution_result(execution_id, derived_df)

    import app.main as main_module
    main_module.session_manager = sm

    response = test_client.post(
        "/api/register-derived",
        json={
            "name": "combined_result",
            "description": "Sum of a and b",
            "execution_id": execution_id,
            "session_id": session_id,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert "combined_result" in data["manifest"]
