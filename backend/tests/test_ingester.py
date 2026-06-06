from __future__ import annotations

import io

import pandas as pd
import pytest

from app.ingester import ingest_file, _slugify


def _make_csv(df: pd.DataFrame) -> bytes:
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return buf.getvalue().encode()


def test_csv_with_date_column_sets_date_as_index():
    df = pd.DataFrame({
        "date": ["2021-01-01", "2021-01-02", "2021-01-03"],
        "value": [1.0, 2.0, 3.0],
    })
    raw = _make_csv(df)
    result = ingest_file("data.csv", raw)
    assert result.df.index.name == "date"
    assert hasattr(result.df.index, "dtype")
    assert str(result.df.index.dtype).startswith("datetime")


def test_csv_without_date_column_has_integer_index():
    df = pd.DataFrame({"price": [10.0, 20.0], "volume": [100, 200]})
    raw = _make_csv(df)
    result = ingest_file("prices.csv", raw)
    assert result.df.index.tolist() == [0, 1]


def test_csv_with_returns_column_classified_as_source_data():
    df = pd.DataFrame({"returns": [0.01, -0.02, 0.03]})
    raw = _make_csv(df)
    result = ingest_file("returns.csv", raw)
    assert result.classification == "source_data"


def test_csv_with_benchmark_column_classified_as_reference_data():
    df = pd.DataFrame({"benchmark": [100, 101, 102], "value": [1, 2, 3]})
    raw = _make_csv(df)
    result = ingest_file("bench.csv", raw)
    assert result.classification == "reference_data"


def test_unsupported_extension_raises_value_error():
    with pytest.raises(ValueError, match="Unsupported file extension"):
        ingest_file("data.txt", b"hello")


def test_slugify_filename():
    assert _slugify("My Data File.csv") == "my_data_file"
    assert _slugify("hello-world.xlsx") == "hello_world"
    assert _slugify("  spaces  .csv") == "spaces"


def test_llm_describe_callback_called_with_schema_and_sample():
    df = pd.DataFrame({"weight": [0.5, 0.3, 0.2]})
    raw = _make_csv(df)
    calls = []

    def mock_describe(schema_str: str, sample_str: str) -> str:
        calls.append((schema_str, sample_str))
        return "Mock description"

    result = ingest_file("weights.csv", raw, llm_describe=mock_describe)
    assert len(calls) == 1
    schema_str, sample_str = calls[0]
    assert "weight" in schema_str
    assert "weight" in sample_str
    assert result.description == "Mock description"


def test_llm_describe_exception_uses_fallback():
    df = pd.DataFrame({"exposure": [0.1, 0.2]})
    raw = _make_csv(df)

    def bad_describe(schema_str: str, sample_str: str) -> str:
        raise RuntimeError("LLM unavailable")

    result = ingest_file("exposure_data.csv", raw, llm_describe=bad_describe)
    assert "exposure_data.csv" in result.description or "Uploaded file" in result.description
