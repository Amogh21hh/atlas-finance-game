"""End-of-quarter financial engine.

advance_quarter(state, action_bundle, seed)
    1. Build a base-case quarterly P&L from operating assumptions
    2. Apply ACT_* deltas (working capital, asset disposals, refi, raises ...)
    3. Sample 0-2 macro/idio shocks and apply their P&L / BS effects
    4. Post double-entry: tax, depreciation, cash flow, retained earnings
    5. Recompute Altman Z, Merton DD, lender belief, spread, rating, covenants
    6. Append to history; flip game_over / victory flags if thresholds breached
"""
from __future__ import annotations

from typing import Any, Dict, List

from .state_machine import (
    GameState,
    IncomeStatement,
    CashFlow,
    step_rating,
    RATING_LADDER,
)
from .action_handler import ActionBundle, apply_actions
from .risk_models import (
    altman_z_score,
    merton_distance_to_default,
    update_lender_belief,
    spread_to_rating,
    covenant_report,
)
from .shock_generator import sample_quarter_shocks


def _base_quarter_pl(state: GameState) -> IncomeStatement:
    cfg = state.config
    ttm = cfg["ttm_income_statement"]
    op = cfg["quarterly_operating_assumptions"]

    if state.pl_history:
        last_rev = state.pl_history[-1].revenue
    else:
        last_rev = ttm["revenue"] / 4.0

    revenue = last_rev * (1.0 + op["base_revenue_growth_qoq"])
    cogs = revenue * (1.0 - op["base_gross_margin"])
    sga = revenue * op["base_sga_to_revenue"]
    rd = revenue * op["base_rd_to_revenue"]
    da = revenue * op["base_da_to_revenue"]
    other = ttm["other_income"] / 4.0
    avg_debt = state.bs.total_debt
    interest = (avg_debt * state.weighted_avg_cost_of_debt) / 4.0
    interest += (state.rcf_drawn * 0.0275)
    return IncomeStatement(revenue=revenue, cogs=cogs, sga=sga, rd=rd, da=da, other=other, interest=interest)


def _apply_shocks_to_pl(
    state: GameState,
    pl: IncomeStatement,
    shocks: List[Dict[str, Any]],
    fx_dampener: float,
    contagion_dampener: float,
) -> Dict[str, Any]:
    bs_delta = {"cash": 0.0, "ar": 0.0, "inventory": 0.0, "ppe_net": 0.0, "lt_debt": 0.0, "pension": 0.0}
    extra_tax_rate = 0.0
    spread_add = 0.0
    rating_notch_delta = 0
    for s in shocks:
        eff = s.get("effects", {})
        scale = 1.0
        if "fx" in s.get("tags", []) and fx_dampener > 0:
            scale = max(0.0, 1.0 - fx_dampener)
        if "contagion" in s.get("tags", []) and contagion_dampener > 0:
            scale = max(scale * (1.0 - contagion_dampener), 0.0)

        pl.revenue *= (1.0 + eff.get("revenue_growth_qoq_delta", 0.0) * scale)
        pl.revenue *= (1.0 + eff.get("demand_eu_revenue_delta", 0.0) * scale)
        pl.revenue *= (1.0 + eff.get("consumer_demand_delta_revenue", 0.0) * scale)
        pl.revenue *= (1.0 + eff.get("production_disruption_revenue_delta", 0.0) * scale)
        pl.cogs *= (1.0 + eff.get("cogs_inflation_pct", 0.0) * scale)
        pl.sga *= (1.0 + eff.get("sga_inflation_pct", 0.0) * scale)
        pl.one_off -= eff.get("one_off_opex", 0.0) * scale
        bs_delta["cash"] -= eff.get("cash_outflow_one_off", 0.0) * scale
        bs_delta["cash"] += eff.get("cash_inflow_one_off", 0.0) * scale
        bs_delta["pension"] += eff.get("pension_liability_delta", 0.0) * scale
        pl.one_off -= eff.get("advisor_fees_one_off", 0.0) * scale

        ar_w = eff.get("ar_writeoff_pct_of_total_ar", 0.0) * scale
        if ar_w > 0:
            writeoff = state.bs.ar * ar_w
            bs_delta["ar"] -= writeoff
            pl.one_off -= writeoff
        inv_w = eff.get("inventory_writedown_pct", 0.0) * scale
        if inv_w > 0:
            writedown = state.bs.inventory * inv_w
            bs_delta["inventory"] -= writedown
            pl.one_off -= writedown
        inv_b = eff.get("inventory_buildup_required", 0.0) * scale
        if inv_b > 0:
            bs_delta["inventory"] += inv_b
            bs_delta["cash"] -= inv_b
        extra_tax_rate += eff.get("effective_tax_rate_add", 0.0) * scale
        spread_add += eff.get("credit_spread_add_bps", 0.0) * scale
        pl.one_off -= eff.get("translation_loss", 0.0) * scale
        rating_notch_delta += int(eff.get("rating_notches", 0))

    return {
        "bs_delta": bs_delta,
        "extra_tax_rate": extra_tax_rate,
        "rating_notch_delta": rating_notch_delta,
        "spread_add": spread_add,
    }


