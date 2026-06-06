from __future__ import annotations

import datetime
from typing import Any

import numpy as np
import pandas as pd

from app.models import Artefact, Provenance

_ICONS: dict[Provenance, str] = {
    Provenance.ENGINE: "📦",
    Provenance.USER_UPLOAD: "📤",
    Provenance.DERIVED: "🔬",
}


def _dtype_summary(data: Any) -> str:
    if isinstance(data, pd.DataFrame):
        return f"DataFrame {len(data):,} × {len(data.columns):,}"
    if isinstance(data, pd.Series):
        return f"Series len={len(data):,}"
    if isinstance(data, np.ndarray):
        return f"ndarray shape={data.shape}"
    return type(data).__name__


def _schema_line(data: Any) -> str:
    if isinstance(data, pd.DataFrame):
        parts = []
        for col, dtype in data.dtypes.items():
            label = str(dtype)
            if dtype == object and data[col].nunique() < 20:
                label += " (cat)"
            elif hasattr(dtype, "name") and "category" in dtype.name:
                label += " (cat)"
            parts.append(f"{col}: {label}")
        return "   Schema: " + " | ".join(parts)
    if isinstance(data, pd.Series):
        dtype = data.dtype
        label = str(dtype)
        if dtype == object and data.nunique() < 20:
            label += " (cat)"
        elif hasattr(dtype, "name") and "category" in dtype.name:
            label += " (cat)"
        return f"   Schema: dtype: {label}"
    return ""


class ArtefactRegistry:
    def __init__(self) -> None:
        self._store: dict[str, Artefact] = {}

    def register(
        self,
        name: str,
        data: Any,
        description: str,
        provenance: Provenance = Provenance.DERIVED,
        parents: list[str] | None = None,
    ) -> Artefact:
        if not isinstance(provenance, Provenance):
            raise ValueError(f"Unknown provenance: {provenance!r}")
        artefact = Artefact(
            name=name,
            data=data,
            description=description,
            dtype_summary=_dtype_summary(data),
            provenance=provenance,
            created_at=datetime.datetime.utcnow(),
            parent_artefacts=parents or [],
        )
        self._store[name] = artefact
        return artefact

    def get(self, name: str) -> Any:
        if name not in self._store:
            available = ", ".join(f"'{n}'" for n in self._store)
            raise KeyError(f"Artefact '{name}' not found. Available: {available}")
        return self._store[name].data

    def get_artefact(self, name: str) -> Artefact:
        if name not in self._store:
            available = ", ".join(f"'{n}'" for n in self._store)
            raise KeyError(f"Artefact '{name}' not found. Available: {available}")
        return self._store[name]

    def manifest(self) -> str:
        if not self._store:
            return "No artefacts registered."
        lines: list[str] = []
        for artefact in self._store.values():
            icon = _ICONS[artefact.provenance]
            prov_str = artefact.provenance.value
            line = (
                f"{icon} [{prov_str:<12}] `{artefact.name:<30}` "
                f"{artefact.dtype_summary:<30} {artefact.description}"
            )
            lines.append(line)
            if artefact.provenance == Provenance.DERIVED and artefact.parent_artefacts:
                lines.append(f"   └─ derived from: {', '.join(artefact.parent_artefacts)}")
            schema = _schema_line(artefact.data)
            if schema:
                lines.append(schema)
            if isinstance(artefact.data, (pd.DataFrame, pd.Series)):
                sample = artefact.data.head(2).to_string()
                lines.append(f"   Sample (2 rows):\n{sample}")
            lines.append("")
        return "\n".join(lines)

    def names(self) -> list[str]:
        return list(self._store.keys())

    def clear(self) -> None:
        self._store.clear()

    def __len__(self) -> int:
        return len(self._store)
