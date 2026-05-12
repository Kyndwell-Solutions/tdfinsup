"""
TDFINSUP — AI Chat Interface (TARA)
Agentic Claude-powered chat with dynamic visualisations and Excel export.
"""

from __future__ import annotations

import io
import json
import os
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import streamlit as st
from datetime import datetime

from app.auth.auth_manager import get_session_user, login_required
from app.ui.styles import inject_styles, hero_banner, section_header
from app.agents.chat_agent import TDFINSUPChatAgent
from config import get_settings

cfg = get_settings()


def _render_tool_call_badges(tool_calls: list) -> None:
    if not tool_calls:
        return
    badges = " ".join(
        f'<span class="tool-call-badge">⚡ {tc["tool"]}</span>'
        for tc in tool_calls
    )
    st.markdown(f'<div style="margin:0.4rem 0;">{badges}</div>', unsafe_allow_html=True)


def _render_dynamic_chart(tool_calls: list, org_id: str) -> None:
    """Render dynamic Plotly charts based on tool call results."""
    for tc in tool_calls:
        tool = tc.get("tool", "")
        output = tc.get("output", {})

        if tool == "run_demand_forecast" and "sample_periods" in output:
            periods = output.get("sample_periods", [])
            if periods:
                df = pd.DataFrame(periods)
                df["ds"] = df["ds"].astype(str)
                fig = go.Figure()
                fig.add_trace(go.Scatter(
                    x=df["ds"], y=df["yhat"],
                    mode="lines+markers", name="Forecast",
                    line=dict(color="#A78BFA", width=2.5),
                    marker=dict(size=8, symbol="diamond"),
                ))
                fig.add_trace(go.Scatter(
                    x=list(df["ds"]) + list(df["ds"][::-1]),
                    y=list(df["yhat_upper"]) + list(df["yhat_lower"][::-1]),
                    fill="toself", fillcolor="rgba(167,139,250,0.15)",
                    line=dict(color="rgba(0,0,0,0)"), name="80% CI",
                ))
                fig.update_layout(
                    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(15,23,42,0.4)",
                    font_color="#CBD5E1", title="📊 Demand Forecast Preview",
                    margin=dict(l=10, r=10, t=50, b=10),
                    height=300,
                )
                st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

        elif tool == "query_supply_data":
            by_dept = output.get("by_department") or output.get("by_job_family")
            if by_dept:
                df = pd.DataFrame(list(by_dept.items()), columns=["Category", "Count"])
                fig = px.bar(
                    df.sort_values("Count", ascending=True).tail(10),
                    x="Count", y="Category", orientation="h",
                    color="Count", color_continuous_scale="Blues",
                    title="📊 Supply Distribution",
                )
                fig.update_layout(
                    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(15,23,42,0.4)",
                    font_color="#CBD5E1", height=280,
                    margin=dict(l=10, r=10, t=50, b=10),
                )
                fig.update_coloraxes(showscale=False)
                st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

        elif tool == "compute_gap_analysis" and "sample_gaps" in output:
            gaps = output.get("sample_gaps", [])
            if gaps:
                df = pd.DataFrame(gaps)
                if "Gap" in df.columns and "Period" in df.columns:
                    fig = go.Figure()
                    fig.add_trace(go.Bar(
                        x=df["Period"], y=df["Gap"],
                        marker_color=["#F87171" if g > 0 else "#34D399" for g in df["Gap"]],
                        name="Gap (FTEs)",
                    ))
                    fig.update_layout(
                        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(15,23,42,0.4)",
                        font_color="#CBD5E1", title="📊 Demand-Supply Gap",
                        height=280, margin=dict(l=10, r=10, t=50, b=10),
                    )
                    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})