def _apply_action_deltas(state: GameState, pl: IncomeStatement, agg: Dict[str, float]) -> None:
    pl.revenue *= (1.0 + agg.get("revenue_uplift_pct", 0.0))
    pl.cogs *= (1.0 + agg.get("cogs_uplift", 0.0))
    pl.sga += agg.get("sga_uplift", 0.0)
    pl.one_off += agg.get("one_off_pl", 0.0)
    if state.config.get("_pending_sga_saving", 0.0):
        pl.sga = max(0.0, pl.sga - state.config["_pending_sga_saving"])
        state.config["_pending_sga_saving"] = 0.0
    if agg.get("sga_savings_next_q", 0.0):
        state.config["_pending_sga_saving"] = agg["sga_savings_next_q"]


def _post_to_balance_sheet(
    state: GameState,
    pl: IncomeStatement,
    action_agg: Dict[str, float],
    shock_bs: Dict[str, float],
    extra_tax_rate: float,
) -> CashFlow:
    cfg = state.config
    op = cfg["quarterly_operating_assumptions"]
    tax_rate = min(0.55, max(0.0, op["marginal_tax_rate"] + extra_tax_rate))
    pl.tax = max(0.0, pl.ebt * tax_rate) if pl.ebt > 0 else 0.0
    ni = pl.net_income

    rev_q = pl.revenue
    cogs_q = pl.cogs
    new_ar = rev_q * (op["base_dso_days"] / 90.0)
    new_inventory = cogs_q * (op["base_dio_days"] / 90.0)
    new_ap = cogs_q * (op["base_dpo_days"] / 90.0)

    delta_ar = (new_ar - state.bs.ar) + shock_bs.get("ar", 0.0) + action_agg.get("ar", 0.0)
    delta_inv = (new_inventory - state.bs.inventory) + shock_bs.get("inventory", 0.0) + action_agg.get("inventory", 0.0)
    delta_ap = (new_ap - state.bs.ap) + action_agg.get("ap", 0.0)

    cfo = ni + pl.da - delta_ar - delta_inv + delta_ap
    capex = rev_q * state.capex_to_revenue
    cfi = -capex

    cash_in = (
        cfo
        + cfi
        + action_agg.get("cash", 0.0)
        + shock_bs.get("cash", 0.0)
    )

    state.bs.ar = max(0.0, new_ar + shock_bs.get("ar", 0.0) + action_agg.get("ar", 0.0))
    state.bs.inventory = max(0.0, new_inventory + shock_bs.get("inventory", 0.0) + action_agg.get("inventory", 0.0))
    state.bs.ap = max(0.0, new_ap + action_agg.get("ap", 0.0))
    # PPE: + capex, - D&A, + action delta (negative for disposals)
    state.bs.ppe_net = max(0.0, state.bs.ppe_net + capex - pl.da + action_agg.get("ppe_net", 0.0) + shock_bs.get("ppe_net", 0.0))
    state.bs.cash = max(0.0, state.bs.cash + cash_in)
    state.bs.st_debt = max(0.0, state.bs.st_debt + action_agg.get("st_debt", 0.0))
    state.bs.cpltd = max(0.0, state.bs.cpltd + action_agg.get("cpltd", 0.0))
    state.bs.lt_debt = max(0.0, state.bs.lt_debt + action_agg.get("lt_debt", 0.0))
    state.bs.pension = max(0.0, state.bs.pension + shock_bs.get("pension", 0.0))
    state.bs.share_capital += action_agg.get("share_capital", 0.0)
    state.bs.retained_earnings += ni
    state.rcf_drawn = max(0.0, min(state.rcf_size, state.rcf_drawn + action_agg.get("rcf_drawn", 0.0)))

    return CashFlow(
        operating=cfo,
        investing=cfi,
        financing=action_agg.get("cash", 0.0) + shock_bs.get("cash", 0.0),
    )


