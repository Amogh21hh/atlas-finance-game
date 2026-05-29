# ATLAS Engine — Interactive Financial Survival Engine

> **Adversarial Turnaround under Liquidity And Sovereign-stress.**
> A 12-quarter, gamified corporate-distress simulator. You play the Chief Restructuring Officer of *Albion Industrial PLC* — a UK mid-cap industrial firm at BB / Negative Outlook with one covenant breach already on the tape.

This is not a stock tracker, not a textbook DCF, and not a budget app. It is an interactive decision engine that fuses three pieces of corporate-finance theory that rarely sit on the same canvas:

1. **Merton structural credit risk** — the canonical distance-to-default model from option pricing theory, used here to price the firm's own default probability quarter-by-quarter.
2. **Altman Z'' bankruptcy prediction** — applied each quarter as an independent insolvency thermometer.
3. **Bayesian lender belief updating** — lenders hold a Beta(α, β) prior on the firm's default probability and update it adversarially based on (a) the realised PD from the Merton model and (b) signals derived from the player's actions (RCF utilisation, factoring intensity, dividend behaviour).

Layered on top is an **Eisenberg-Noe-style supply-chain contagion module** — when sovereign or supplier shocks occur, the probability of follow-on shocks in linked countries is re-weighted upward, so distress propagates non-linearly through the network.

---

## What you actually do

Each quarter the engine presents you with a P&L draft, a fresh balance sheet, a covenant-headroom report, and a stochastic shock bank of 20 macro/idiosyncratic events. You allocate effort across ten asymmetric strategic actions:

- Factor accounts receivable (instant liquidity, lender signal)
- Aggressive inventory drawdown (cash now, write-down risk later)
- Extend payables (DPO stretch — supplier breakage risk)
- Divest non-core PPE (cash now, revenue loss later)
- Refinance short-term debt into term loan (covenant holiday at a spread premium)
- Rights issue (dilutive but balance-sheet healing)
- SGA cost programme (severance one-off, savings T+1)
- Layer on FX forwards (premium cost, shock dampening)
- Onboard alternative suppliers (one-off setup cost, contagion dampening)
- Draw the revolving credit facility (instant cash, RCF utilisation signal)

Hit **End Quarter** and the engine:

1. Builds a base-case quarterly P&L from operating assumptions
2. Applies your action deltas with full double-entry posting
3. Samples 0–2 stochastic shocks (probability re-weighted by contagion state)
4. Posts taxes, depreciation, cash flow, and retained earnings
5. Recomputes Altman Z, Merton DD, Bayesian spread, and rating
6. Tests covenants (LEV ≤ 4.5x, ICR ≥ 2.5x, LIQ ≥ £35m, CR ≥ 1.1x)
7. Updates the dashboard — cash burn chart, risk frontier, covenant gauges

You either reach Q12 with the firm intact (rating ≥ BB, leverage ≤ 3.8x, cash ≥ £60m, Z ≥ 2.40) — or trip a game-over trigger: cash exhaustion, Z' < 1.10, DD < 0.60, four consecutive covenant breaches, or a rating collapse to D.

---

## System architecture

```
                        ┌──────────────────────────────────────────┐
                        │           ui_layer/app.py                │
                        │   (Streamlit dashboard + Plotly charts)  │
                        └──────────────────────────────────────────┘
                                          │  player actions (sliders)
                                          ▼
                        ┌──────────────────────────────────────────┐
                        │         core_engine/state_machine        │
                        │      ── GameState single source of truth │
                        └──────────────────────────────────────────┘
                                          │  advance_quarter(state, bundle)
                                          ▼
   ┌──────────────────┐   ┌──────────────────────┐   ┌─────────────────────────┐
   │ action_handler   │──▶│  financial_engine    │◀──│   shock_generator       │
   │ (ACT_* → deltas) │   │ (P&L, BS, CF posting)│   │ (sampled w/ contagion)  │
   └──────────────────┘   └──────────────────────┘   └─────────────────────────┘
                                          │  state mutation
                                          ▼
                        ┌──────────────────────────────────────────┐
                        │            risk_models.py                │
                        │   Altman Z'' · Merton DD · Bayesian      │
                        │   lender belief · covenant_report        │
                        └──────────────────────────────────────────┘
                                          │
                                          ▼
                        ┌──────────────────────────────────────────┐
                        │    Histories → Plotly charts → UI        │
                        └──────────────────────────────────────────┘
```

