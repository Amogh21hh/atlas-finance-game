"""Translate the player's strategic choices into double-entry deltas.

Each ACT_* in action_costs.json is dispatched to a dedicated handler. Every
handler returns a JournalEntry-like dict containing balance-sheet deltas,
income-statement effects (one-offs / opex impact), and a 'signal_premium_bps'
the lender will detect when re-pricing credit.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List

from .state_machine import GameState

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data_matrices")


def _load_actions() -> List[Dict[str, Any]]:
    with open(os.path.join(DATA_DIR, "action_costs.json"), "r", encoding="utf-8") as fh:
        return json.load(fh)["actions"]


@dataclass
class ActionBundle:
    """Map of action_code -> chosen parameter value for the current quarter."""
    choices: Dict[str, float] = field(default_factory=dict)

    def set(self, code: str, value: float) -> "ActionBundle":
        self.choices[code] = value
        return self

    def get(self, code: str, default: float = 0.0) -> float:
        return self.choices.get(code, default)


def _zero_delta() -> Dict[str, float]:
    return {
        "cash": 0.0, "ar": 0.0, "inventory": 0.0, "ppe_net": 0.0,
        "ap": 0.0, "st_debt": 0.0, "cpltd": 0.0, "lt_debt": 0.0,
        "share_capital": 0.0, "retained_earnings": 0.0,
        "rcf_drawn": 0.0,
        "one_off_pl": 0.0, "sga_uplift": 0.0, "cogs_uplift": 0.0,
        "revenue_uplift_pct": 0.0,
        "signal_premium_bps": 0.0,
        "covenant_holiday_quarters": 0,
        "fx_dampener": 0.0,
        "contagion_dampener": 0.0,
        "sga_savings_next_q": 0.0,
    }


def _factor_ar(state: GameState, pct: float, spec: Dict[str, Any]) -> Dict[str, float]:
    d = _zero_delta()
    pct = max(0.0, min(spec["parameter"]["max"], pct))
    factored_amt = state.bs.ar * pct
    mech = spec["mechanics"]
    cash_in = factored_amt * mech["cash_in_pct_of_factored"]
    fee = factored_amt * mech["sga_fee_pct_of_factored"]
    d["cash"] += cash_in - fee
    d["ar"] -= factored_amt
    d["one_off_pl"] -= fee
    d["signal_premium_bps"] += (pct / 0.10) * mech["lender_signal_delta_bps_per_10pct"]
    return d


def _inventory_draw(state: GameState, days: float, spec: Dict[str, Any]) -> Dict[str, float]:
    d = _zero_delta()
    days = max(0, min(spec["parameter"]["max"], int(days)))
    mech = spec["mechanics"]
    cash_released = days * mech["cash_release_per_day_gbp_m"]
    inv_reduction = min(state.bs.inventory * 0.9, cash_released)
    writedown = state.bs.inventory * (days / 10.0) * mech["writedown_risk_pct_per_10_days"]
    d["cash"] += inv_reduction
    d["inventory"] -= (inv_reduction + writedown)
    d["one_off_pl"] -= writedown
    d["revenue_uplift_pct"] -= (days / 5.0) * mech["revenue_risk_pct_per_5_days"]
    return d


def _extend_dpo(state: GameState, days: float, spec: Dict[str, Any]) -> Dict[str, float]:
    d = _zero_delta()
    days = max(0, min(spec["parameter"]["max"], int(days)))
    mech = spec["mechanics"]
    retained = days * mech["cash_retain_per_day_gbp_m"]
    d["cash"] += retained
    d["ap"] += retained
    d["cogs_uplift"] += days * mech["cogs_inflation_next_quarter_pct_per_day"]
    return d


def _sell_asset(state: GameState, pct: float, spec: Dict[str, Any]) -> Dict[str, float]:
    d = _zero_delta()
    pct = max(0.0, min(spec["parameter"]["max"], pct))
    mech = spec["mechanics"]
    book = state.bs.ppe_net * pct
    proceeds = book * mech["cash_in_pct_of_book_value"]
    loss = book + mech["one_off_gain_loss_pct_book"] * book - proceeds
    d["cash"] += proceeds
    d["ppe_net"] -= book
    d["one_off_pl"] -= loss
    d["revenue_uplift_pct"] -= (pct / 0.05) * mech["revenue_loss_pct_per_5pct_ppe"]
    return d


def _debt_restructure(state: GameState, pct: float, spec: Dict[str, Any]) -> Dict[str, float]:
    d = _zero_delta()
    pct = max(0.0, min(spec["parameter"]["max"], pct))
    if pct <= 0:
        return d
    mech = spec["mechanics"]
    refi_amt = state.bs.st_debt * pct
    fee = refi_amt * mech["advisory_fee_pct_of_refinanced"]
    d["st_debt"] -= refi_amt
    d["lt_debt"] += refi_amt
    d["cash"] -= fee
    d["one_off_pl"] -= fee
    d["signal_premium_bps"] += mech["spread_premium_bps_above_market"] * (refi_amt / max(1.0, state.bs.total_debt))
    d["covenant_holiday_quarters"] += int(mech["covenant_holiday_quarters"])
    return d


def _equity_raise(state: GameState, gross: float, spec: Dict[str, Any]) -> Dict[str, float]:
    d = _zero_delta()
    gross = max(0.0, min(spec["parameter"]["max"], gross))
    if gross <= 0:
        return d
    mech = spec["mechanics"]
    discount = mech["discount_to_market_pct_base"] + (gross / 50.0) * mech["discount_increase_per_50m_size"]
    net = gross * (1 - discount) * (1 - mech["underwriting_fee_pct"])
    d["cash"] += net
    d["share_capital"] += net
    if gross >= mech["rating_uplift_threshold_gbp_m"]:
        d["signal_premium_bps"] -= 35  # market reads it as deleveraging
    return d


def _opex_cut(state: GameState, pct: float, spec: Dict[str, Any]) -> Dict[str, float]:
    d = _zero_delta()
    pct = max(0.0, min(spec["parameter"]["max"], pct))
    if pct <= 0:
        return d
    mech = spec["mechanics"]
    base = state.config.get("ttm_income_statement", {})
    annual_sga = base.get("sga", 118.0)
    quarterly_saving = (annual_sga * pct) / 4.0
    severance = quarterly_saving * mech["one_off_severance_cost_pct_of_savings"] * 4.0
    d["cash"] -= severance
    d["one_off_pl"] -= severance
    d["sga_savings_next_q"] += quarterly_saving
    d["revenue_uplift_pct"] -= (pct / 0.10) * mech["revenue_risk_pct_per_10pct_cut"]
    return d


def _hedge_fx(state: GameState, ratio: float, spec: Dict[str, Any]) -> Dict[str, float]:
    d = _zero_delta()
    ratio = max(0.0, min(1.0, ratio))
    if ratio <= 0:
        return d
    mech = spec["mechanics"]
    base = state.config.get("ttm_income_statement", {})
    quarterly_rev = base.get("revenue", 820.0) / 4.0
    premium = quarterly_rev * ratio * mech["premium_cost_pct_of_revenue_hedged"]
    d["cash"] -= premium
    d["sga_uplift"] += premium
    d["fx_dampener"] += mech["fx_shock_dampener"] * ratio
    return d


def _supplier_diversify(state: GameState, pct: float, spec: Dict[str, Any]) -> Dict[str, float]:
    d = _zero_delta()
    pct = max(0.0, min(spec["parameter"]["max"], pct))
    if pct <= 0:
        return d
    mech = spec["mechanics"]
    setup_cost = (pct / 0.10) * mech["one_off_setup_cost_per_10pct"]
    d["cash"] -= setup_cost
    d["one_off_pl"] -= setup_cost
    d["cogs_uplift"] += (pct / 0.10) * mech["cogs_uplift_pct_per_10pct"]
    d["contagion_dampener"] += (pct / 0.10) * mech["contagion_dampener_per_10pct"]
    return d


def _draw_rcf(state: GameState, amount: float, spec: Dict[str, Any]) -> Dict[str, float]:
    d = _zero_delta()
    amount = max(0.0, min(state.undrawn_rcf, amount))
    if amount <= 0:
        return d
    d["cash"] += amount
    d["rcf_drawn"] += amount
    d["st_debt"] += amount
    d["signal_premium_bps"] += 0.10 * (amount / max(1.0, state.rcf_size)) * 100.0
    return d


_HANDLERS = {
    "ACT_FACTOR_AR": _factor_ar,
    "ACT_INVENTORY_DRAW": _inventory_draw,
    "ACT_EXTEND_DPO": _extend_dpo,
    "ACT_SELL_ASSET": _sell_asset,
    "ACT_DEBT_RESTRUCTURE": _debt_restructure,
    "ACT_EQUITY_RAISE": _equity_raise,
    "ACT_OPEX_CUT": _opex_cut,
    "ACT_HEDGE_FX": _hedge_fx,
    "ACT_SUPPLIER_DIVERSIFY": _supplier_diversify,
    "ACT_DRAW_RCF": _draw_rcf,
}


def apply_actions(state: GameState, bundle: ActionBundle) -> Dict[str, float]:
    """Aggregate all actions into a single delta dict, applied during quarter advance."""
    specs = {a["code"]: a for a in _load_actions()}
    agg = _zero_delta()
    for code, spec in specs.items():
        param = bundle.get(code, 0.0)
        if param == 0.0:
            continue
        handler = _HANDLERS.get(code)
        if handler is None:
            continue
        delta = handler(state, param, spec)
        for k, v in delta.items():
            agg[k] = agg.get(k, 0.0) + v
        state.action_log.append({
            "quarter": state.quarter_index + 1,
            "code": code,
            "param": param,
        })
    return agg
