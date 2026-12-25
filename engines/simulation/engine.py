"""Engine #12 — Prediction and Simulation Engine.

Runs reproducible seeded Monte Carlo parameter simulations returning percentiles,
uncertainty bands, and assumptions (never fabricating scientific measurements).
"""

from __future__ import annotations

import math
import random
import statistics
from typing import Any


class PredictionSimulationEngine:
    """Deterministic seeded Monte Carlo simulator for scenario analysis."""

    def monte_carlo(
        self,
        *,
        scenario_name: str,
        base_value: float,
        drift_mean: float = 0.0,
        volatility: float = 0.1,
        steps: int = 12,
        trials: int = 500,
        seed: int = 42,
    ) -> dict[str, Any]:
        steps = min(max(steps, 1), 120)
        trials = min(max(trials, 20), 5000)
        rng = random.Random(seed)  # noqa: S311 — non-cryptographic reproducible simulation

        finals: list[float] = []
        for _ in range(trials):
            val = base_value
            for _ in range(steps):
                shock = rng.gauss(drift_mean, max(volatility, 0.0))
                val *= max(0.0, 1.0 + shock)
            finals.append(val)

        finals.sort()

        def pct(p: float) -> float:
            idx = min(len(finals) - 1, max(0, int(math.floor(p * (len(finals) - 1)))))
            return round(finals[idx], 4)

        return {
            "scenario_name": scenario_name,
            "seed": seed,
            "trials": trials,
            "steps": steps,
            "assumptions": {
                "base_value": base_value,
                "drift_mean_per_step": drift_mean,
                "volatility_per_step": volatility,
                "distribution": "gaussian_multiplicative_step",
            },
            "summary": {
                "mean": round(statistics.fmean(finals), 4),
                "median": pct(0.5),
                "p10": pct(0.1),
                "p90": pct(0.9),
                "min": round(finals[0], 4),
                "max": round(finals[-1], 4),
                "prob_above_base": round(sum(1 for x in finals if x > base_value) / trials, 4),
            },
            "epistemic_note": "Simulated projection under stated assumptions; NOT an empirical observation.",
        }
