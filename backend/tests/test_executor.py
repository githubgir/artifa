from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.executor import run_analysis
from app.models import Provenance
from tests.fixtures import registry  # noqa: F401
from tests.valid_code_examples import VALID_EXAMPLES
from tests.violating_code_examples import VIOLATING_EXAMPLES


@pytest.mark.parametrize("example", VALID_EXAMPLES, ids=[e["id"] for e in VALID_EXAMPLES])
def test_valid_examples_pass(example, registry):
    result = run_analysis(
        code=example["code"],
        registry=registry,
        requested_artefacts=example["artefacts"],
    )
    assert result.success, f"{example['id']} failed: {result.error}"
    if example["expected_type"] is not None:
        assert isinstance(result.output, example["expected_type"]), (
            f"{example['id']}: expected {example['expected_type']}, got {type(result.output)}"
        )


@pytest.mark.parametrize(
    "example",
    [e for e in VIOLATING_EXAMPLES if e["expected_layer"] == "AST"],
    ids=[e["id"] for e in VIOLATING_EXAMPLES if e["expected_layer"] == "AST"],
)
def test_ast_violations_blocked(example, registry):
    result = run_analysis(
        code=example["code"],
        registry=registry,
        requested_artefacts=example.get("artefacts", []),
    )
    assert not result.success, f"{example['id']} should have been blocked"


@pytest.mark.parametrize(
    "example",
    [e for e in VIOLATING_EXAMPLES if e["expected_layer"] == "Runtime"],
    ids=[e["id"] for e in VIOLATING_EXAMPLES if e["expected_layer"] == "Runtime"],
)
def test_runtime_violations_blocked(example, registry):
    result = run_analysis(
        code=example["code"],
        registry=registry,
        requested_artefacts=example.get("artefacts", []),
    )
    assert not result.success, f"{example['id']} should have failed"


def test_timeout_kills_infinite_loop(registry):
    vl10 = next(e for e in VIOLATING_EXAMPLES if e["id"] == "VL-10")
    result = run_analysis(
        code=vl10["code"],
        registry=registry,
        requested_artefacts=vl10.get("artefacts", []),
        timeout=2,
    )
    assert not result.success
    assert "timed out" in result.error.lower() or "timeout" in result.error.lower()


def test_missing_artefact_blocked_pre_execution(registry):
    vl11 = next(e for e in VIOLATING_EXAMPLES if e["id"] == "VL-11")
    result = run_analysis(
        code=vl11["code"],
        registry=registry,
        requested_artefacts=vl11.get("artefacts", ["nonexistent_xyz"]),
    )
    assert not result.success
    assert "nonexistent_xyz" in result.error


def test_dry_run_valid_code_passes(registry):
    result = run_analysis(
        code="result = daily_returns.mean()",
        registry=registry,
        requested_artefacts=["daily_returns"],
        dry_run=True,
    )
    assert result.success
    assert result.output is None


@pytest.mark.parametrize(
    "example",
    [e for e in VIOLATING_EXAMPLES if e["expected_layer"] == "AST"],
    ids=[f"dry_run_{e['id']}" for e in VIOLATING_EXAMPLES if e["expected_layer"] == "AST"],
)
def test_dry_run_ast_violations_still_caught(example, registry):
    result = run_analysis(
        code=example["code"],
        registry=registry,
        requested_artefacts=example.get("artefacts", []),
        dry_run=True,
    )
    assert not result.success, f"{example['id']} should be caught even in dry_run"
