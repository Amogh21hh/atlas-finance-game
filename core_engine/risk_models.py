"""Risk models powering the simulation.

Three layers, each with an established academic anchor:

    1. Altman Z'' (private/industrial variant)        — bankruptcy prediction
    2. Merton structural distance-to-default          — credit-risk frontier
    3. Bayesian Beta update of lender default-belief  — adversarial pricing

We also produce a structured covenant report that the engine consumes when
deciding whether to apply breach penalties.
"""
from __future__ import annotations

import math
from typing import Dict, List, Tuple

from .state_machine import GameState, BalanceSheet, RATING_LADDER


# ---------------------------------------------------------------------------
# Altman Z'' for private/industrial firms
#   Z'' = 6.56*X1 + 3.26*X2 + 6.72*X3 + 1.05*X4
#       X1 = working capital / total assets
#       X2 = retained earnings / total assets
#       X3 = EBIT / total assets
#       X4 = book equity / total liabilities
# Thresholds: > 2.6 safe; 1.1 - 2.6 grey; < 1.1 distress.
# ---------------------------------------------------------------------------
def altman_z_score(state: GameState) -> Dict[str, float]:
    bs = state.bs
    ta = max(1e-6, bs.total_assets)
    working_capital = bs.current_assets - bs.current_liabilities
    # use TTM EBIT, fall back to baseline TTM if no history yet
    if state.pl_history:
        last4 = state.pl_history[-4:]
        ttm_ebit = sum(pl.ebit for pl in last4) * (4.0 / len(last4))
    else:
        base = state.config.get("ttm_income_statement", {})
        ttm_ebit = (
            base.get("revenue", 820.0)
            - base.get("cogs", 612.0)
            - base.get("sga", 118.0)
            - base.get("rd", 24.0)
            - base.get("depreciation_amortization", 46.0)
        )
    x1 = working_capital / ta
    x2 = bs.retained_earnings / ta
    x3 = ttm_ebit / ta
    x4 = bs.total_equity / max(1e-6, bs.total_liabilities)
    z = 6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * x4
    if z > 2.6:
        zone = "safe"
    elif z >= 1.1:
        zone = "grey"
    else:
        zone = "distress"
    return {"z": z, "x1": x1, "x2": x2, "x3": x3, "x4": x4, "zone": zone}


# ---------------------------------------------------------------------------
# Merton structural credit risk:
#   d2 = [ln(V/D) + (r - 0.5*sigma^2) * T] / (sigma * sqrt(T))
#   DD  = d2,   PD = N(-DD)
# We use book asset value V = total assets, book debt D = total debt, T = 1y,
# and infer asset vol from a default-vol prior scaled by current rating spread.
# ---------------------------------------------------------------------------
_STD_NORMAL_CONST = 1.0 / math.sqrt(2.0)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x * _STD_NORMAL_CONST))


def merton_distance_to_default(state: GameState, time_horizon_years: float = 1.0) -> Dict[str, float]:
    bs = state.bs
    V = max(1e-6, bs.total_assets)
    D = max(1e-6, bs.total_debt)
    # asset volatility prior: 18% baseline + 10bps of spread bumps it up
    sigma = 0.18 + (state.spread_bps / 10000.0)
    r = state.weighted_avg_cost_of_debt
    if V <= D:
        # Already insolvent on a book basis
        return {"dd": -1.0, "pd": 0.999, "sigma_asset": sigma, "leverage": V / D}
    d1 = (math.log(V / D) + (r + 0.5 * sigma * sigma) * time_horizon_years) / (sigma * math.sqrt(time_horizon_years))
    d2 = d1 - sigma * math.sqrt(time_horizon_years)
    pd = _norm_cdf(-d2)
    return {"dd": d2, "pd": pd, "sigma_asset": sigma, "leverage": D / V}


# ---------------------------------------------------------------------------
# Bayesian lender belief:
#   prior:  Beta(alpha, beta)   →  E[PD] = alpha / (alpha + beta)
#   each quarter we treat the Merton-implied PD as a noisy observation: we
#   take k = round(N * pd_obs) "defaults" out of N pseudo-trials.
# After updating, lenders demand a spread of:
#   spread_bps = 50  + 1.6 * 10000 * E[PD]  + signal_premium_bps
# where signal_premium_bps comes from CRO actions that lenders see as risky
# (RCF maxing, large dividends, large factoring).
# ---------------------------------------------------------------------------
def update_lender_belief(
    state: GameState,
    observed_pd: float,
    pseudo_trials: int = 3,
    signal_premium_bps: float = 0.0,
) -> Dict[str, float]:
    """Update Beta(alpha,beta) prior on default probability, then quote a spread.

    Calibration anchor: BB issuer ~ 1.5% annual PD ~ 360bps spread.
    Therefore spread_bps = 60 + 22,000 * E[PD] + signal_premium_bps.
    Pseudo_trials = 3 keeps the prior sticky (one bad quarter does not blow it up).
    """
    observed_pd = max(0.0, min(0.999, observed_pd))
    defaults = observed_pd * pseudo_trials
    survivals = pseudo_trials - defaults
    state.lender_belief_alpha += defaults
    state.lender_belief_beta += survivals
    e_pd = state.lender_belief_alpha / (state.lender_belief_alpha + state.lender_belief_beta)
    spread = 60.0 + 22000.0 * e_pd + signal_premium_bps
    return {"e_pd": e_pd, "spread_bps": spread}


def bayesian_lender_spread(state: GameState, observed_pd: float, signal_premium_bps: float = 0.0) -> float:
    """Convenience wrapper returning just the spread in basis points."""
    return update_lender_belief(state, observed_pd, signal_premium_bps=signal_premium_bps)["spread_bps"]


def spread_to_rating(spread_bps: float, rating_to_spread: Dict[str, float]) -> str:
    """Reverse-map a spread to the nearest rating bucket using the configured ladder."""
    items: List[Tuple[str, float]] = sorted(rating_to_spread.items(), key=lambda kv: kv[1])
    # pick the highest rating whose threshold spread is still <= spread_bps,
    # i.e. the *worst* rating consistent with this spread
    pick = items[-1][0]
    for rating, s in items:
        if spread_bps <= s:
            pick = rating
            break
    else:
        pick = items[-1][0]
    return pick


# ---------------------------------------------------------------------------
# Covenant assessment
# ---------------------------------------------------------------------------
def covenant_report(state: GameState) -> List[Dict]:
    covenants_cfg = state.config["covenants"]["covenants"]
    bs = state.bs
    ebitda = max(1e-6, state.ttm_ebitda)
    interest = max(1e-6, state.ttm_interest)
    out = []
    for cov in covenants_cfg:
        code = cov["code"]
        if code == "LEV":
            value = bs.net_debt / ebitda
            ok = value <= cov["threshold"]
            headroom = cov["threshold"] - value
        elif code == "ICR":
            value = ebitda / interest
            ok = value >= cov["threshold"]
            headroom = value - cov["threshold"]
        elif code == "LIQ":
            value = bs.cash + state.undrawn_rcf
            ok = value >= cov["threshold"]
            headroom = value - cov["threshold"]
        elif code == "CR":
            value = bs.current_assets / max(1e-6, bs.current_liabilities)
            ok = value >= cov["threshold"]
            headroom = value - cov["threshold"]
        else:
            continue
        out.append({
            "code": code,
            "name": cov["name"],
            "value": value,
            "threshold": cov["threshold"],
            "ok": ok,
            "headroom": headroom,
            "penalty": cov["breach_penalty"],
        })
    return out
