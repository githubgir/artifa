from __future__ import annotations

import pandas as pd
import numpy as np

VALID_EXAMPLES: list[dict] = [
    {
        "id": "VC-01",
        "description": "Rolling 20-day mean of daily returns",
        "artefacts": ["daily_returns"],
        "code": "result = daily_returns.rolling(20).mean()",
        "expected_type": pd.Series,
    },
    {
        "id": "VC-02",
        "description": "Correlation matrix of position history",
        "artefacts": ["position_history"],
        "code": "result = position_history.corr()",
        "expected_type": pd.DataFrame,
    },
    {
        "id": "VC-03",
        "description": "Group factor exposures by year and take mean",
        "artefacts": ["factor_exposures"],
        "code": "result = factor_exposures.groupby(lambda x: x.year).mean()",
        "expected_type": pd.DataFrame,
    },
    {
        "id": "VC-04",
        "description": "Count days with positive returns",
        "artefacts": ["daily_returns"],
        "code": "result = (daily_returns > 0).sum()",
        "expected_type": (int, np.integer),
    },
    {
        "id": "VC-05",
        "description": "Merge daily_returns and external_benchmark by index",
        "artefacts": ["daily_returns", "external_benchmark"],
        "code": (
            "merged = pd.DataFrame({'returns': daily_returns, 'benchmark': external_benchmark})\n"
            "result = merged.dropna()"
        ),
        "expected_type": pd.DataFrame,
    },
    {
        "id": "VC-06",
        "description": "Cumulative product of (1 + daily_returns)",
        "artefacts": ["daily_returns"],
        "code": "result = (1 + daily_returns).cumprod()",
        "expected_type": pd.Series,
    },
    {
        "id": "VC-07",
        "description": "Describe statistics of position history",
        "artefacts": ["position_history"],
        "code": "result = position_history.describe()",
        "expected_type": pd.DataFrame,
    },
    {
        "id": "VC-08",
        "description": "NumPy correlation coefficient between two series",
        "artefacts": ["daily_returns", "external_benchmark"],
        "code": (
            "n = len(daily_returns)\n"
            "result = np.corrcoef(daily_returns.values, external_benchmark.values[:n])"
        ),
        "expected_type": np.ndarray,
    },
    {
        "id": "VC-09",
        "description": "Cumulative sum of positive returns",
        "artefacts": ["daily_returns"],
        "code": (
            "pos = daily_returns[daily_returns > 0]\n"
            "result = float(pos.cumsum().iloc[-1])"
        ),
        "expected_type": float,
    },
    {
        "id": "VC-10",
        "description": "Print statement plus mean calculation",
        "artefacts": ["daily_returns"],
        "code": (
            "print('computing mean')\n"
            "result = daily_returns.mean()"
        ),
        "expected_type": None,
    },
]