def _process_covenants_and_rating(
    state: GameState,
    signal_premium_bps: float,
    rating_notch_delta: int,
    shock_spread_add: float,
) -> List[Dict[str, Any]]:
    merton = merton_distance_to_default(state)
    lender = update_lender_belief(state, merton["pd"], signal_premium_bps=signal_premium_bps)
    # blend prior spread with new fair-value spread for stickiness, then add the
    # current-quarter shock additions on top
    state.spread_bps = 0.55 * state.spread_bps + 0.45 * lender["spread_bps"] + 0.5 * shock_spread_add
    state.spread_bps = max(60.0, min(2400.0, state.spread_bps))

    rating_map = state.config["rating_to_spread_bps"]
    derived = spread_to_rating(state.spread_bps, rating_map)
    # Cap shock-induced notch deltas at +/-1 per quarter for playability/realism
    capped_notch = max(-1, min(1, rating_notch_delta))
    if capped_notch != 0:
        derived = step_rating(derived, capped_notch)
    state.rating = derived

    cov_report = covenant_report(state)
    covenants_cfg = {c["code"]: c for c in state.config["covenants"]["covenants"]}
    breached = [c for c in cov_report if not c["ok"]]
    holiday_remaining = state.config["covenants"]["rcf_facility"].get("covenant_holiday_quarters_remaining", 0)

    if breached:
        state.covenant_breach_streak += 1
        for c in breached:
            streak = state.consecutive_breaches_by_code.get(c["code"], 0) + 1
            state.consecutive_breaches_by_code[c["code"]] = streak
            grace = covenants_cfg[c["code"]].get("cure_grace_quarters", 0)
            if streak > grace and holiday_remaining <= 0:
                state.rating = step_rating(state.rating, c["penalty"]["rating_notches"])
                state.spread_bps += c["penalty"]["spread_bps_add"]
    else:
        state.covenant_breach_streak = 0
        state.consecutive_breaches_by_code = {}

    if holiday_remaining > 0:
        state.config["covenants"]["rcf_facility"]["covenant_holiday_quarters_remaining"] = holiday_remaining - 1
    return cov_report


def _check_game_over(state: GameState, altman: Dict[str, float], merton: Dict[str, float]) -> None:
    conds = state.config["covenants"]["game_over_conditions"]
    reasons = []
    if conds.get("cash_below_zero") and state.bs.cash <= 0:
        reasons.append("Cash exhausted - operational insolvency")
    if altman["z"] < conds.get("altman_z_below", 0.0):
        reasons.append(f"Altman Z' below floor ({altman['z']:.2f} < {conds['altman_z_below']})")
    if merton["dd"] < conds.get("merton_dd_below", -1e9):
        reasons.append(f"Merton DD below floor ({merton['dd']:.2f} < {conds['merton_dd_below']})")
    threshold = conds.get("consecutive_covenant_breaches", 99)
    if state.covenant_breach_streak >= threshold:
        reasons.append(f"Cross-default - {state.covenant_breach_streak} consecutive covenant breaches (limit {threshold})")
    if RATING_LADDER.index(state.rating) >= RATING_LADDER.index(conds.get("rating_at_or_below", "D")):
        reasons.append(f"Rating collapse to {state.rating}")
    if reasons:
        state.game_over = True
        state.game_over_reason = "; ".join(reasons)


