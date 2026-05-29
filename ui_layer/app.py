"""ATLAS Engine — Streamlit UI.

Run with:
    streamlit run ui_layer/app.py
"""
from __future__ import annotations

import os
import sys
import math
import json
from typing import Dict, Any, List

import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# Allow `from core_engine ...` when launched from project root or ui_layer/.
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core_engine import (
    new_game,
    advance_quarter,
    ActionBundle,
    altman_z_score,
    merton_distance_to_default,
    covenant_report,
)

st.set_page_config(
    page_title="ATLAS Engine | Distressed Turnaround Simulator",
    page_icon=":chart_with_downwards_trend:",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ----------------------------- Styling -----------------------------
CUSTOM_CSS = """
<style>
.main { background: #0e1117; }
h1, h2, h3, h4 { color: #f5f7fa; font-family: 'IBM Plex Sans', sans-serif; letter-spacing: -0.01em; }
.metric-card {
    background: linear-gradient(135deg, #161b22 0%, #1f2630 100%);
    padding: 14px 18px; border-radius: 10px; border-left: 3px solid #4f9cf9;
    margin-bottom: 8px;
}
.metric-card.warn { border-left-color: #f0b429; }
.metric-card.bad  { border-left-color: #e94e4e; }
.metric-card.good { border-left-color: #34d399; }
.metric-label { font-size: 11px; color: #8b949e; text-transform: uppercase; letter-spacing: 0.06em; }
.metric-value { font-size: 22px; color: #f5f7fa; font-weight: 600; margin-top: 2px; }
.metric-sub   { font-size: 12px; color: #8b949e; margin-top: 2px; }
.narrative { background: #0d1117; border-left: 2px solid #30363d; padding: 8px 14px; font-family: monospace; font-size: 12.5px; color: #c9d1d9; }
hr { border-color: #30363d; }
.stTabs [data-baseweb="tab-list"] { gap: 4px; }
.stTabs [data-baseweb="tab"] { background: #161b22; padding: 8px 18px; border-radius: 8px 8px 0 0; }
.stTabs [aria-selected="true"] { background: #1f6feb !important; color: #fff; }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

# ------------------------- Helpers --------------------------------

def init_state():
    if "game" not in st.session_state:
        st.session_state.game = new_game(horizon_quarters=12)
        st.session_state.report = None
        st.session_state.seed_counter = 1


def metric_card(label: str, value: str, sub: str = "", tone: str = "") -> None:
    cls = f"metric-card {tone}".strip()
    st.markdown(
        f'<div class="{cls}"><div class="metric-label">{label}</div>'
        f'<div class="metric-value">{value}</div>'
        f'<div class="metric-sub">{sub}</div></div>',
        unsafe_allow_html=True,
    )


def tone_for_value(value: float, good_above: float, warn_above: float) -> str:
    if value >= good_above:
        return "good"
    if value >= warn_above:
        return "warn"
    return "bad"


# ------------------------- Charts --------------------------------

def fig_cash_burn(state) -> go.Figure:
    if not state.bs_history:
        return go.Figure()
    df = pd.DataFrame(state.bs_history)
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Scatter(x=df["quarter"], y=df["cash"], mode="lines+markers", name="Cash", line=dict(color="#4f9cf9", width=3)))
    fig.add_trace(go.Bar(x=df["quarter"], y=df["st_debt"] + df["lt_debt"], name="Total Debt", marker_color="rgba(233,78,78,0.5)"), secondary_y=True)
    fig.update_layout(template="plotly_dark", height=320, margin=dict(l=10, r=10, t=30, b=10), title="Cash Trajectory vs Total Debt")
    fig.update_yaxes(title_text="Cash £m", secondary_y=False)
    fig.update_yaxes(title_text="Debt £m", secondary_y=True)
    return fig


def fig_risk_frontier(state) -> go.Figure:
    altman_now = altman_z_score(state)
    merton_now = merton_distance_to_default(state)
    fig = go.Figure()
    # Frontier zones (rectangles)
    fig.add_shape(type="rect", x0=-2, x1=1.1, y0=-2, y1=4, fillcolor="rgba(233,78,78,0.25)", line=dict(width=0))
    fig.add_shape(type="rect", x0=1.1, x1=2.6, y0=-2, y1=4, fillcolor="rgba(240,180,41,0.18)", line=dict(width=0))
    fig.add_shape(type="rect", x0=2.6, x1=8, y0=-2, y1=4, fillcolor="rgba(52,211,153,0.18)", line=dict(width=0))
    # trajectory
    zs, dds, labels = [], [], []
    # rebuild light history of altman/merton from bs_history is overkill; we just plot current vs reference path
    fig.add_trace(go.Scatter(
        x=[altman_now["z"]], y=[merton_now["dd"]], mode="markers+text",
        marker=dict(size=18, color="#1f6feb", line=dict(color="white", width=2)),
        text=[state.quarter_label], textposition="top center", name="Now"
    ))
    fig.add_hline(y=0.6, line_dash="dash", line_color="#e94e4e", annotation_text="DD = 0.6 (game-over floor)")
    fig.add_vline(x=1.1, line_dash="dash", line_color="#e94e4e", annotation_text="Z = 1.1")
    fig.update_layout(
        template="plotly_dark", height=380, margin=dict(l=10, r=10, t=30, b=10),
        title="Risk Frontier: Altman Z' (x) vs Merton Distance-to-Default (y)",
        xaxis=dict(title="Altman Z'-score", range=[-1, 6]),
        yaxis=dict(title="Merton DD", range=[-1.5, 3.5]),
    )
    return fig


def fig_covenant_bars(cov_report: List[Dict[str, Any]]) -> go.Figure:
    fig = go.Figure()
    if not cov_report:
        return fig
    for c in cov_report:
        color = "#34d399" if c["ok"] else "#e94e4e"
        fig.add_trace(go.Bar(
            x=[c["headroom"]], y=[c["name"]], orientation="h",
            marker_color=color, name=c["code"],
            text=f"{c['value']:.2f} vs {c['threshold']:.2f}",
            textposition="auto",
        ))
    fig.update_layout(template="plotly_dark", height=240, margin=dict(l=10, r=10, t=30, b=10),
                      title="Covenant Headroom", showlegend=False,
                      xaxis_title="Headroom (negative = breached)")
    return fig


def fig_three_statement(state) -> go.Figure:
    if not state.bs_history:
        return go.Figure()
    df = pd.DataFrame(state.bs_history)
    pl_df = pd.DataFrame([{
        "quarter": state.bs_history[i]["quarter"],
        "revenue": state.pl_history[i].revenue,
        "ebitda": state.pl_history[i].ebitda,
        "net_income": state.pl_history[i].net_income,
    } for i in range(len(state.pl_history))])
    fig = make_subplots(rows=1, cols=2, subplot_titles=("Revenue & EBITDA", "Net Income"))
    fig.add_trace(go.Bar(x=pl_df["quarter"], y=pl_df["revenue"], name="Revenue", marker_color="#4f9cf9"), row=1, col=1)
    fig.add_trace(go.Scatter(x=pl_df["quarter"], y=pl_df["ebitda"], name="EBITDA", mode="lines+markers", line=dict(color="#f0b429", width=3)), row=1, col=1)
    fig.add_trace(go.Bar(x=pl_df["quarter"], y=pl_df["net_income"], name="Net Income", marker_color="#34d399"), row=1, col=2)
    fig.update_layout(template="plotly_dark", height=300, margin=dict(l=10, r=10, t=40, b=10), showlegend=False)
    return fig


# ------------------------- Sidebar (controls) --------------------------------

def sidebar_controls() -> ActionBundle:
    st.sidebar.title("CRO Control Panel")
    st.sidebar.caption(f"Game ID: `{st.session_state.game.game_id}`")
    st.sidebar.caption(f"Quarter: **{st.session_state.game.quarter_label}**  |  Horizon: {st.session_state.game.horizon_quarters}Q")

    bundle = ActionBundle()

    with st.sidebar.expander("Liquidity Actions", expanded=True):
        bundle.set("ACT_FACTOR_AR", st.slider("Factor AR (% of book)", 0.0, 0.80, 0.0, 0.05, help="Non-recourse factoring releases cash but signals distress to lenders."))
        bundle.set("ACT_DRAW_RCF", st.slider("Draw RCF (£m)", 0.0, float(st.session_state.game.undrawn_rcf), 0.0, 5.0, help="Instant cash; lenders see RCF utilisation as a stress signal."))

    with st.sidebar.expander("Working Capital", expanded=True):
        bundle.set("ACT_INVENTORY_DRAW", st.slider("Reduce DIO (days)", 0, 35, 0, 1, help="Aggressive inventory drawdown — risks stock-outs and writedowns."))
        bundle.set("ACT_EXTEND_DPO", st.slider("Extend DPO (days)", 0, 25, 0, 1, help="Stretch payables — risks supplier relationship breakage."))

    with st.sidebar.expander("Capital Structure"):
        bundle.set("ACT_DEBT_RESTRUCTURE", st.slider("Refinance ST→LT debt (% of ST)", 0.0, 1.0, 0.0, 0.05, help="Buys a covenant holiday but at a spread premium."))
        bundle.set("ACT_EQUITY_RAISE", st.slider("Rights issue gross proceeds (£m)", 0.0, 250.0, 0.0, 5.0, help="Dilutive but rebuilds the balance sheet."))
        bundle.set("ACT_SELL_ASSET", st.slider("Divest non-core PPE (% of book)", 0.0, 0.25, 0.0, 0.01, help="Cash today, future revenue cost tomorrow."))

    with st.sidebar.expander("Operations & Hedging"):
        bundle.set("ACT_OPEX_CUT", st.slider("SGA reduction (annualised %)", 0.0, 0.25, 0.0, 0.01, help="Severance now, savings next quarter."))
        bundle.set("ACT_HEDGE_FX", st.slider("FX hedge ratio", 0.0, 1.0, 0.0, 0.05, help="Layers forward cover; reduces FX-tagged shock impact."))
        bundle.set("ACT_SUPPLIER_DIVERSIFY", st.slider("Supplier relocation (% of supply)", 0.0, 0.50, 0.0, 0.05, help="Reduces sovereign-contagion risk; raises unit cost."))

    st.sidebar.markdown("---")
    if st.sidebar.button(":rocket: End Quarter", use_container_width=True, type="primary"):
        report = advance_quarter(st.session_state.game, bundle, seed=st.session_state.seed_counter)
        st.session_state.report = report
        st.session_state.seed_counter += 1
        st.rerun()

    if st.sidebar.button("Reset Mandate", use_container_width=True):
        for k in list(st.session_state.keys()):
            del st.session_state[k]
        st.rerun()

    return bundle


# ------------------------- Main layout --------------------------------

def render_header(state):
    bs = state.bs
    altman = altman_z_score(state)
    merton = merton_distance_to_default(state)

    col1, col2, col3, col4, col5 = st.columns(5)
    with col1:
        metric_card("Quarter", state.quarter_label, f"Score {state.score:.0f}/1000")
    with col2:
        tone = tone_for_value(bs.cash, 60, 25)
        metric_card("Cash", f"£{bs.cash:.1f}m", f"RCF undrawn £{state.undrawn_rcf:.0f}m", tone)
    with col3:
        ebitda = max(1e-6, state.ttm_ebitda)
        lev = bs.net_debt / ebitda
        tone = "good" if lev < 3.8 else ("warn" if lev < 4.5 else "bad")
        metric_card("Net Leverage", f"{lev:.2f}x", "Covenant 4.50x", tone)
    with col4:
        tone = "good" if altman["zone"] == "safe" else ("warn" if altman["zone"] == "grey" else "bad")
        metric_card("Altman Z'", f"{altman['z']:.2f}", altman["zone"].title(), tone)
    with col5:
        tone = "good" if merton["dd"] > 2 else ("warn" if merton["dd"] > 1 else "bad")
        metric_card("Merton DD", f"{merton['dd']:.2f}", f"PD {merton['pd']*100:.1f}% | {state.rating} @ {state.spread_bps:.0f}bps", tone)


def render_status_banners(state):
    if state.game_over:
        st.error(f":skull_and_crossbones: **MANDATE FAILED** — {state.game_over_reason}")
    elif state.victory:
        st.success(":trophy: **MANDATE COMPLETE** — Albion Industrial PLC stabilised within covenant headroom.")
    elif state.quarter_index == 0:
        st.info("Quarter 1 mandate begins. Make your strategic choices in the sidebar, then click **End Quarter**.")


def render_quarter_report(state, report):
    if report is None:
        return
    with st.expander(f"Last Quarter Report — {state.bs_history[-1]['quarter'] if state.bs_history else ''}", expanded=True):
        col_a, col_b = st.columns([2, 1])
        with col_a:
            shocks = report.get("shocks", [])
            if shocks:
                st.markdown("**Shocks this quarter:**")
                for s in shocks:
                    st.markdown(f"- *{s['label']}* &nbsp; `{s['category']}`")
            else:
                st.markdown("*No material exogenous shocks this quarter.*")
        with col_b:
            pl = report["pl"]
            st.markdown(f"**P&L summary**")
            st.markdown(f"Revenue: **£{pl.revenue:.1f}m** | EBITDA: **£{pl.ebitda:.1f}m** | NI: **£{pl.net_income:.1f}m**")
            st.markdown(f"One-offs in NI: £{pl.one_off:.1f}m")


def render_narrative(state):
    st.markdown("### Mandate Log")
    log_html = "<br>".join(state.narrative_log[-12:])
    st.markdown(f'<div class="narrative">{log_html}</div>', unsafe_allow_html=True)


def render_tables(state):
    tabs = st.tabs(["Balance Sheet", "Income Statement", "Cash Flow", "Actions Taken"])
    with tabs[0]:
        if state.bs_history:
            df = pd.DataFrame(state.bs_history)
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.info("No quarters posted yet.")
    with tabs[1]:
        if state.pl_history:
            rows = []
            for i, pl in enumerate(state.pl_history):
                rows.append({
                    "quarter": state.bs_history[i]["quarter"],
                    "revenue": round(pl.revenue, 2),
                    "cogs": round(pl.cogs, 2),
                    "sga": round(pl.sga, 2),
                    "rd": round(pl.rd, 2),
                    "ebitda": round(pl.ebitda, 2),
                    "da": round(pl.da, 2),
                    "interest": round(pl.interest, 2),
                    "one_off": round(pl.one_off, 2),
                    "tax": round(pl.tax, 2),
                    "net_income": round(pl.net_income, 2),
                })
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("No quarters posted yet.")
    with tabs[2]:
        if state.cf_history:
            rows = []
            for i, cf in enumerate(state.cf_history):
                rows.append({
                    "quarter": state.bs_history[i]["quarter"],
                    "operating": round(cf.operating, 2),
                    "investing": round(cf.investing, 2),
                    "financing": round(cf.financing, 2),
                    "net_change": round(cf.net_change, 2),
                })
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("No quarters posted yet.")
    with tabs[3]:
        if state.action_log:
            st.dataframe(pd.DataFrame(state.action_log), use_container_width=True, hide_index=True)
        else:
            st.info("No actions taken yet.")


def main():
    init_state()
    state = st.session_state.game
    bundle = sidebar_controls()

    st.title("ATLAS Engine — Distressed Turnaround Simulator")
    st.caption("Adversarial Turnaround under Liquidity And Sovereign-stress · You are the Chief Restructuring Officer of Albion Industrial PLC. 12 quarters. One balance sheet to save.")

    render_status_banners(state)
    render_header(state)
    st.markdown("---")

    cov_report = covenant_report(state)
    col_l, col_r = st.columns([1.4, 1])
    with col_l:
        st.plotly_chart(fig_cash_burn(state), use_container_width=True)
    with col_r:
        st.plotly_chart(fig_covenant_bars(cov_report), use_container_width=True)

    col_l2, col_r2 = st.columns([1, 1])
    with col_l2:
        st.plotly_chart(fig_risk_frontier(state), use_container_width=True)
    with col_r2:
        st.plotly_chart(fig_three_statement(state), use_container_width=True, key="unique_statement_chart_1")

    render_quarter_report(state, st.session_state.report)
    st.markdown("---")
    render_tables(state)
    st.markdown("---")
    render_narrative(state)


if __name__ == "__main__":
    main()
