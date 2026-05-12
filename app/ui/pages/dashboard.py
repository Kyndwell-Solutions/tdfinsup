"""
TDFINSUP — Executive Dashboard
Real-time KPIs, charts and activity feed.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from app.auth.auth_manager import get_session_user, login_required
from app.ui.styles import inject_styles, hero_banner, kpi_card, section_header
from app.supply.supply_analysis import SupplyPlanningEngine
from app.forecasting.demand_forecast import DemandForecastEngine


def _plotly_config() -> dict:
    return {"displayModeBar": False}


def _fig_layout(fig: go.Figure, title: str = "") -> go.Figure:
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(15,23,42,0.4)",
        font_color="#CBD5E1",
        font_family="Inter",
        title={"text": title, "font": {"size": 16, "color": "#F1F5F9"}},
        legend=dict(bgcolor="rgba(0,0,0,0)", font_color="#94A3B8"),
        margin=dict(l=10, r=10, t=40, b=10),
    )
    fig.update_xaxes(gridcolor="rgba(148,163,184,0.1)", tickfont_color="#94A3B8")
    fig.update_yaxes(gridcolor="rgba(148,163,184,0.1)", tickfont_color="#94A3B8")
    return fig


def render_dashboard() -> None:
    inject_styles()
    login_required()
    user = get_session_user()
    supply_engine  = SupplyPlanningEngine()
    forecast_engine = DemandForecastEngine()

    hero_banner(
        "Executive Dashboard",
        f"Welcome back, {user['full_name']} — Real-time Talent Intelligence Overview",
        "📊",
    )

    # ── Load data ─────────────────────────────────────────────────────────
    with st.spinner("Loading talent intelligence data..."):
        supply_df   = supply_engine.get_supply_snapshot(user["org_id"])
        analytics   = supply_engine.supply_analytics(supply_df)
        risk_data   = supply_engine.flight_risk_analysis(supply_df)
        history     = forecast_engine.generate_demo_history(periods=36)
        fc_result   = forecast_engine.run_forecast(
            org_id=user["org_id"], user_id=user["user_id"],
            forecast_name="Dashboard Auto-Forecast",
            history_df=history, algorithm="prophet", horizon=6,
        )
        forecast_df = fc_result["forecast_df"]

    # ── KPI Row ───────────────────────────────────────────────────────────
    section_header("Key Metrics", "⚡")
    k1, k2, k3, k4, k5 = st.columns(5)

    kpi_cards = [
        (analytics.get("total_headcount", 0), "Total Headcount", "+3.2% MoM", True, "", ""),
        (f"{analytics.get('avg_tenure_months', 0):.0f}m", "Avg Tenure", "-1.1 MoM", False, "", ""),
        (f"{risk_data.get('high_risk_pct', 0):.1f}", "High Flight Risk %", "+1.8%", False, "", "%"),
        (f"{fc_result['metrics'].get('mape', 0):.1f}", "Forecast MAPE", "-0.3%", True, "", "%"),
        (f"{analytics.get('avg_performance', 0):.1f}", "Avg Performance", "+0.2", True, "", "/5"),
    ]

    for col, (val, label, delta, pos, pre, suf) in zip([k1, k2, k3, k4, k5], kpi_cards):
        with col:
            st.markdown(kpi_card(val, label, delta, pos, pre, suf), unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Row 1: Forecast + Headcount by Dept ───────────────────────────────
    col_left, col_right = st.columns([3, 2])

    with col_left:
        section_header("Demand Forecast (Next 6 Months)", "🔮")
        with st.container():
            fig = go.Figure()
            # Historical
            hist_tail = history.tail(12)
            fig.add_trace(go.Scatter(
                x=hist_tail["ds"], y=hist_tail["y"],
                name="Historical", mode="lines+markers",
                line=dict(color="#60A5FA", width=2),
                marker=dict(size=4),
            ))
            # Forecast
            fig.add_trace(go.Scatter(
                x=forecast_df["ds"], y=forecast_df["yhat"],
                name="Forecast", mode="lines+markers",
                line=dict(color="#A78BFA", width=2.5, dash="dot"),
                marker=dict(size=6, symbol="diamond"),
            ))
            # CI band
            fig.add_trace(go.Scatter(
                x=pd.concat([forecast_df["ds"], forecast_df["ds"][::-1]]),
                y=pd.concat([forecast_df["yhat_upper"], forecast_df["yhat_lower"][::-1]]),
                fill="toself", fillcolor="rgba(167,139,250,0.15)",
                line=dict(color="rgba(255,255,255,0)"),
                name="80% CI", showlegend=True,
            ))
            fig = _fig_layout(fig, "Talent Demand Forecast")
            st.plotly_chart(fig, use_container_width=True, config=_plotly_config())

    with col_right:
        section_header("Headcount by Department", "🏢")
        by_dept = analytics.get("by_department", {})
        if by_dept:
            dept_df = pd.DataFrame(list(by_dept.items()), columns=["Department", "Count"])
            fig2 = px.pie(
                dept_df, names="Department", values="Count",
                hole=0.55,
                color_discrete_sequence=px.colors.qualitative.Bold,
            )
            fig2.update_traces(textposition="outside", textinfo="label+percent")
            fig2 = _fig_layout(fig2, "")
            st.plotly_chart(fig2, use_container_width=True, config=_plotly_config())

    # ── Row 2: Flight Risk + Skills ───────────────────────────────────────
    col_l2, col_r2 = st.columns([2, 3])

    with col_l2:
        section_header("Flight Risk Distribution", "⚠️")
        risk_summary = risk_data.get("risk_summary", {})
        if risk_summary:
            fig3 = go.Figure(go.Bar(
                x=list(risk_summary.values()),
                y=list(risk_summary.keys()),
                orientation="h",
                marker=dict(
                    color=["#34D399", "#FCD34D", "#F87171"],
                    line=dict(color="rgba(0,0,0,0)"),
                ),
                text=list(risk_summary.values()),
                textposition="inside",
            ))
            fig3 = _fig_layout(fig3, "")
            st.plotly_chart(fig3, use_container_width=True, config=_plotly_config())

        # Risk metric
        hr_pct = risk_data.get("high_risk_pct", 0)
        status = "danger" if hr_pct > 20 else ("warning" if hr_pct > 10 else "success")
        from app.ui.styles import status_badge
        st.markdown(f"**High Risk Employees:** {status_badge(f'{hr_pct}%', status)}", unsafe_allow_html=True)

    with col_r2:
        section_header("Workforce Composition", "👥")
        by_level = analytics.get("by_level", {})
        by_emp_type = analytics.get("by_employment_type", {})
        if by_level and by_emp_type:
            fig4 = make_subplots(rows=1, cols=2, subplot_titles=["By Level", "By Employment Type"])
            fig4.add_trace(go.Bar(
                x=list(by_level.keys()), y=list(by_level.values()),
                marker_color="#60A5FA", name="Level",
            ), row=1, col=1)
            fig4.add_trace(go.Bar(
                x=list(by_emp_type.keys()), y=list(by_emp_type.values()),
                marker_color="#A78BFA", name="Emp Type",
            ), row=1, col=2)
            fig4 = _fig_layout(fig4, "")
            st.plotly_chart(fig4, use_container_width=True, config=_plotly_config())

    # ── Row 3: Tenure Distribution + Supply Trend ─────────────────────────
    col_l3, col_r3 = st.columns([2, 3])

    with col_l3:
        section_header("Tenure Distribution", "📅")
        tenure_dist = analytics.get("tenure_distribution", {})
        if tenure_dist:
            fig5 = px.bar(
                x=list(tenure_dist.keys()), y=list(tenure_dist.values()),
                labels={"x": "Tenure Band", "y": "Headcount"},
                color=list(tenure_dist.values()),
                color_continuous_scale="Blues",
            )
            fig5.update_coloraxes(showscale=False)
            fig5 = _fig_layout(fig5, "")
            st.plotly_chart(fig5, use_container_width=True, config=_plotly_config())

    with col_r3:
        section_header("Supply vs Demand Trend (Simulated)", "📈")
        months = pd.date_range(end=pd.Timestamp.now(), periods=12, freq="MS")
        np.random.seed(123)
        supply_vals  = np.random.randint(400, 520, 12)
        demand_vals  = np.random.randint(420, 560, 12)
        gap_vals     = demand_vals - supply_vals

        fig6 = go.Figure()
        fig6.add_trace(go.Scatter(x=months, y=supply_vals, name="Supply",  mode="lines+markers", line=dict(color="#34D399", width=2)))
        fig6.add_trace(go.Scatter(x=months, y=demand_vals, name="Demand",  mode="lines+markers", line=dict(color="#F87171", width=2)))
        fig6.add_trace(go.Bar(x=months, y=gap_vals, name="Gap", marker_color=["#F87171" if g > 0 else "#34D399" for g in gap_vals], opacity=0.5))
        fig6 = _fig_layout(fig6, "Supply vs Demand — Last 12 Months")
        st.plotly_chart(fig6, use_container_width=True, config=_plotly_config())

    # ── Quick Actions ─────────────────────────────────────────────────────
    section_header("Quick Actions", "🚀")
    qa1, qa2, qa3, qa4 = st.columns(4)
    with qa1:
        if st.button("🔮 Run New Forecast", use_container_width=True):
            st.session_state["nav_page"] = "Demand Forecast"
            st.rerun()
    with qa2:
        if st.button("📊 Supply Analysis", use_container_width=True):
            st.session_state["nav_page"] = "Supply Planning"
            st.rerun()
    with qa3:
        if st.button("🤖 Ask TARA", use_container_width=True):
            st.session_state["nav_page"] = "AI Chat"
            st.rerun()
    with qa4:
        if st.button("⚙️ Admin Panel", use_container_width=True):
            st.session_state["nav_page"] = "Admin"
            st.rerun()
