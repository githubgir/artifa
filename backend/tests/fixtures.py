from __future__ import annotations

import pytest

from app.models import Provenance
from app.registry import ArtefactRegistry
from app.seed import (
    make_external_benchmark,
    make_factor_exposures,
    make_position_history,
    make_returns_series,
    make_universe_file,
)

__all__ = [
    "registry",
    "empty_registry",
    "make_returns_series",
    "make_position_history",
    "make_factor_exposures",
    "make_external_benchmark",
    "make_universe_file",
]


@pytest.fixture
def registry() -> ArtefactRegistry:
    reg = ArtefactRegistry()
    reg.register("daily_returns", make_returns_series(), "Daily return series.", provenance=Provenance.ENGINE)
    reg.register("position_history", make_position_history(), "Daily weight matrix.", provenance=Provenance.ENGINE)
    reg.register("factor_exposures", make_factor_exposures(), "Factor loading matrix.", provenance=Provenance.ENGINE)
    reg.register("external_benchmark", make_external_benchmark(), "Benchmark return series.", provenance=Provenance.ENGINE)
    return reg


@pytest.fixture
def empty_registry() -> ArtefactRegistry:
    return ArtefactRegistry()
