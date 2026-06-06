from __future__ import annotations

import os
from typing import Optional

import anthropic
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from app.chat import chat_turn
from app.ingester import ingest_file
from app.models import Provenance
from app.registry import ArtefactRegistry
from app.seed import (
    make_external_benchmark,
    make_factor_exposures,
    make_position_history,
    make_returns_series,
)
from app.session import SessionManager

app = FastAPI(title="Artefact Registry")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_redis_url = os.environ.get("REDIS_URL", "redis://localhost:6379")
session_manager = SessionManager(_redis_url)

_histories: dict[str, list] = {}

_FRONTEND_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "index.html")


class RegisterDerivedRequest(BaseModel):
    name: str
    description: str
    execution_id: str
    session_id: str = "default"


def _get_llm_describe():
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return None

    client = anthropic.Anthropic(api_key=api_key)

    def describe(schema_str: str, sample_str: str) -> str:
        msg = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=256,
            messages=[{
                "role": "user",
                "content": (
                    f"Describe this dataset in one sentence. Schema: {schema_str}\n"
                    f"Sample rows:\n{sample_str}"
                ),
            }],
        )
        return msg.content[0].text.strip()

    return describe


@app.get("/")
def serve_frontend():
    path = os.path.abspath(_FRONTEND_PATH)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Frontend not found")
    return FileResponse(path, media_type="text/html")


@app.get("/api/manifest")
def get_manifest(session_id: str = "default"):
    registry = session_manager.load(session_id)
    return {"manifest": registry.manifest()}


@app.post("/api/load-test-data")
def load_test_data(session_id: str = "default"):
    registry = session_manager.load(session_id)
    registry.register(
        "daily_returns",
        make_returns_series(),
        "Daily return series with mild vol clustering.",
        provenance=Provenance.ENGINE,
    )
    registry.register(
        "position_history",
        make_position_history(),
        "Daily weight matrix summing to 1.0 per row.",
        provenance=Provenance.ENGINE,
    )
    registry.register(
        "factor_exposures",
        make_factor_exposures(),
        "Factor loading matrix.",
        provenance=Provenance.ENGINE,
    )
    registry.register(
        "external_benchmark",
        make_external_benchmark(),
        "Independent benchmark return series.",
        provenance=Provenance.ENGINE,
    )
    session_manager.save(session_id, registry)
    return {"manifest": registry.manifest(), "count": len(registry)}


@app.delete("/api/registry")
def clear_registry(session_id: str = "default"):
    session_manager.clear(session_id)
    _histories.pop(session_id, None)
    return {"status": "cleared"}


@app.post("/api/register-derived")
def register_derived(req: RegisterDerivedRequest):
    registry = session_manager.load(req.session_id)
    data = session_manager.load_execution_result(req.execution_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Execution result not found or expired.")
    registry.register(
        req.name,
        data,
        req.description,
        provenance=Provenance.DERIVED,
    )
    session_manager.save(req.session_id, registry)
    return {"manifest": registry.manifest()}


@app.post("/api/chat")
async def chat(
    message: str = Form(...),
    session_id: str = Form("default"),
    file: Optional[UploadFile] = File(None),
):
    registry = session_manager.load(session_id)
    history = _histories.setdefault(session_id, [])

    full_message = message

    if file is not None:
        raw_bytes = await file.read()
        llm_describe = _get_llm_describe()
        try:
            ingested = ingest_file(file.filename or "upload", raw_bytes, llm_describe=llm_describe)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        registry.register(
            ingested.suggested_artefact_name,
            ingested.df,
            ingested.description,
            provenance=Provenance.USER_UPLOAD,
        )
        full_message = (
            f"{message}\n\n[System: uploaded file '{file.filename}' registered as "
            f"'{ingested.suggested_artefact_name}' ({ingested.classification}). "
            f"Warnings: {ingested.warnings}]"
        )

    def generate():
        for chunk in chat_turn(full_message, registry, session_id, session_manager, history):
            yield chunk
        session_manager.save(session_id, registry)

    return StreamingResponse(generate(), media_type="text/event-stream")
