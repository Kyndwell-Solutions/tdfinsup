"""
TDFINSUP — Supply Planning Page
Talent supply analytics, gap analysis, flight risk, skill coverage, scenarios.
"""

from __future__ import annotations

import io
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import streamlit as st
from plotly.subplots import make_subplots

from app.auth.auth_manager import get_session_user, login_required
from app.ui.styles import inject_styles, hero_banner, section_header, kpi_card, status_badge
from app.supply.supply_analysis import SupplyPlanningEngine
from app.forecasting.demand_forecast import DemandForecastEngine


def _fig_dark(fig: go.Figure) -> go.Figure:
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(15,23,42,0.4)",
        font_color="#CBD5E1", font_family="Inter",
        legend=dict(bgcolor="rgba(0,0,0,0)"),
        margin=dict(l=10, r=10, t=40, b=10),
    )
    fig.update_xaxes(gridcolor="rgba(148,163,184,0.1)")
    fig.update_yaxes(gridcolor="rgba(148,163,184,0.1)")
    return fig


def render_supply_planning() -> None:
    inject_styles()
    login_required("supply:read")
    user = get_session_user()
    supply_engine  = SupplyPlanningEngine()
    forecast_engine = DemandForecastEngine()

    hero_banner(
        "Supply Planning Intelligence",
        "Talent supply analytics, demand-supply gap analysis, skill coverage & scenario planning",
        "🎯",
    )

    # ── Filters ───────────────────────────────────────────────────────────
    with st.expander("🔍 Supply Data Filters", expanded=False):
        f1, f2, f3 = st.columns(3)
        with f1: dept_filter = st.text_input("Department", placeholder="Leave blank for all")
        with f2: jf_filter   = st.text_input("Job Family",  placeholder="Leave blank for all")
        with f3: loc_filter  = st.text_input("Location",    placeholder="Leave blank for all")

    filters = {k: v for k, v in [("department", dept_filter), ("job_family", jf_filter), ("location", loc_filter)] if v}

    # ── Load supply data ──────────────────────────────────────────────────
    with st.spinner("Loading talent supply data..."):
        supply_df = supply_engine.get_supply_snapshot(user["org_id"], filters=filters or None)
        analytics  = supply_engine.supply_analytics(supply_df)
        risk_data  = supply_engine.flight_risk_analysis(supply_df)

    # ── KPI Row ───────────────────────────────────────────────────────────
    section_header("Supply Snapshot", "📊")
    k1, k2, k3, k4, k5 = st.columns(5)
    cards = [
        (analytics.get("total_headcount", 0),            "Active Headcount",   "", True, "", ""),
        (f"{analytics.get('avg_tenure_months', 0):.0f}", "Avg Tenure (months)","", True, "", "m"),
        (f"{analytics.get('avg_performance', 0):.1f}",   "Avg Performance",    "", True, "", "/5"),
        (risk_data.get("high_risk_count", 0),            "High Flight Risk",   "", False, "", ""),
        (f"{risk_data.get('high_risk_pct', 0):.1f}",    "Flight Risk %",      "", False, "", "%"),
    ]
    for col, (val, label, delta, pos, pre, suf) in zip([k1, k2, k3, k4, k5], cards):
        with col:
            st.markdown(kpi_card(val, label, delta, pos, pre, suf), unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    main_tabs = st.tabs([
        "🗺️ Supply Overview",
        "📉 Demand-Supply Gap",
        "🎓 Skill Gap Analysis",
        "⚠️ Flight Risk",
        "🔮 Scenario Planning",
        "📄 Export Report",
    ])

    # ──────────────────────────────────────────────────────────────────────
    # TAB 1: Supply Overview
    # ──────────────────────────────────────────────────────────────────────
    with main_tabs[0]:
        col_l, col_r = st.columns(2)
        with col_l:
            by_jf = analytics.get("by_job_family", {})
            if by_jf:
                fig = px.bar(
                    x=list(by_jf.values()), y=list(by_jf.keys()),
                    orientation="h", color=list(by_jf.values()),
                    color_continuous_scale="Blues",
                    title="Headcount by Job Family",
                    labels={"x": "Count", "y": "Job Family"},
                )
                fig.update_coloraxes(showscale=False)
                st.plotly_chart(_fig_dark(fig), use_container_width=True, config={"displayModeBar": False})

        with col_r:
            by_loc = analytics.get("by_location", {})
            if by_loc:
                fig2 = px.pie(
                    names=list(by_loc.keys()), values=list(by_loc.values()),
                    hole=0.5, title="Headcount by Location",
                    color_discrete_sequence=px.colors.qualitative.Set2,
                )
                st.plotly_chart(_fig_dark(fig2), use_container_width=True, config={"displayModeBar": False})

        # Supply table
        section_header("Talent Supply Detail (Top 100)", "📋")
        if not supply_df.empty:
            display_cols = ["employee_id", "job_family", "job_level", "department", "location",
                            "tenure_months", "performance_rating", "flight_risk_score", "employment_type"]
            available = [c for c in display_cols if c in supply_df.columns]
            st.dataframe(
                supply_df[available].head(100).style
                .background_gradient(subset=["flight_risk_score"], cmap="RdYlGn_r")
                .background_gradient(subset=["performance_rating"], cmap="RdYlGn"),
                use_container_width=True, height=400,
            )

    # ──────────────────────────────────────────────────────────────────────
    # TAB 2: Demand-Supply Gap
    # ──────────────────────────────────────────────────────────────────────
    with main_tabs[1]:
        g1, g2 = st.columns(2)
        with g1:
            attrition_rate = st.slider("Annual Attrition Rate", 0.0, 0.40, 0.12, 0.01, format="%.0f%%",
                                       help="Expected annual % of employees who leave")
        with g2:
            internal_mobility = st.slider("Internal Mobility Fill Rate", 0.0, 0.20, 0.05, 0.01, format="%.0f%%",
                                          help="% of demand filled internally per month")

        with st.spinner("Computing demand-supply gap..."):
            history = forecast_engine.generate_demo_history(36, granularity="monthly")
            fc = forecast_engine.run_forecast(
                user["org_id"], user["user_id"], "Gap Analysis Forecast",
                history, "prophet", horizon=12,
            )
            gap_df = supply_engine.compute_gap_analysis(
                supply_df, fc["forecast_df"],
                attrition_rate=attrition_rate,
                internal_mobility_rate=internal_mobility,
            )

        # Gap chart
        fig_gap = go.Figure()
        fig_gap.add_trace(go.Bar(
            x=gap_df["Period"], y=gap_df["Demand"],
            name="Demand", marker_color="#A78BFA", opacity=0.9,
        ))
        fig_gap.add_trace(go.Bar(
            x=gap_df["Period"], y=gap_df["Net Supply"],
            name="Net Supply", marker_color="#34D399", opacity=0.9,
        ))
        fig_gap.add_trace(go.Scatter(
            x=gap_df["Period"], y=gap_df["Gap"],
            name="Gap", mode="lines+markers",
            line=dict(color="#F87171", width=2.5, dash="dot"),
            marker=dict(size=8, symbol="diamond"),
            yaxis="y2",
        ))
        fig_gap.update_layout(
            title="Demand vs Supply & Gap Analysis",
            barmode="group",
            yaxis=dict(title="FTEs"),
            yaxis2=dict(title="Gap", overlaying="y", side="right", showgrid=False),
            hovermode="x unified",
        )
        st.plotly_chart(_fig_dark(fig_gap), use_container_width=True, config={"displayModeBar": True})

        # Gap table
        st.dataframe(
            gap_df.style
            .applymap(lambda v: "color: #F87171" if isinstance(v, (int, float)) and v > 0 else
                                "color: #34D399" if isinstance(v, (int, float)) and v < -5 else "",
                     subset=["Gap"])
            .background_gradient(subset=["Gap %"], cmap="RdYlGn_r"),
            use_container_width=True,
        )

        # Recommendations
        recs = supply_engine.generate_recommendations(gap_df)
        section_header("Strategic Recommendations", "💡")
        for rec in recs:
            color = {"🔴 Critical": "#F87171", "🟡 Medium": "#FCD34D", "🟢 Opportunity": "#34D399", "🟢 Healthy": "#34D399"}.get(rec["priority"], "#93C5FD")
            st.markdown(f"""
            <div style="background:rgba(30,41,59,0.8);border-left:4px solid {color};
                        border-radius:10px;padding:1rem 1.2rem;margin-bottom:0.75rem;">
              <div style="font-weight:700;color:{color}">{rec['priority']} — {rec['category']}</div>
              <div style="color:#CBD5E1;margin-top:0.3rem">{rec['action']}</div>
              <div style="color:#64748B;font-size:0.8rem;margin-top:0.3rem">⏱️ Timeline: {rec['timeline']}</div>
            </div>
            """, unsafe_allow_html=True)

    # ──────────────────────────────────────────────────────────────────────
    # TAB 3: Skill Gap
    # ──────────────────────────────────────────────────────────────────────
    with main_tabs[2]:
        skill_input = st.text_area(
            "Enter required skills (one per line)",
            value="Python\nSQL\nMachine Learning\nLeadership\nAgile\nCloud Architecture\nData Visualisation\nStrategic Planning",
            height=150,
        )
        target_coverage = st.slider("Target Coverage %", 50, 100, 80)
        required_skills = [s.strip() for s in skill_input.split("\n") if s.strip()]

        with st.spinner("Analysing skill coverage..."):
            skill_df = supply_engine.compute_skill_gaps(supply_df, required_skills, target_coverage)

        col_l, col_r = st.columns([3, 2])
        with col_l:
            fig_sk = px.bar(
                skill_df, x="Gap %", y="Skill", orientation="h",
                color="Gap %", color_continuous_scale="RdYlGn_r",
                title="Skill Gap Analysis",
            )
            fig_sk.update_coloraxes(showscale=False)
            st.plotly_chart(_fig_dark(fig_sk), use_container_width=True, config={"displayModeBar": False})
        with col_r:
            st.dataframe(
                skill_df.style
                .applymap(lambda v: "color:#F87171" if v == "🔴 Deficit" else "color:#34D399", subset=["Status"])
                .background_gradient(subset=["Coverage %"], cmap="RdYlGn"),
                use_container_width=True,
            )

    # ──────────────────────────────────────────────────────────────────────
    # TAB 4: Flight Risk
    # ──────────────────────────────────────────────────────────────────────
    with main_tabs[3]:
        risk_df = risk_data.get("risk_df", pd.DataFrame())
        if not risk_df.empty and "flight_risk_score" in risk_df.columns:
            col_l, col_r = st.columns(2)
            with col_l:
                fig_hist = px.histogram(
                    risk_df, x="flight_risk_score", nbins=20,
                    color_discrete_sequence=["#A78BFA"],
                    title="Flight Risk Score Distribution",
                    labels={"flight_risk_score": "Risk Score"},
                )
                st.plotly_chart(_fig_dark(fig_hist), use_container_width=True, config={"displayModeBar": False})

            with col_r:
                if "department" in risk_df.columns:
                    dept_risk = risk_df.groupby("department")["flight_risk_score"].mean().sort_values(ascending=False)
                    fig_dr = px.bar(
                        x=dept_risk.values, y=dept_risk.index, orientation="h",
                        color=dept_risk.values, color_continuous_scale="RdYlGn_r",
                        title="Avg Flight Risk by Department",
                    )
                    fig_dr.update_coloraxes(showscale=False)
                    st.plotly_chart(_fig_dark(fig_dr), use_container_width=True, config={"displayModeBar": False})

            # High risk table
            section_header("Top 20 High-Risk Employees", "🚨")
            hr_cols = ["employee_id", "job_family", "department", "location", "tenure_months", "flight_risk_score", "performance_rating"]
            available = [c for c in hr_cols if c in risk_df.columns]
            high_risk_df = risk_df.nlargest(20, "flight_risk_score")[available]
            st.dataframe(
                high_risk_df.style.background_gradient(subset=["flight_risk_score"], cmap="RdYlGn_r"),
                use_container_width=True,
            )

    # ──────────────────────────────────────────────────────────────────────
    # TAB 5: Scenario Planning
    # ──────────────────────────────────────────────────────────────────────
    with main_tabs[4]:
        section_header("Workforce Scenario Modelling", "🔬")
        st.markdown("*Model different hiring/attrition assumptions against forecast demand.*")

        scenarios = []
        sc1, sc2, sc3 = st.columns(3)
        with sc1:
            st.markdown("**🔴 Conservative**")
            sc1_att  = st.slider("Attrition %", 10, 30, 18, key="sc1a") / 100
            sc1_hire = st.slider("Hire Rate %", 5, 25, 8, key="sc1h") / 100
            scenarios.append({"name": "Conservative", "attrition": sc1_att, "hire_rate": sc1_hire})
        with sc2:
            st.markdown("**🟡 Base Case**")
            sc2_att  = st.slider("Attrition %", 10, 30, 12, key="sc2a") / 100
            sc2_hire = st.slider("Hire Rate %", 5, 25, 12, key="sc2h") / 100
            scenarios.append({"name": "Base Case", "attrition": sc2_att, "hire_rate": sc2_hire})
        with sc3:
            st.markdown("**🟢 Optimistic**")
            sc3_att  = st.slider("Attrition %", 5, 25, 8, key="sc3a") / 100
            sc3_hire = st.slider("Hire Rate %", 10, 30, 18, key="sc3h") / 100
            scenarios.append({"name": "Optimistic", "attrition": sc3_att, "hire_rate": sc3_hire})

        with st.spinner("Running scenarios..."):
            history = forecast_engine.generate_demo_history(36)
            fc = forecast_engine.run_forecast(user["org_id"], user["user_id"], "Scenario Forecast", history, "prophet", horizon=12)
            sc_df = supply_engine.scenario_planning(supply_df, fc["forecast_df"]["yhat"].tolist(), scenarios)

        fig_sc = go.Figure()
        fig_sc.add_trace(go.Scatter(x=sc_df["Period"], y=sc_df["Demand"], name="Demand", mode="lines+markers",
                                    line=dict(color="#F87171", width=3), marker=dict(size=8)))
        for sc, color in zip(["Conservative", "Base Case", "Optimistic"], ["#60A5FA", "#FCD34D", "#34D399"]):
            col_name = f"{sc} Supply"
            if col_name in sc_df.columns:
                fig_sc.add_trace(go.Scatter(x=sc_df["Period"], y=sc_df[col_name], name=sc, mode="lines",
                                            line=dict(color=color, width=2, dash="dot")))
        fig_sc.update_layout(title="Scenario Planning — Supply vs Demand", xaxis_title="Period", yaxis_title="FTEs")
        st.plotly_chart(_fig_dark(fig_sc), use_container_width=True, config={"displayModeBar": True})
        st.dataframe(sc_df, use_container_width=True)

    # ──────────────────────────────────────────────────────────────────────
    # TAB 6: Export
    # ──────────────────────────────────────────────────────────────────────
    with main_tabs[5]:
        section_header("Export Supply Intelligence Report", "📥")
        report_title = st.text_input("Report Title", value="Talent Supply Intelligence Report")
        include_supply = st.checkbox("Include Full Supply Data", True)
        include_gap    = st.checkbox("Include Gap Analysis", True)
        include_skills = st.checkbox("Include Skill Gap Analysis", True)
        include_risk   = st.checkbox("Include Flight Risk Analysis", True)

        if st.button("📥 Generate & Download Excel Report", type="primary", use_container_width=True):
            with st.spinner("Generating Excel report..."):
                buf = io.BytesIO()
                with pd.ExcelWriter(buf, engine="xlsxwriter") as writer:
                    wb = writer.book
                    title_fmt = wb.add_format({"bold": True, "font_size": 14, "bg_color": "#1E3A8A", "font_color": "white"})
                    header_fmt = wb.add_format({"bold": True, "bg_color": "#2563EB", "font_color": "white", "border": 1})

                    # Summary
                    ws = wb.add_worksheet("Summary")
                    ws.write(0, 0, report_title, title_fmt)
                    ws.write(2, 0, f"Organisation: {user['org_id']}")
                    ws.write(3, 0, f"Generated by: {user['full_name']}")
                    ws.write(4, 0, f"Timestamp: {pd.Timestamp.now().isoformat()}")
                    ws.write(6, 0, "Total Headcount:"); ws.write(6, 1, analytics.get("total_headcount", 0))
                    ws.write(7, 0, "Avg Tenure (months):"); ws.write(7, 1, analytics.get("avg_tenure_months", 0))
                    ws.write(8, 0, "High Flight Risk %:"); ws.write(8, 1, risk_data.get("high_risk_pct", 0))
                    ws.set_column(0, 1, 30)

                    if include_supply and not supply_df.empty:
                        cols = [c for c in ["employee_id", "job_family", "job_level", "department",
                                            "location", "tenure_months", "performance_rating",
                                            "flight_risk_score"] if c in supply_df.columns]
                        supply_df[cols].head(500).to_excel(writer, sheet_name="Talent Supply", index=False)

                    if include_gap:
                        history = forecast_engine.generate_demo_history(36)
                        fc = forecast_engine.run_forecast(user["org_id"], user["user_id"], "Export Forecast", history, "prophet", horizon=12)
                        gap = supply_engine.compute_gap_analysis(supply_df, fc["forecast_df"])
                        gap.to_excel(writer, sheet_name="Gap Analysis", index=False)

                    if include_skills:
                        skill_df.to_excel(writer, sheet_name="Skill Gap", index=False)

                    if include_risk and not risk_df.empty:
                        cols_r = [c for c in ["employee_id", "job_family", "department", "flight_risk_score", "performance_rating"] if c in risk_df.columns]
                        risk_df[cols_r].nlargest(100, "flight_risk_score").to_excel(writer, sheet_name="Flight Risk", index=False)

            st.download_button(
                "📥 Download Supply Intelligence Report",
                data=buf.getvalue(),
                file_name=f"tdfinsup_supply_report_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            st.success("✅ Report generated successfully!")
