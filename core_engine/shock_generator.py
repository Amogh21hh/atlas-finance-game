"""Stochastic shock sampler with sovereign-contagion re-weighting.

Each quarter we sample 0-2 shocks. Base probabilities live in shock_matrix.json;
they are re-weighted by:

  * macro_stress_index   - derived from current rating and undrawn RCF
  * contagion_multiplier - when prior shocks tagged a country, related shocks
                            in the same country get a probability uplift.
"""
from __future__ import annotations

import json
import os
import random
from typing import Any, Dict, List, Tuple

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data_matrices")


def load_shock_bank() -> List[Dict[str, Any]]:
    with open(os.path.join(DATA_DIR, "shock_matrix.json"), "r", encoding="utf-8") as fh:
        return json.load(fh)["shocks"]


def _macro_stress_index(state) -> float:
    """0.0 (calm) to ~1.5 (very stressed) - multiplies hazard probability."""
    rating_pos = {"AAA": 0, "AA": 1, "A": 2, "BBB": 3, "BB": 4, "B": 5, "CCC": 6, "CC": 7, "C": 8, "D": 9}
    r = rating_pos.get(state.rating, 4)
    liq_ratio = max(0.0, min(1.0, (state.bs.cash + state.undrawn_rcf) / 120.0))
    return 0.6 + 0.10 * r - 0.4 * liq_ratio


def _contagion_uplift(shock: Dict[str, Any], recent_tags: List[str]) -> float:
    if not recent_tags:
        return 1.0
    overlap = len(set(shock.get("tags", [])).intersection(recent_tags))
    if overlap == 0:
        return 1.0
    return 1.0 + 0.55 * overlap


def sample_quarter_shocks(
    state,
    seed: int | None = None,
    max_shocks: int = 2,
) -> List[Dict[str, Any]]:
    rng = random.Random(seed if seed is not None else random.randint(0, 1_000_000_000))
    bank = load_shock_bank()
    recent_tags: List[str] = []
    for past in state.shock_log[-3:]:
        recent_tags.extend(past.get("tags", []))

    stress = _macro_stress_index(state)
    candidates: List[Tuple[Dict[str, Any], float]] = []
    for shock in bank:
        prob = shock["base_probability"] * stress * _contagion_uplift(shock, recent_tags)
        prob = max(0.0, min(0.85, prob))
        candidates.append((shock, prob))

    sampled: List[Dict[str, Any]] = []
    for shock, p in candidates:
        if rng.random() < p:
            sampled.append(shock)
            if len(sampled) >= max_shocks:
                break

    # Guarantee at least one minor event so quarters don't feel empty
    if not sampled:
        light = [s for s in bank if s["category"] in ("fx", "commodity", "policy_positive", "positive_one_off")]
        if light:
            sampled.append(rng.choice(light))
    return sampled
