"""
TDFINSUP — Demand Forecast Page
Full forecasting workflow: configure → run → visualise → export.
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
from app.ui.styles import inject_styles, hero_banner, section_header, status_badge
from app.forecasting.demand_forecast import DemandForecastEngine
from config import FORECAST_ALGORITHMS, DEMAND_REASONS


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


def render_demand_forecast() -> None:
    inject_styles()
    login_required("forecast:read")
    user = get_session_user()
    engine = DemandForecastEngine()

    hero_banner(
        "Demand Forecast Engine",
        "AI-powered talent demand prediction — attrition, growth, projects & more",
        "🔮",
    )

    # ── Configuration panel ───────────────────────────────────────────────
    with st.expander("⚙️ Forecast Configuration", expanded=True):
        col1, col2, col3 = st.columns(3)
        with col1:
            forecast_name = st.text_input("Forecast Name", value=f"Forecast {pd.Timestamp.now().strftime('%Y-%m-%d')}")
            demand_reason = st.selectbox("Demand Reason", DEMAND_REASONS)
            algorithm     = st.selectbox(
                "Algorithm",
                list(FORECAST_ALGORITHMS.keys()),
                format_func=lambda k: f"{FORECAST_ALGORITHMS[k]['icon']} {FORECAST_ALGORITHMS[k]['label']}",
            )
        with col2:
            granularity = st.selectbox("Granularity", ["monthly", "weekly"])
            horizon     = st.slider("Forecast Horizon (periods)", 3, 52, 12 if granularity == "monthly" else 26)
            job_family  = st.text_input("Job Family (optional)", placeholder="Software Engineering")
        with col3:
            department = st.text_input("Department (optional)", placeholder="Technology")
            location   = st.text_input("Location (optional)", placeholder="New York")
            job_level  = st.text_input("Job Level (optional)", placeholder="L4, L5")

        algo_info = FORECAST_ALGORITHMS[algorithm]
        st.info(f"**{algo_info['icon']} {algo_info['label']}** — Best for: *{algo_info['best_for']}*")

    # ── Data source ───────────────────────────────────────────────────────
    section_header("Training Data", "📂")
    data_source = st.radio("Data Source", ["Generate Demo Data", "Upload CSV", "Load from BigQuery"], horizontal=True)

    history_df = None
    if data_source == "Generate Demo Data":
        col_a, col_b = st.columns(2)
        with col_a:
            periods    = st.slider("Historical Periods", 12, 72, 36)
            base_demand = st.slider("Base Demand (FTEs)", 10, 500, 100)
        with col_b:
            seed = st.number_input("Random Seed", value=42, step=1)
        history_df = engine.generate_demo_history(periods=int(periods), base_demand=int(base_demand),
                                                   granularity=granularity, seed=int(seed))
        with st.expander("📋 Preview Historical Data"):
            st.dataframe(history_df.assign(ds=history_df["ds"].astype(str)), use_container_width=True)

    elif data_source == "Upload CSV":
        uploaded = st.file_uploader("Upload CSV (must have 'ds' and 'y' columns)", type=["csv", "xlsx"])
        if uploaded:
            try:
                history_df = pd.read_csv(uploaded) if uploaded.name.endswith(".csv") else pd.read_excel(uploaded)
                st.success(f"✅ Loaded {len(history_df)} rows")
                st.dataframe(history_df.head(5), use_container_width=True)
            except Exception as e:
                st.error(f"Error reading file: {e}")
    else:
        st.info("BigQuery integration active — will load from talent_supply table.")
        history_df = engine.generate_demo_history(36, granularity=granularity)

    # ── Run forecast ──────────────────────────────────────────────────────
    col_run, col_compare = st.columns([2, 1])
    with col_run:
        run_btn = st.button("▶️ Run Forecast", type="primary", use_container_width=True,
                            disabled=history_df is None)
    with col_compare:
        compare_btn = st.button("⚖️ Compare All Algorithms", use_container_width=True,
                                disabled=history_df is None)

    # ── Algorithm comparison ──────────────────────────────────────────────
    if compare_btn and history_df is not None:
        with st.spinner("Benchmarking all algorithms — this may take a minute..."):
            compare_df = engine.compare_algorithms(history_df, horizon=min(horizon, 6), granularity=granularity)
        section_header("Algorithm Comparison Results", "📊")
        if not compare_df.empty:
            # Highlight best
            best_algo = compare_df.iloc[0]["Algorithm"]
            st.markdown(f"🏆 **Best Algorithm:** `{best_algo}` (lowest MAPE)")
            st.dataframe(
                compare_df.style
                .background_gradient(subset=["MAPE (%)"], cmap="RdYlGn_r")
                .background_gradient(subset=["R² Score"], cmap="RdYlGn")
                .format({"MAPE (%)": "{:.2f}", "RMSE": "{:.1f}", "R² Score": "{:.4f}", "MAE": "{:.1f}"}),
                use_container_width=True,
            )
            # Bar chart
            fig_c = px.bar(
                compare_df.dropna(subset=["MAPE (%)"]),
                x="Algorithm", y="MAPE (%)",
                color="MAPE (%)", color_continuous_scale="RdYlGn_r",
                title="MAPE by Algorithm (lower is better)",
            )
            fig_c = _fig_dark(fig_c)
            st.plotly_chart(fig_c, use_container_width=True, config={"displayModeBar": False})

    # ── Main forecast results ─────────────────────────────────────────────
    if run_btn and history_df is not None:
        with st.spinner(f"Running {FORECAST_ALGORITHMS[algorithm]['label']} forecast..."):
            result = engine.run_forecast(
                org_id=user["org_id"],
                user_id=user["user_id"],
                forecast_name=forecast_name,
                history_df=history_df,
                algorithm=algorithm,
                demand_reason=demand_reason,
                horizon=horizon,
                granularity=granularity,
                job_family=job_family,
                department=department,
                location=location,
                job_level=job_level,
            )
        st.session_state["last_forecast_result"] = result

    # Display results if available
    if "last_forecast_result" in st.session_state:
        result = st.session_state["last_forecast_result"]
        forecast_df = result["forecast_df"]

        st.success(f"✅ Forecast completed — **{result['algorithm'].upper()}** algorithm")
        st.info(f"🔬 {result['explanation']}")

        # ── Metrics row ───────────────────────────────────────────────────
        section_header("Accuracy Metrics", "🎯")
        metrics = result["metrics"]
        m1, m2, m3, m4 = st.columns(4)
        with m1:
            mape = metrics.get("mape", 0)
            badge_status = "success" if mape < 10 else ("warning" if mape < 20 else "danger")
            st.metric("MAPE", f"{mape:.2f}%")
        with m2:
            st.metric("RMSE", f"{metrics.get('rmse', 0):.2f}")
        with m3:
            r2 = metrics.get("r2", 0)
            st.metric("R² Score", f"{r2:.4f}")
        with m4:
            st.metric("MAE", f"{metrics.get('mae', 0):.2f}")

        # ── Main forecast chart ───────────────────────────────────────────
        section_header("Forecast Visualisation", "📈")
        tabs = st.tabs(["📊 Forecast Chart", "📋 Forecast Data", "🔬 Feature Importance", "📉 Training History"])

        with tabs[0]:
            fig = go.Figure()
            hist_tail = history_df.tail(24)
            # Historical
            fig.add_trace(go.Scatter(
                x=hist_tail["ds"], y=hist_tail["y"],
                name="📊 Historical", mode="lines+markers",
                line=dict(color="#60A5FA", width=2),
                marker=dict(size=5),
            ))
            # Forecast line
            fig.add_trace(go.Scatter(
                x=forecast_df["ds"], y=forecast_df["yhat"],
                name="🔮 Forecast", mode="lines+markers",
                line=dict(color="#A78BFA", width=3, dash="dot"),
                marker=dict(size=8, symbol="diamond", color="#A78BFA"),
            ))
            # Upper CI
            fig.add_trace(go.Scatter(
                x=forecast_df["ds"], y=forecast_df["yhat_upper"],
                name="Upper 80%", mode="lines",
                line=dict(color="rgba(167,139,250,0.3)", width=1, dash="dash"),
                showlegend=False,
            ))
            # Lower CI + fill
            fig.add_trace(go.Scatter(
                x=forecast_df["ds"], y=forecast_df["yhat_lower"],
                fill="tonexty",
                fillcolor="rgba(167,139,250,0.15)",
                name="80% Confidence", mode="lines",
                line=dict(color="rgba(167,139,250,0.3)", width=1, dash="dash"),
            ))
            # Vertical line at forecast start
            fig.add_vline(
                x=str(history_df["ds"].iloc[-1]),
                line_dash="dash", line_color="rgba(255,255,255,0.3)",
                annotation_text="Forecast Start",
                annotation_font_color="#94A3B8",
            )
            fig.update_layout(
                title=f"Demand Forecast — {forecast_name}",
                xaxis_title="Period", yaxis_title="FTEs Required",
                hovermode="x unified",
            )
            fig = _fig_dark(fig)
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": True})

        with tabs[1]:
            display_df = forecast_df.copy()
            display_df["ds"] = display_df["ds"].astype(str)
            display_df.columns = ["Period", "Forecast (FTE)", "Lower Bound", "Upper Bound"]
            display_df = display_df.round(1)
            st.dataframe(
                display_df.style
                .background_gradient(subset=["Forecast (FTE)"], cmap="Blues")
                .format("{:.1f}", subset=["Forecast (FTE)", "Lower Bound", "Upper Bound"]),
                use_container_width=True,
            )
            # Export
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine="xlsxwriter") as writer:
                display_df.to_excel(writer, sheet_name="Forecast", index=False)
            st.download_button(
                "📥 Download Forecast Excel",
                data=buf.getvalue(),
                file_name=f"tdfinsup_forecast_{pd.Timestamp.now().strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

        with tabs[2]:
            fi = result.get("feature_importance")
            if fi is not None and not fi.empty:
                fig_fi = px.bar(
                    fi.head(15), x="importance", y="feature",
                    orientation="h", color="importance",
                    color_continuous_scale="Blues",
                    title="Top 15 Feature Importances",
                )
                fig_fi = _fig_dark(fig_fi)
                st.plotly_chart(fig_fi, use_container_width=True, config={"displayModeBar": False})
            else:
                st.info(f"Feature importance is not available for the {result['algorithm']} algorithm.")

        with tabs[3]:
            th = result.get("training_history")
            if th is not None and not th.empty:
                fig_th = go.Figure()
                fig_th.add_trace(go.Scatter(x=th["epoch"], y=th["loss"], name="Train Loss", line=dict(color="#60A5FA")))
                if "val_loss" in th.columns and th["val_loss"].notna().any():
                    fig_th.add_trace(go.Scatter(x=th["epoch"], y=th["val_loss"], name="Val Loss", line=dict(color="#F87171")))
                fig_th.update_layout(title="Training Loss History", xaxis_title="Epoch", yaxis_title="Loss")
                fig_th = _fig_dark(fig_th)
                st.plotly_chart(fig_th, use_container_width=True, config={"displayModeBar": False})
            else:
                st.info("Training history available for LSTM models only.")

        # ── Model params ──────────────────────────────────────────────────
        with st.expander("🔧 Model Parameters"):
            st.json(result.get("model_params", {}))
