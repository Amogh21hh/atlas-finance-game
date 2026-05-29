"""State machine for the 12-quarter survival simulation.

The GameState is the single source of truth — every other module reads from
and writes to one of these objects. We keep it as a plain dataclass so it is
trivially serialisable (st.session_state in Streamlit, or json.dump for replay).
"""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data_matrices")
RATING_LADDER = ["AAA", "AA", "A", "BBB", "BB", "B", "CCC", "CC", "C", "D"]


def _load_json(name: str) -> Dict[str, Any]:
    with open(os.path.join(DATA_DIR, name), "r", encoding="utf-8") as fh:
        return json.load(fh)


@dataclass
class BalanceSheet:
    cash: float
    ar: float
    inventory: float
    prepaid: float
    ppe_net: float
    intangibles: float
    dta: float
    ap: float
    accrued: float
    st_debt: float
    cpltd: float
    lt_debt: float
    pension: float
    dtl: float
    share_capital: float
    retained_earnings: float

    @property
    def current_assets(self) -> float:
        return self.cash + self.ar + self.inventory + self.prepaid

    @property
    def current_liabilities(self) -> float:
        return self.ap + self.accrued + self.st_debt + self.cpltd

    @property
    def total_assets(self) -> float:
        return self.current_assets + self.ppe_net + self.intangibles + self.dta

    @property
    def total_debt(self) -> float:
        return self.st_debt + self.cpltd + self.lt_debt

    @property
    def total_liabilities(self) -> float:
        return self.current_liabilities + self.lt_debt + self.pension + self.dtl

    @property
    def total_equity(self) -> float:
        return self.share_capital + self.retained_earnings

    @property
    def net_debt(self) -> float:
        return self.total_debt - self.cash

    def balanced_within(self, tol: float = 0.05) -> bool:
        return abs(self.total_assets - (self.total_liabilities + self.total_equity)) < tol


@dataclass
class IncomeStatement:
    revenue: float = 0.0
    cogs: float = 0.0
    sga: float = 0.0
    rd: float = 0.0
    da: float = 0.0
    other: float = 0.0
    interest: float = 0.0
    tax: float = 0.0
    one_off: float = 0.0

    @property
    def gross_profit(self) -> float:
        return self.revenue - self.cogs

    @property
    def ebitda(self) -> float:
        return self.gross_profit - self.sga - self.rd + self.other

    @property
    def ebit(self) -> float:
        return self.ebitda - self.da

    @property
    def ebt(self) -> float:
        return self.ebit - self.interest + self.one_off

    @property
    def net_income(self) -> float:
        return self.ebt - self.tax


@dataclass
class CashFlow:
    operating: float = 0.0
    investing: float = 0.0
    financing: float = 0.0

    @property
    def net_change(self) -> float:
        return self.operating + self.investing + self.financing


@dataclass
class GameState:
    game_id: str
    quarter_index: int  # 0..11
    horizon_quarters: int
    bs: BalanceSheet
    pl_history: List[IncomeStatement] = field(default_factory=list)
    cf_history: List[CashFlow] = field(default_factory=list)
    bs_history: List[Dict[str, float]] = field(default_factory=list)
    rating: str = "BB"
    spread_bps: float = 360.0
    lender_belief_alpha: float = 1.5  # Beta(alpha,beta) prior on default prob - BB anchor
    lender_belief_beta: float = 100.0
    rcf_drawn: float = 35.0
    rcf_size: float = 120.0
    covenant_breach_streak: int = 0
    consecutive_breaches_by_code: Dict[str, int] = field(default_factory=dict)
    capex_to_revenue: float = 0.058
    weighted_avg_cost_of_debt: float = 0.072
    shock_log: List[Dict[str, Any]] = field(default_factory=list)
    action_log: List[Dict[str, Any]] = field(default_factory=list)
    narrative_log: List[str] = field(default_factory=list)
    game_over: bool = False
    game_over_reason: Optional[str] = None
    victory: bool = False
    score: float = 0.0
    config: Dict[str, Any] = field(default_factory=dict)

    @property
    def undrawn_rcf(self) -> float:
        return max(0.0, self.rcf_size - self.rcf_drawn)

    @property
    def quarter_label(self) -> str:
        year = (self.quarter_index // 4) + 1
        q = (self.quarter_index % 4) + 1
        return f"Q{q}-Y{year}"

    @property
    def ttm_ebitda(self) -> float:
        if not self.pl_history:
            base = self.config.get("ttm_income_statement", {})
            rev = base.get("revenue", 820.0)
            cogs = base.get("cogs", 612.0)
            sga = base.get("sga", 118.0)
            rd = base.get("rd", 24.0)
            return rev - cogs - sga - rd
        last4 = self.pl_history[-4:]
        return sum(pl.ebitda for pl in last4) * (4.0 / len(last4))

    @property
    def ttm_interest(self) -> float:
        if not self.pl_history:
            return self.config.get("ttm_income_statement", {}).get("interest_expense", 31.0)
        last4 = self.pl_history[-4:]
        return sum(pl.interest for pl in last4) * (4.0 / len(last4))

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["ttm_ebitda"] = self.ttm_ebitda
        d["ttm_interest"] = self.ttm_interest
        d["quarter_label"] = self.quarter_label
        return d


def new_game(horizon_quarters: int = 12) -> GameState:
    """Bootstrap a fresh simulation from the JSON baseline."""
    baseline = _load_json("baseline_financials.json")
    covenants = _load_json("covenant_thresholds.json")

    ob = baseline["opening_balance_sheet"]
    bs = BalanceSheet(
        cash=ob["cash_and_equivalents"],
        ar=ob["accounts_receivable"],
        inventory=ob["inventory"],
        prepaid=ob["prepaid_expenses"],
        ppe_net=ob["ppe_net"],
        intangibles=ob["intangibles_and_goodwill"],
        dta=ob["deferred_tax_assets"],
        ap=ob["accounts_payable"],
        accrued=ob["accrued_expenses"],
        st_debt=ob["short_term_debt"],
        cpltd=ob["current_portion_lt_debt"],
        lt_debt=ob["long_term_debt"],
        pension=ob["pension_liability"],
        dtl=ob["deferred_tax_liabilities"],
        share_capital=ob["share_capital"],
        retained_earnings=ob["retained_earnings"],
    )

    config = dict(baseline)
    config["covenants"] = covenants

    op = baseline["quarterly_operating_assumptions"]
    state = GameState(
        game_id=str(uuid.uuid4())[:8],
        quarter_index=0,
        horizon_quarters=horizon_quarters,
        bs=bs,
        rating=op["credit_rating_at_start"],
        spread_bps=op["credit_spread_at_start_bps"],
        capex_to_revenue=op["base_capex_to_revenue"],
        weighted_avg_cost_of_debt=op["weighted_avg_cost_of_debt"],
        rcf_drawn=covenants["rcf_facility"]["drawn_at_start"],
        rcf_size=covenants["rcf_facility"]["size"],
        config=config,
    )
    state.narrative_log.append(
        f"[Q{state.quarter_index + 1}] Mandate begins. Albion Industrial PLC at BB / Negative. "
        f"Net debt £{bs.net_debt:.1f}m, headroom thin on the 4.5x leverage covenant."
    )
    return state


def step_rating(rating: str, notches: int) -> str:
    """Move a rating up (negative notches) or down (positive notches) the ladder."""
    try:
        idx = RATING_LADDER.index(rating)
    except ValueError:
        idx = RATING_LADDER.index("BB")
    new_idx = max(0, min(len(RATING_LADDER) - 1, idx + notches))
    return RATING_LADDER[new_idx]
