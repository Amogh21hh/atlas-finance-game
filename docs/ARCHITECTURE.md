# ARCHITECTURE

## Design principles

1. **Engine / UI separation.** Nothing in `core_engine/` imports Streamlit or any UI library. The engine is a plain-Python library you can drive from a script, a notebook, a backtester, or an API. The Streamlit app in `ui_layer/app.py` is just one consumer.
2. **JSON as mathematical contract.** All thresholds, mechanics, shock probabilities, and baseline financials live in `data_matrices/*.json`. The engine reads them at `new_game()` time. Re-calibrating the simulator does not require changing Python.
3. **Single source of truth.** `GameState` is a dataclass; mutating it is the only side effect. History is appended each quarter. Everything else is a pure function of state.
4. **Double-entry honesty.** Every action and every shock posts to specific balance-sheet line items. The engine includes a `balanced_within()` check that you can use in tests.

## Module-level data flow

| Module | Reads | Writes |
|---|---|---|
| `state_machine.py` | `data_matrices/baseline_financials.json` + `covenant_thresholds.json` | `GameState`, `BalanceSheet`, `IncomeStatement`, `CashFlow` |
| `action_handler.py` | `data_matrices/action_costs.json` | aggregated delta dict (BS line items + signal premium) |
| `shock_generator.py` | `data_matrices/shock_matrix.json` | sampled shock list (re-weighted by macro stress + contagion tags) |
| `risk_models.py` | `GameState` | Altman Z, Merton DD, lender posterior, covenant report |
| `financial_engine.py` | All of the above | `GameState` mutation, quarter report dict |

## advance_quarter() — execution order

```
                    ┌─────────────────────────────────────────────────────┐
   1. Base P&L  ──▶ │  revenue = last_rev * (1 + g);  COGS, SG&A, R&D...  │
                    └─────────────────────────────────────────────────────┘
                                       │
   2. Player    ──▶ apply_actions(state, bundle)
      Actions       │ Each ACT_* dispatcher returns a delta dict.
                    │ Effects on P&L (cogs uplift, one-offs) and on BS (cash, AR, etc.)
                    ▼
   3. P&L hit   ──▶ _apply_action_deltas(state, pl, agg)
                                       │
                                       ▼
   4. Shocks    ──▶ sample_quarter_shocks(state)
                    │ Hazard = base_prob × macro_stress_index × contagion_uplift
                    ▼
   5. Shock     ──▶ _apply_shocks_to_pl(state, pl, shocks, fx_dampener, contagion_dampener)
      effects       │ Modifies P&L line items; collects BS deltas, tax rate adds,
                    │ spread additions, rating notch deltas
                    ▼
   6. Posting   ──▶ _post_to_balance_sheet(state, pl, action_agg, shock_bs, extra_tax)
                    │ Recomputes AR/INV/AP from DSO/DIO/DPO targets
                    │ Posts: cash, PPE (+capex -DA), debt, equity (RE += NI)
                    ▼
   7. Risk +    ──▶ _process_covenants_and_rating(state, signal, notch, shock_spread)
      Rating        │ Merton DD → update Bayesian Beta(α,β) → spread_bps
                    │ Blend prior spread with new fair value; add shock-driven adds.
                    │ Map to rating bucket; apply shock notch (capped ±1/Q)
                    │ Check 4 covenants. Penalties only after cure_grace_quarters.
                    ▼
   8. History   ──▶ append P&L, CF, BS snapshot. Compute final Z and DD.
                    ▼
   9. Game-state check: cash≤0, Z<floor, DD<floor, streak≥4, rating==D, or victory.
```

## State sticking points (why the engine is stable)

- **Spread blending.** Each quarter the new spread is `0.55 * prev + 0.45 * Bayesian_spread + 0.5 * shock_add`. This prevents a single bad observation from blowing up the rating.
- **Sticky Bayesian prior.** `pseudo_trials = 3` makes one stressed quarter only mildly nudge the Beta posterior — recovery is possible.
- **Capped notch deltas.** Shock-induced rating notches are clamped to ±1 per quarter so the rating can never fall faster than the spread justifies.
- **Cure grace.** Covenant penalties only fire on the *second* consecutive breach of a given covenant (the first one is the cure quarter). Mirrors typical UK leveraged-loan documentation.
- **Covenant holiday at start.** Game opens with a one-quarter holiday — reflecting the narrative that the prior breach was waived by lenders ahead of the CRO appointment.

## Extension points

- **More shocks.** Append to `shock_matrix.json`. No code change.
- **More actions.** Add a JSON entry + a handler function in `action_handler.py`, register it in `_HANDLERS`. UI sliders auto-discover via `_load_actions()` if you generalise the sidebar loop.
- **Multi-issuer simulation.** Pass a list of `GameState` objects to a higher-level scheduler and add a clearing function across them (this is the Eisenberg-Noe direction).
- **Scenario replay.** Every quarter's seed is set; you can save `(seed, action_log)` and replay deterministically.