Every JSON file in `data_matrices/` is the **mathematical contract** of the simulator. Tweaking a probability in `shock_matrix.json` or a covenant threshold in `covenant_thresholds.json` changes game behaviour with zero code change — the engine reads them at every `new_game()` call.

---

## Repository layout

```
Project_Alpha_Financial_Simulation_Engine/
├── core_engine/                # Pure-Python engine (no Streamlit imports)
│   ├── state_machine.py        # GameState, BalanceSheet, IS, CashFlow dataclasses
│   ├── financial_engine.py     # advance_quarter — the heart of the simulation
│   ├── risk_models.py          # Altman Z, Merton DD, Bayesian update, covenants
│   ├── shock_generator.py      # Stochastic sampler with contagion re-weighting
│   └── action_handler.py       # ACT_* dispatchers producing BS/PL deltas
├── data_matrices/              # Mathematical contract (JSON)
│   ├── baseline_financials.json
│   ├── covenant_thresholds.json
│   ├── shock_matrix.json       # 20 macro/idio shocks
│   └── action_costs.json       # 10 strategic actions with mechanics
├── ui_layer/
│   └── app.py                  # Streamlit dashboard
├── docs/
│   ├── ARCHITECTURE.md         # System design + data flow
│   ├── MATHEMATICAL_FRAMEWORK.md
│   └── BUSINESS_CASE.md        # Why this proves real finance + analytics chops
├── README.md                   # This file
├── DEPLOY.md                   # Exact commands to push to GitHub
├── requirements.txt
├── .gitignore
└── run.sh                      # one-line launcher
```

---

## Mathematical framework (summary)

**Altman Z'' (private/industrial variant):**
$$Z'' = 6.56 \cdot \frac{WC}{TA} + 3.26 \cdot \frac{RE}{TA} + 6.72 \cdot \frac{EBIT}{TA} + 1.05 \cdot \frac{E}{TL}$$

**Merton distance-to-default:**
$$DD = \frac{\ln(V/D) + (r - \tfrac{1}{2}\sigma^2)T}{\sigma \sqrt{T}}, \qquad PD = \Phi(-DD)$$

We use book asset value as proxy for $V$, total debt for $D$, $T = 1$ year, and infer asset volatility as $\sigma = 0.18 + \text{spread}/10\,000$ — so spread widening feeds back into volatility, replicating the empirical co-movement of credit risk and equity risk.

**Bayesian lender update** — for each quarter, given an observed Merton-implied PD, treat it as $k = \text{pseudo\_trials} \cdot \widehat{PD}$ defaults out of $n = 3$ pseudo-trials, and update the lender's Beta(α, β) prior. The posterior expected PD drives the new spread:
$$\text{spread}_{\text{bps}} = 60 + 22{,}000 \cdot \mathbb{E}[\widehat{PD}] + \text{signal premium}$$

The signal premium captures actions the lender reads as risky — high RCF utilisation, large factoring volume, dividend continuation while in breach.

Full derivations and calibration choices are in `docs/MATHEMATICAL_FRAMEWORK.md`.

---

## Running it locally

```bash
# inside the project root
pip install -r requirements.txt
streamlit run ui_layer/app.py
```

The dashboard opens at `http://localhost:8501`. Use the sidebar **CRO Control Panel** to allocate restructuring actions, then click **End Quarter** to fire the engine.

---

## License

MIT. Use it, fork it, recalibrate it. PRs that add new shock categories (climate, AI labour displacement, FX-pegged emerging market crises) are particularly welcome.
