from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Provenance(str, Enum):
    ENGINE = "ENGINE"
    USER_UPLOAD = "USER_UPLOAD"
    DERIVED = "DERIVED"


@dataclass
class Artefact:
    name: str
    data: Any
    description: str
    dtype_summary: str
    provenance: Provenance
    created_at: datetime.datetime
    parent_artefacts: list[str] = field(default_factory=list)


@dataclass
class ExecutionResult:
    success: bool
    output: Any = None
    stdout: str = ""
    error: str = ""
    code: str = ""
    duration_ms: float = 0.0


@dataclass
class IngestedFile:
    filename: str
    suggested_artefact_name: str
    df: Any
    classification: str
    description: str
    warnings: list[str] = field(default_factory=list)