def _check_victory(state: GameState) -> None:
    if state.quarter_index + 1 < state.horizon_quarters:
        return
    win = state.config["covenants"]["victory_conditions_quarter_12"]
    bs = state.bs
    ebitda = max(1e-6, state.ttm_ebitda)
    lev = bs.net_debt / ebitda
    altman = altman_z_score(state)
    rating_ok = RATING_LADDER.index(state.rating) <= RATING_LADDER.index(win["rating_at_or_above"])
    if (
        rating_ok
        and lev <= win["leverage_at_or_below"]
        and bs.cash >= win["min_cash"]
        and altman["z"] >= win["altman_z_above"]
    ):
        state.victory = True


def _compute_score(state: GameState, altman: Dict[str, float], merton: Dict[str, float]) -> float:
    bs = state.bs
    ebitda = max(1e-6, state.ttm_ebitda)
    lev = bs.net_debt / ebitda
    liquidity_pts = min(200.0, bs.cash * 1.5)
    leverage_pts = max(0.0, 200.0 - lev * 40.0)
    rating_pts = max(0.0, 200.0 - 22.0 * RATING_LADDER.index(state.rating))
    altman_pts = max(0.0, min(200.0, altman["z"] * 65.0))
    merton_pts = max(0.0, min(200.0, merton["dd"] * 60.0))
    return liquidity_pts + leverage_pts + rating_pts + altman_pts + merton_pts


def advance_quarter(state: GameState, bundle: ActionBundle, seed: int | None = None) -> Dict[str, Any]:
    """Advance the simulation by one quarter. Mutates state in place. Returns a report dict."""
    if state.game_over or state.victory:
        return {"status": "halted", "reason": state.game_over_reason or "victory"}

    opening_cash = state.bs.cash

    pl = _base_quarter_pl(state)
    action_agg = apply_actions(state, bundle)
    _apply_action_deltas(state, pl, action_agg)

    shocks = sample_quarter_shocks(state, seed=seed)
    state.shock_log.extend([{"q": state.quarter_index + 1, **s} for s in shocks])

    shock_result = _apply_shocks_to_pl(
        state, pl, shocks,
        action_agg.get("fx_dampener", 0.0),
        action_agg.get("contagion_dampener", 0.0),
    )

    cf = _post_to_balance_sheet(state, pl, action_agg, shock_result["bs_delta"], shock_result["extra_tax_rate"])

    cov_report = _process_covenants_and_rating(
        state,
        action_agg.get("signal_premium_bps", 0.0),
        shock_result["rating_notch_delta"],
        shock_result.get("spread_add", 0.0),
    )

    state.pl_history.append(pl)
    state.cf_history.append(cf)
    state.bs_history.append({
        "quarter": state.quarter_label,
        "cash": state.bs.cash,
        "ar": state.bs.ar,
        "inventory": state.bs.inventory,
        "ppe_net": state.bs.ppe_net,
        "st_debt": state.bs.st_debt,
        "lt_debt": state.bs.lt_debt,
        "equity": state.bs.total_equity,
        "rating": state.rating,
        "spread_bps": state.spread_bps,
    })

    altman = altman_z_score(state)
    merton = merton_distance_to_default(state)
    _check_game_over(state, altman, merton)
    _check_victory(state)
    state.score = _compute_score(state, altman, merton)

    state.narrative_log.append(
        f"[{state.quarter_label}] Revenue GBP{pl.revenue:.1f}m | EBITDA GBP{pl.ebitda:.1f}m | "
        f"Cash GBP{state.bs.cash:.1f}m | Rating {state.rating} ({state.spread_bps:.0f}bps) | "
        f"Z'={altman['z']:.2f} | DD={merton['dd']:.2f}"
    )

    state.quarter_index += 1
    if state.quarter_index >= state.horizon_quarters and not state.game_over:
        if not state.victory:
            state.narrative_log.append(
                f"Horizon reached. Final score {state.score:.0f}/1000. Victory conditions not fully met."
            )

    return {
        "status": "ok",
        "pl": pl,
        "cf": cf,
        "altman": altman,
        "merton": merton,
        "covenants": cov_report,
        "shocks": shocks,
        "actions": action_agg,
        "opening_cash": opening_cash,
        "closing_cash": state.bs.cash,
    }
