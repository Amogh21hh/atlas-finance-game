# BUSINESS CASE

## What this project proves — for the recruiter reading my CV in 90 seconds

Most graduate finance candidates have a project on their CV that is one of the following:

- A DCF on a public company they pulled from a CFA Institute template
- A backtest of a momentum / mean-reversion strategy on yfinance data
- A logistic regression on the LendingClub dataset

None of those move the needle for IB, Asset Management, or Credit Risk teams at top London desks because every other candidate has the same thing. They prove you can use a tool — they do not prove you can think like a practitioner.

ATLAS Engine is a deliberate counter-positioning play. It demonstrates four things that recruiters at Lazard, Houlihan Lokey, Lloyds Restructuring, PwC Deals, Moody's Analytics, S&P Ratings, KKR Credit, M&G Investments, and any UK bank's Risk function actually care about:

### 1. I understand the *practitioner*'s mental model of distress, not just the textbook

The project is built around the working life of a Chief Restructuring Officer at a UK mid-cap: covenant headroom on Net Debt/EBITDA, the lender's perspective on RCF utilisation, the spread premium demanded by term-loan refinancing, the dilution mechanics of an underwriter-led rights issue, the friction of supplier-relationship breakage when DPO is stretched. These are not features I read in a textbook — they are the operational levers that turn up in real restructuring engagements.

### 2. I can integrate three modelling paradigms — not just apply one

- A **structural credit-risk** model (Merton) for the firm itself
- A **reduced-form bankruptcy** model (Altman Z'') as an independent thermometer
- A **Bayesian behavioural** model for adversarial lender response

Most candidates know one of these. Putting them on the same canvas, with consistent state and proper feedback loops between them, is what mid-level credit analysts and quants do for a living.

### 3. I can ship production-grade software, not just notebooks

The repo is a clean Python package with an explicit engine/UI separation, a JSON contract for parameters, a deterministic seed mechanism for replay testing, and a Streamlit front-end for non-technical stakeholders. The same engine could power:

- A risk team's stress-testing tool
- A teaching aid for analyst class training
- A back-office Monte Carlo of restructuring outcomes
- An interview asset to walk a hiring manager through

Recruiters scan for engineering hygiene because it predicts whether you can work on a real system day one. Loose notebooks predict the opposite.

### 4. I can write about my work institutionally

The `ARCHITECTURE.md` and `MATHEMATICAL_FRAMEWORK.md` documents read like internal documentation at a quant credit shop — not a student write-up. Recruiters at credit and risk desks weight written communication heavily because half the job is converting model output into a memo that the IC will sign.

---

## How to use it in applications

**On the CV** — under Projects:

> **ATLAS Engine — Interactive Distressed-Turnaround Simulator** — github.com/[handle]/interactive-financial-survival-engine
> Built a production-grade Python/Streamlit credit-risk simulator merging Merton structural distance-to-default, Altman Z'' bankruptcy prediction, and a Bayesian lender belief model into a 12-quarter, gamified CRO decision engine. Engine includes a 20-event stochastic shock bank with sovereign-contagion re-weighting, full 3-statement double-entry posting, and four covenant tests calibrated to UK leveraged-loan market norms.

**In a cover letter** — pull the moat-building paragraph:

> Most quantitative finance projects on graduate CVs replicate well-known datasets with well-known models. I went further: I built a system that places three modelling traditions — structural credit risk, accounting-based distress prediction, and behavioural game theory — into a single self-consistent state machine that runs as a working application. It is exactly the kind of multi-paradigm thinking a restructuring or credit risk team uses in practice.

**In interviews** — three concrete talking points:

1. *"The hardest design decision was preventing the Bayesian update from blowing up under one bad quarter. I solved it by capping pseudo-trials at 3 and blending 55% of the prior-quarter spread into the new quote — equivalent to a slow-moving average rebuild of the lender's posterior."*
2. *"The supply-chain contagion module was the most surprising layer to design. I tag each shock with country and category, then re-weight the next quarter's hazard probabilities by the overlap of tags with the recent past. So a Brazil sovereign downgrade in Q3 mechanically raises the probability of a Brazil customer default in Q4."*
3. *"The system is deliberately calibrated so that pure cost-cutting cannot save the firm. The only winning strategies combine working-capital efficiency, well-timed asset disposals, and an equity raise that is large enough to deleverage but not so large that the discount kills shareholder value. That asymmetry is the whole point of the simulation."*

---

## What I would build next

- **Monte Carlo wrapper.** Run 10,000 simulations of a fixed strategy and produce a survival curve, expected score distribution, and quantile cash trajectories.
- **Reinforcement learning agent.** Train a PPO agent to play the game; compare its policy to standard restructuring playbooks.
- **Multi-firm clearing.** Add 3–5 networked firms and apply the Eisenberg-Noe interbank clearing payment model so contagion is endogenous instead of a probability re-weight.
- **Sensitivity tooling.** A second Streamlit page that runs `scipy.optimize` over the action space to suggest a tail-protective hedge each quarter.

Any of those would be a follow-on portfolio piece that I would commit to public GitHub the same way.
