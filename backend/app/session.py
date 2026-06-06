from __future__ import annotations

import datetime
import io
import json
import pickle
from typing import Any

import numpy as np
import pandas as pd
import redis

from app.models import Artefact, Provenance
from app.registry import ArtefactRegistry

_SESSION_TTL = 4 * 60 * 60
_EXEC_TTL = 60 * 60


def _serialize_data(data: Any) -> dict:
    if isinstance(data, pd.DataFrame):
        buf = io.BytesIO()
        data.to_parquet(buf)
        return {"type": "dataframe", "bytes": buf.getvalue().hex()}
    if isinstance(data, pd.Series):
        frame = data.to_frame()
        buf = io.BytesIO()
        frame.to_parquet(buf)
        return {"type": "series", "name": data.name, "bytes": buf.getvalue().hex()}
    if isinstance(data, np.ndarray):
        return {
            "type": "ndarray",
            "bytes": data.tobytes().hex(),
            "dtype": str(data.dtype),
            "shape": list(data.shape),
        }
    return {"type": "scalar", "bytes": pickle.dumps(data).hex()}


def _deserialize_data(d: dict) -> Any:
    t = d["type"]
    if t == "dataframe":
        return pd.read_parquet(io.BytesIO(bytes.fromhex(d["bytes"])))
    if t == "series":
        frame = pd.read_parquet(io.BytesIO(bytes.fromhex(d["bytes"])))
        col = d.get("name") or frame.columns[0]
        s = frame.iloc[:, 0]
        s.name = col
        return s
    if t == "ndarray":
        arr = np.frombuffer(bytes.fromhex(d["bytes"]), dtype=np.dtype(d["dtype"]))
        return arr.reshape(d["shape"])
    return pickle.loads(bytes.fromhex(d["bytes"]))  # noqa: S301


def _registry_to_dict(registry: ArtefactRegistry) -> dict:
    artefacts = {}
    for name, artefact in registry._store.items():
        artefacts[name] = {
            "name": artefact.name,
            "description": artefact.description,
            "dtype_summary": artefact.dtype_summary,
            "provenance": artefact.provenance.value,
            "created_at": artefact.created_at.isoformat(),
            "parent_artefacts": artefact.parent_artefacts,
            "data": _serialize_data(artefact.data),
        }
    return artefacts


def _registry_from_dict(d: dict) -> ArtefactRegistry:
    registry = ArtefactRegistry()
    for name, entry in d.items():
        artefact = Artefact(
            name=entry["name"],
            data=_deserialize_data(entry["data"]),
            description=entry["description"],
            dtype_summary=entry["dtype_summary"],
            provenance=Provenance(entry["provenance"]),
            created_at=datetime.datetime.fromisoformat(entry["created_at"]),
            parent_artefacts=entry.get("parent_artefacts", []),
        )
        registry._store[name] = artefact
    return registry


class SessionManager:
    def __init__(self, redis_url: str) -> None:
        self._redis = redis.from_url(redis_url, decode_responses=False)

    def _registry_key(self, session_id: str) -> str:
        return f"registry:{session_id}"

    def load(self, session_id: str) -> ArtefactRegistry:
        raw = self._redis.get(self._registry_key(session_id))
        if raw is None:
            return ArtefactRegistry()
        return _registry_from_dict(json.loads(raw))

    def save(self, session_id: str, registry: ArtefactRegistry) -> None:
        data = json.dumps(_registry_to_dict(registry))
        self._redis.set(self._registry_key(session_id), data, ex=_SESSION_TTL)

    def clear(self, session_id: str) -> None:
        self._redis.delete(self._registry_key(session_id))

    def store_execution_result(self, execution_id: str, data: Any) -> None:
        key = f"exec:{execution_id}"
        payload = json.dumps(_serialize_data(data))
        self._redis.set(key, payload, ex=_EXEC_TTL)

    def load_execution_result(self, execution_id: str) -> Any | None:
        raw = self._redis.get(f"exec:{execution_id}")
        if raw is None:
            return None
        return _deserialize_data(json.loads(raw))
