from __future__ import annotations

import pandas as pd
import pytest

from app.models import Provenance
from app.registry import ArtefactRegistry


def test_empty_registry_manifest():
    reg = ArtefactRegistry()
    assert reg.manifest() == "No artefacts registered."


def test_register_dataframe_manifest_dtype_summary():
    reg = ArtefactRegistry()
    df = pd.DataFrame({"a": [1, 2, 3], "b": [4.0, 5.0, 6.0]})
    reg.register("test_df", df, "Test dataframe", provenance=Provenance.ENGINE)
    manifest = reg.manifest()
    assert "DataFrame" in manifest
    assert "test_df" in manifest


def test_provenance_icons_in_manifest():
    reg = ArtefactRegistry()
    df = pd.DataFrame({"x": [1]})
    reg.register("eng", df, "engine", provenance=Provenance.ENGINE)
    reg.register("upl", df, "upload", provenance=Provenance.USER_UPLOAD)
    reg.register("der", df, "derived", provenance=Provenance.DERIVED)
    manifest = reg.manifest()
    assert "📦" in manifest
    assert "📤" in manifest
    assert "🔬" in manifest


def test_derived_artefact_lists_parents():
    reg = ArtefactRegistry()
    df = pd.DataFrame({"x": [1]})
    reg.register("parent_a", df, "parent a", provenance=Provenance.ENGINE)
    reg.register("parent_b", df, "parent b", provenance=Provenance.ENGINE)
    reg.register("child", df, "derived child", provenance=Provenance.DERIVED, parents=["parent_a", "parent_b"])
    manifest = reg.manifest()
    assert "derived from" in manifest
    assert "parent_a" in manifest
    assert "parent_b" in manifest


def test_get_raises_keyerror_with_helpful_message():
    reg = ArtefactRegistry()
    df = pd.DataFrame({"x": [1]})
    reg.register("existing", df, "exists", provenance=Provenance.ENGINE)
    with pytest.raises(KeyError) as exc_info:
        reg.get("missing_artefact")
    assert "missing_artefact" in str(exc_info.value)
    assert "existing" in str(exc_info.value)


def test_register_invalid_provenance_raises_value_error():
    reg = ArtefactRegistry()
    df = pd.DataFrame({"x": [1]})
    with pytest.raises(ValueError):
        reg.register("name", df, "desc", provenance="INVALID")  # type: ignore[arg-type]


def test_overwrite_existing_name_succeeds():
    reg = ArtefactRegistry()
    df1 = pd.DataFrame({"x": [1]})
    df2 = pd.DataFrame({"x": [2, 3]})
    reg.register("name", df1, "first", provenance=Provenance.ENGINE)
    reg.register("name", df2, "second", provenance=Provenance.ENGINE)
    assert len(reg) == 1
    result = reg.get("name")
    assert len(result) == 2


def test_len_returns_correct_count():
    reg = ArtefactRegistry()
    df = pd.DataFrame({"x": [1]})
    assert len(reg) == 0
    reg.register("a", df, "a", provenance=Provenance.ENGINE)
    reg.register("b", df, "b", provenance=Provenance.ENGINE)
    assert len(reg) == 2


def test_manifest_includes_2_sample_rows():
    reg = ArtefactRegistry()
    df = pd.DataFrame({"a": [10, 20, 30, 40], "b": [1.1, 2.2, 3.3, 4.4]})
    reg.register("df_sample", df, "sample df", provenance=Provenance.ENGINE)
    manifest = reg.manifest()
    assert "Sample (2 rows)" in manifest


def test_manifest_marks_categorical_dtype():
    reg = ArtefactRegistry()
    df = pd.DataFrame({
        "value": [1.0, 2.0, 3.0],
        "sector": pd.Categorical(["Tech", "Finance", "Tech"]),
    })
    reg.register("cat_df", df, "categorical df", provenance=Provenance.ENGINE)
    manifest = reg.manifest()
    assert "(cat)" in manifest