def render_chat_interface() -> None:
    inject_styles()
    login_required("chat:read")
    user = get_session_user()

    hero_banner(
        "TARA — Talent Analytics & Resource Advisor",
        "Your AI-powered Talent Intelligence Agent — ask anything about demand, supply, skills & strategy",
        "🤖",
    )

    # ── Initialise session state ──────────────────────────────────────────
    if "chat_messages"   not in st.session_state: st.session_state.chat_messages   = []
    if "chat_agent"      not in st.session_state: st.session_state.chat_agent      = None
    if "chat_session_id" not in st.session_state: st.session_state.chat_session_id = None

    # ── Sidebar: session controls ─────────────────────────────────────────
    with st.sidebar:
        st.markdown("---")
        st.markdown("### 🤖 TARA Controls")
        if st.button("🆕 New Conversation", use_container_width=True):
            st.session_state.chat_messages   = []
            st.session_state.chat_agent      = None
            st.session_state.chat_session_id = None
            st.rerun()

        st.markdown("**Available Tools:**")
        tools = ["🔮 Demand Forecasting", "📊 Supply Analysis", "📉 Gap Analysis",
                 "📥 Excel Export", "📈 KPI Summary", "🎓 Knowledge Base"]
        for t in tools:
            st.markdown(f"<small>• {t}</small>", unsafe_allow_html=True)

        st.markdown("---")
        st.markdown("**Model:**")
        st.markdown(f"<small>{cfg.ANTHROPIC_MODEL}</small>", unsafe_allow_html=True)

    # ── Create agent if not exists ────────────────────────────────────────
    if st.session_state.chat_agent is None:
        if not cfg.ANTHROPIC_API_KEY or cfg.ANTHROPIC_API_KEY == "":
            st.warning("⚠️ **Anthropic API key not configured.** Set `ANTHROPIC_API_KEY` in your `.env` file to enable TARA.")
            st.info("The chat interface is ready — just add your API key to activate the AI engine.")
            _demo_mode_ui(user)
            return
        st.session_state.chat_agent = TDFINSUPChatAgent(user["org_id"], user["user_id"])

    agent: TDFINSUPChatAgent = st.session_state.chat_agent

    # ── Suggested prompts (when no history) ──────────────────────────────
    if not st.session_state.chat_messages:
        section_header("Suggested Questions", "💡")
        suggested = agent.get_suggested_prompts()
        cols = st.columns(2)
        for i, prompt in enumerate(suggested):
            with cols[i % 2]:
                if st.button(prompt, key=f"suggest_{i}", use_container_width=True):
                    st.session_state.chat_messages.append({"role": "user", "content": prompt})
                    st.rerun()
        st.markdown("---")

    # ── Chat history display ──────────────────────────────────────────────
    chat_container = st.container()
    with chat_container:
        for msg_idx, msg in enumerate(st.session_state.chat_messages):
            if msg["role"] == "user":
                with st.chat_message("user", avatar="👤"):
                    st.markdown(msg["content"])
            else:
                with st.chat_message("assistant", avatar="🤖"):
                    st.markdown(msg["content"])
                    # Show tool calls
                    if msg.get("tool_calls"):
                        _render_tool_call_badges(msg["tool_calls"])
                        _render_dynamic_chart(msg["tool_calls"], user["org_id"])
                    # Download button for exports
                    if msg.get("export_path"):
                        export_path = msg["export_path"]
                        if os.path.exists(export_path):
                            with open(export_path, "rb") as f:
                                st.download_button(
                                    "📥 Download Excel Report",
                                    data=f.read(),
                                    file_name=os.path.basename(export_path),
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    key=f"dl_{msg_idx}",
                                )

    # ── Chat input ────────────────────────────────────────────────────────
    user_input = st.chat_input("Ask TARA anything about your talent data...")

    if user_input:
        # Add user message
        st.session_state.chat_messages.append({"role": "user", "content": user_input})

        # Display user message immediately
        with st.chat_message("user", avatar="👤"):
            st.markdown(user_input)

        # Get response
        with st.chat_message("assistant", avatar="🤖"):
            with st.spinner("🧠 TARA is analysing..."):
                history = [
                    m for m in st.session_state.chat_messages[:-1]
                    if m["role"] in ("user", "assistant")
                ]
                response = agent.chat(user_input, history)

            st.markdown(response["content"])

            if response.get("tool_calls"):
                _render_tool_call_badges(response["tool_calls"])
                _render_dynamic_chart(response["tool_calls"], user["org_id"])

            # Check for export
            export_path = None
            for tc in response.get("tool_calls", []):
                if tc["tool"] == "export_to_excel" and tc["output"].get("status") == "success":
                    export_path = tc["output"].get("filepath")

            if export_path and os.path.exists(export_path):
                with open(export_path, "rb") as f:
                    st.download_button(
                        "📥 Download Excel Report",
                        data=f.read(),
                        file_name=os.path.basename(export_path),
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key=f"dl_new_{len(st.session_state.chat_messages)}",
                    )

        # Save to history
        st.session_state.chat_messages.append({
            "role":       "assistant",
            "content":    response["content"],
            "tool_calls": response.get("tool_calls", []),
            "export_path":export_path,
        })

    # ── Export chat ───────────────────────────────────────────────────────
    if st.session_state.chat_messages:
        with st.expander("💾 Export Chat History"):
            chat_text = "\n\n".join(
                f"[{m['role'].upper()}]\n{m['content']}"
                for m in st.session_state.chat_messages
            )
            st.download_button(
                "📄 Download Chat as TXT",
                data=chat_text,
                file_name=f"tara_chat_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
                mime="text/plain",
            )


def _demo_mode_ui(user: dict) -> None:
    """Fallback UI when no API key is configured."""
    st.markdown("### 💬 Demo Mode")
    example_qs = [
        "What is our current talent supply headcount?",
        "Run a 12-month demand forecast for Software Engineering.",
        "What is the demand-supply gap and hiring recommendations?",
        "Export a full talent intelligence report to Excel.",
    ]
    for q in example_qs:
        st.markdown(f"- _{q}_")
    st.info("These questions will be fully answered once the Anthropic API key is configured.")
