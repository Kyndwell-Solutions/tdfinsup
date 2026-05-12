"""
TDFINSUP — Main Application Entry Point
Run with: streamlit run app.py
"""

from __future__ import annotations

import sys
import os

# Ensure project root is on path
sys.path.insert(0, os.path.dirname(__file__))

import streamlit as st
from streamlit_option_menu import option_menu

from config import get_settings, ROLES
from app.auth.auth_manager import get_session_user, clear_session
from app.ui.styles import inject_styles


# ─────────────────────────────────────────────────────────────────────────────
# Page config — must be first Streamlit call
# ─────────────────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="TDFINSUP — Talent Intelligence Engine",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={
        "Get Help": "mailto:support@tdfinsup.com",
        "Report a bug": "mailto:support@tdfinsup.com",
        "About": "**TDFINSUP v1.0** — AI-powered Talent Demand Forecast & Supply Planning Intelligence Engine",
    },
)

cfg = get_settings()


# ─────────────────────────────────────────────────────────────────────────────
# Lazy page imports (avoid heavy imports at startup)
# ─────────────────────────────────────────────────────────────────────────────
def _load_page(name: str):
    if name == "Dashboard":
        from app.ui.pages.dashboard import render_dashboard
        return render_dashboard
    elif name == "Demand Forecast":
        from app.ui.pages.demand_forecast import render_demand_forecast
        return render_demand_forecast
    elif name == "Supply Planning":
        from app.ui.pages.supply_planning import render_supply_planning
        return render_supply_planning
    elif name == "AI Chat":
        from app.ui.pages.chat_interface import render_chat_interface
        return render_chat_interface
    elif name == "Admin":
        from app.ui.pages.admin_panel import render_admin_panel
        return render_admin_panel
    else:
        return None


# ─────────────────────────────────────────────────────────────────────────────
# Navigation definition (per role)
# ─────────────────────────────────────────────────────────────────────────────
ALL_PAGES = [
    {"name": "Dashboard",       "icon": "speedometer2",  "permission": None},
    {"name": "Demand Forecast", "icon": "graph-up-arrow","permission": "forecast:read"},
    {"name": "Supply Planning", "icon": "people-fill",   "permission": "supply:read"},
    {"name": "AI Chat",         "icon": "robot",         "permission": "chat:read"},
    {"name": "Admin",           "icon": "gear-fill",     "permission": "org:read"},
]


def _get_allowed_pages(role: str) -> list:
    from app.auth.auth_manager import has_permission
    return [p for p in ALL_PAGES if p["permission"] is None or has_permission(role, p["permission"])]


# ─────────────────────────────────────────────────────────────────────────────
# Sidebar
# ─────────────────────────────────────────────────────────────────────────────
def render_sidebar(user: dict, pages: list) -> str:
    with st.sidebar:
        # Brand
        st.markdown("""
        <div class="sidebar-brand">🧠 TDFINSUP</div>
        <div class="sidebar-version">Talent Intelligence Engine v1.0</div>
        """, unsafe_allow_html=True)

        # User card
        role_info = ROLES.get(user["role"], {})
        st.markdown(f"""
        <div class="sidebar-user-card">
          <div style="font-weight:600;color:#F1F5F9">{role_info.get('icon','👤')} {user['full_name']}</div>
          <div style="color:#94A3B8;font-size:0.8rem">{user['email']}</div>
          <div style="margin-top:0.3rem">
            <span style="background:{role_info.get('color','#2563EB')}22;
                         color:{role_info.get('color','#60A5FA')};
                         font-size:0.75rem;font-weight:600;
                         padding:0.15rem 0.5rem;border-radius:99px;">
              {role_info.get('label', user['role'])}
            </span>
          </div>
        </div>
        """, unsafe_allow_html=True)

        # Navigation
        page_names = [p["name"] for p in pages]
        page_icons = [p["icon"]  for p in pages]

        # Override if navigated programmatically
        default_idx = 0
        if "nav_page" in st.session_state:
            requested = st.session_state.pop("nav_page")
            if requested in page_names:
                default_idx = page_names.index(requested)

        selected = option_menu(
            menu_title=None,
            options=page_names,
            icons=page_icons,
            default_index=default_idx,
            styles={
                "container":        {"padding": "0", "background-color": "transparent"},
                "icon":             {"color": "#94A3B8", "font-size": "1rem"},
                "nav-link":         {
                    "font-size": "0.9rem", "color": "#CBD5E1",
                    "padding": "0.6rem 1rem", "border-radius": "10px",
                    "margin": "0.1rem 0",
                },
                "nav-link-selected":{"background-color": "rgba(37,99,235,0.25)", "color": "#60A5FA",
                                     "font-weight": "600"},
            },
        )

        st.markdown("---")

        # Quick stats
        st.markdown('<div style="color:#64748B;font-size:0.75rem;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:0.5rem;">Environment</div>', unsafe_allow_html=True)
        env_color = {"development": "#FCD34D", "staging": "#60A5FA", "production": "#34D399"}.get(cfg.APP_ENV, "#94A3B8")
        st.markdown(f'<div style="display:flex;align-items:center;gap:0.4rem;"><span class="status-dot active"></span><span style="color:#94A3B8;font-size:0.8rem;">{cfg.APP_ENV.capitalize()}</span></div>', unsafe_allow_html=True)
        st.markdown(f'<div style="color:#64748B;font-size:0.75rem;">GCP: {cfg.GCP_PROJECT_ID}</div>', unsafe_allow_html=True)
        st.markdown(f'<div style="color:#64748B;font-size:0.75rem;">AI: {cfg.ANTHROPIC_MODEL}</div>', unsafe_allow_html=True)

        st.markdown("---")

        if st.button("🚪 Sign Out", use_container_width=True):
            clear_session()
            st.rerun()

    return selected


# ─────────────────────────────────────────────────────────────────────────────
# Main router
# ─────────────────────────────────────────────────────────────────────────────
def main() -> None:
    inject_styles()

    user = get_session_user()

    # ── Login gate ────────────────────────────────────────────────────────
    if user is None:
        from app.ui.pages.login import render_login
        render_login()
        return

    # ── Main app ──────────────────────────────────────────────────────────
    pages = _get_allowed_pages(user["role"])
    selected_page = render_sidebar(user, pages)

    renderer = _load_page(selected_page)
    if renderer:
        renderer()
    else:
        st.error(f"Page '{selected_page}' not found.")


# ─────────────────────────────────────────────────────────────────────────────
# Bootstrap
# ─────────────────────────────────────────────────────────────────────────────
@st.cache_resource(show_spinner="Initialising TDFINSUP platform...")
def _bootstrap():
    """One-time platform initialisation: create BQ schema, super admin."""
    try:
        from app.database.bigquery_client import get_bq_client
        bq = get_bq_client()
        bq.initialise_schema()
        from app.auth.auth_manager import AuthManager
        auth = AuthManager()
        auth.bootstrap_super_admin()
    except Exception as exc:
        # Non-blocking — app works in demo mode without BigQuery
        import warnings
        warnings.warn(f"Bootstrap warning (BigQuery may not be configured): {exc}")


if __name__ == "__main__":
    _bootstrap()
    main()
