from __future__ import annotations

import io
import re
from typing import Callable

import pandas as pd

from app.models import IngestedFile

_SUPPORTED = {".csv", ".xlsx", ".xls", ".parquet", ".json"}
_DATE_SUBSTRINGS = {"date", "time", "timestamp", "dt"}
_SOURCE_DATA_PATTERNS = re.compile(r"returns|price|weight|exposure", re.IGNORECASE)
_REFERENCE_DATA_PATTERNS = re.compile(r"benchmark|reference|index|isin", re.IGNORECASE)


def _slugify(filename: str) -> str:
    name = filename.rsplit(".", 1)[0]
    name = name.lower()
    name = re.sub(r"[^a-z0-9]+", "_", name)
    return name.strip("_")


def _detect_date_col(df: pd.DataFrame) -> str | None:
    for col in df.columns:
        for sub in _DATE_SUBSTRINGS:
            if sub in col.lower():
                return col
    return None


def _classify(df: pd.DataFrame) -> str:
    for col in df.columns:
        if _SOURCE_DATA_PATTERNS.search(col):
            return "source_data"
    for col in df.columns:
        if _REFERENCE_DATA_PATTERNS.search(col):
            return "reference_data"
    return "ambiguous"


def ingest_file(
    filename: str,
    raw_bytes: bytes,
    llm_describe: Callable[[str, str], str] | None = None,
) -> IngestedFile:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in _SUPPORTED:
        raise ValueError(f"Unsupported file extension '{ext}'. Supported: {sorted(_SUPPORTED)}")

    buf = io.BytesIO(raw_bytes)
    if ext == ".csv":
        df = pd.read_csv(buf)
    elif ext in (".xlsx", ".xls"):
        df = pd.read_excel(buf)
    elif ext == ".parquet":
        df = pd.read_parquet(buf)
    elif ext == ".json":
        df = pd.read_json(buf)

    warnings: list[str] = []
    date_col = _detect_date_col(df)
    if date_col is not None:
        try:
            df[date_col] = pd.to_datetime(df[date_col])
            df = df.set_index(date_col).sort_index()
        except Exception as e:
            warnings.append(f"Could not parse '{date_col}' as datetime: {e}")

    classification = _classify(df)
    suggested_name = _slugify(filename)

    schema_str = str(df.dtypes.to_dict())
    sample_str = df.head(3).to_string()

    description = f"Uploaded file: {filename}"
    if llm_describe is not None:
        try:
            description = llm_describe(schema_str, sample_str)
        except Exception:
            pass

    return IngestedFile(
        filename=filename,
        suggested_artefact_name=suggested_name,
        df=df,
        classification=classification,
        description=description,
        warnings=warnings,
    )
