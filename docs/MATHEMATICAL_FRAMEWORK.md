# MATHEMATICAL FRAMEWORK

This document specifies every formula used by the engine and why each calibration was chosen.

## 1. Altman Z'' (private/industrial firms)

We use the Z'' specification because Albion Industrial PLC is privately held data-modelled (no observable market value of equity) and operates in heavy industrial sectors.

$$
Z'' = 6.56 X_1 + 3.26 X_2 + 6.72 X_3 + 1.05 X_4
$$

| Component | Definition |
|---|---|
| $X_1$ | Working capital / total assets |
| $X_2$ | Retained earnings / total assets |
| $X_3$ | EBIT (TTM) / total assets |
| $X_4$ | Book equity / total liabilities |

Zones:

- $Z'' > 2.60$ — safe zone
- $1.10 \le Z'' \le 2.60$ — grey zone
- $Z'' < 1.10$ — distress (game-over floor)

EBIT is computed on a trailing-twelve-month basis from the quarterly P&L history; if fewer than 4 quarters exist, the engine falls back to the TTM in `baseline_financials.json` minus depreciation.

## 2. Merton structural distance-to-default

Following Merton (1974), treat equity as a call option on firm assets. Under the standard Black-Scholes-Merton frame:

$$
DD = \frac{\ln(V/D) + (r - \tfrac{1}{2}\sigma_V^2)T}{\sigma_V \sqrt{T}}, \qquad PD = \Phi(-DD)
$$

| Symbol | Engine mapping | Note |
|---|---|---|
| $V$ | `bs.total_assets` | book asset value proxy |
| $D$ | `bs.total_debt` | short + current portion + long-term |
| $r$ | `weighted_avg_cost_of_debt` | starts at 7.2% |
| $T$ | 1 year | one-year horizon |
| $\sigma_V$ | $0.18 + \text{spread}_{bps}/10\,000$ | rises with credit risk perception |

The $\sigma_V$ specification is deliberately reflexive: as the market widens spreads on Albion, asset volatility ticks up too, accelerating the deterioration. This captures the empirical observation that credit and equity volatility co-move in distress (the Merton link).

If $V \le D$ at any point the firm is treated as book-insolvent and we set $DD = -1$, $PD = 0.999$.

## 3. Bayesian lender belief update

Lenders quote spread as a function of their expected default probability. We model the belief as a Beta prior:

$$
\text{prior:} \quad \pi(\widehat{PD}) = \text{Beta}(\alpha, \beta), \quad \mathbb{E}[\widehat{PD}] = \frac{\alpha}{\alpha + \beta}
$$

Opening calibration:

- $\alpha_0 = 1.5$
- $\beta_0 = 100$
- $\mathbb{E}_0[\widehat{PD}] = 1.5 / 101.5 \approx 1.48\%$ — consistent with BB one-year empirical default rates.

Each quarter we treat the Merton-implied PD as a noisy observation from a $n = 3$ pseudo-trial:

$$
k = \text{pseudo\_trials} \cdot \widehat{PD}_{\text{Merton}}, \qquad
\alpha' = \alpha + k, \quad
\beta' = \beta + (n - k)
$$

Spread quotation:

$$
\text{spread}_{\text{bps}} = 60 + 22{,}000 \cdot \mathbb{E}[\widehat{PD}] + \text{signal premium}_{\text{bps}}
$$

Calibration check at the BB anchor:

$$
60 + 22{,}000 \cdot 0.0148 = 60 + 326 = 386 \text{ bps} \approx 360 \text{ bps starting spread}
$$

The signal premium aggregates lender-readable distress signals from the player's actions:

| Action | Signal contribution |
|---|---|
| Factoring AR | $+8$ bps per 10% factored |
| Drawing RCF | $+10$ bps per 100% of facility size drawn |
| Refinancing into term loan | $+110$ bps × (refi share of total debt) |
| Rights issue ≥ £75m | $-35$ bps (lender reads as deleveraging) |

## 4. Spread → rating mapping

We use a discrete ladder (from `baseline_financials.json -> rating_to_spread_bps`):

| Rating | Spread cap (bps) |
|---|---|
| AAA | 65 |
| AA | 95 |
| A | 145 |
| BBB | 220 |
| BB | 360 |
| B | 560 |
| CCC | 920 |
| CC | 1450 |
| D | 2400 |

For a given spread, the engine picks the *worst* rating bucket whose ceiling still envelops the spread. The final rating is then adjusted by shock notch deltas (capped at ±1 per quarter) and covenant breach penalties (1–2 notches each, only after the cure grace).

## 5. Quarterly spread evolution

We blend the prior-quarter spread with the new Bayesian fair-value spread so individual observations cannot blow up the curve:

$$
\text{spread}_t = 0.55 \cdot \text{spread}_{t-1} + 0.45 \cdot \text{spread}_t^{\text{Bayes}} + 0.5 \cdot \Delta_t^{\text{shock}}
$$

bounded into $[60, 2400]$ bps.

## 6. Working capital dynamics

Each quarter the engine recomputes the steady-state balances implied by the operating assumptions:

$$
AR_t = \text{Revenue}_t \cdot \frac{\text{DSO}}{90}, \quad
INV_t = \text{COGS}_t \cdot \frac{\text{DIO}}{90}, \quad
AP_t = \text{COGS}_t \cdot \frac{\text{DPO}}{90}
$$

Working capital deltas flow through cash flow from operations:

$$
\text{CFO}_t = NI_t + DA_t - \Delta AR_t - \Delta INV_t + \Delta AP_t
$$

## 7. Shock contagion re-weighting

For each shock $s$ in the bank:

$$
P_t(s) = P_{\text{base}}(s) \cdot \text{StressIndex}_t \cdot \text{Contagion}_t(s)
$$

with:

$$
\text{StressIndex}_t = 0.6 + 0.10 \cdot \text{rating\_pos} - 0.4 \cdot \min\left(1, \frac{\text{cash} + \text{undrawn RCF}}{120}\right)
$$

$$
\text{Contagion}_t(s) = 1 + 0.55 \cdot \left|\text{tags}(s) \cap \text{recent tags}\right|
$$

where `recent tags` are the union of tag sets from the last three quarters' shocks. So a UK rate-rise shock in Q3 raises the conditional probability of a UK consumer demand shock in Q4 even if base probabilities are independent — capturing the empirically observed clustering of country-specific events.

## 8. Game-over and victory conditions

Game-over triggers (any):

- Cash ≤ 0
- Altman Z'' < 1.10
- Merton DD < 0.60
- Four consecutive quarters with at least one covenant breach
- Rating reaches D

Victory at Q12 requires *all* of:

- Rating ≥ BB
- Net leverage ≤ 3.8x
- Cash ≥ £60m
- Altman Z'' ≥ 2.40

Score (composite, 0–1000):

$$
\text{Score} = \min(200, 1.5 \cdot \text{cash}) + \max(0, 200 - 40 \cdot \text{leverage}) + \max(0, 200 - 22 \cdot \text{rating\_pos}) + \min(200, 65 \cdot Z'') + \min(200, 60 \cdot DD)
$$

## Citations

- Altman, E. I. (2000). *Predicting Financial Distress of Companies: Revisiting the Z-Score and ZETA® Models.*
- Merton, R. C. (1974). *On the Pricing of Corporate Debt: The Risk Structure of Interest Rates.* Journal of Finance, 29(2).
- Eisenberg, L. & Noe, T. H. (2001). *Systemic Risk in Financial Systems.* Management Science, 47(2).
- Black, F. & Scholes, M. (1973). *The Pricing of Options and Corporate Liabilities.* JPE 81(3).
