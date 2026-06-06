from __future__ import annotations

import numpy as np
import pandas as pd

RNG = np.random.default_rng(42)


def make_returns_series(n: int = 1000) -> pd.Series:
    vol = 0.01 + 0.005 * np.abs(RNG.standard_normal(n)).cumsum() / n
    returns = RNG.standard_normal(n) * vol
    dates = pd.date_range("2021-01-01", periods=n, freq="B")
    return pd.Series(returns, index=dates, name="returns")


def make_position_history(n_dates: int = 500, n_assets: int = 50) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    raw = rng.dirichlet(np.ones(n_assets), size=n_dates)
    dates = pd.date_range("2021-01-01", periods=n_dates, freq="B")
    cols = [f"ASSET_{i:03d}" for i in range(n_assets)]
    return pd.DataFrame(raw, index=dates, columns=cols)


def make_factor_exposures(n_dates: int = 500, n_factors: int = 5) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    data = rng.standard_normal((n_dates, n_factors))
    dates = pd.date_range("2021-01-01", periods=n_dates, freq="B")
    cols = [f"FACTOR_{i+1}" for i in range(n_factors)]
    return pd.DataFrame(data, index=dates, columns=cols)


def make_external_benchmark(n: int = 1000) -> pd.Series:
    rng = np.random.default_rng(99)
    returns = rng.standard_normal(n) * 0.008
    dates = pd.date_range("2021-01-01", periods=n, freq="B")
    return pd.Series(returns, index=dates, name="benchmark_returns")


def make_universe_file() -> pd.DataFrame:
    rng = np.random.default_rng(42)
    n = 100
    isins = [f"US{rng.integers(1000000000, 9999999999):010d}" for _ in range(n)]
    return pd.DataFrame({
        "isin": isins,
        "market_cap": rng.lognormal(20, 2, n),
        "pe_ratio": rng.lognormal(3, 0.5, n),
        "sector": rng.choice(["Tech", "Finance", "Health", "Energy", "Consumer"], n),
    })
