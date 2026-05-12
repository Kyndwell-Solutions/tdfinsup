"""
TDFINSUP — Login Page
Secure JWT-based login with role display.
"""

import streamlit as st
from app.ui.styles import inject_styles, TDFINSUP_CSS
from app.auth.auth_manager import AuthManager, set_session_user
from config import ROLES


def render_login() -> None:
    inject_styles()
    st.markdown(TDFINSUP_CSS, unsafe_allow_html=True)

    col1, col2, col3 = st.columns([1, 1.2, 1])
    with col2:
        st.markdown("""
        <div class="login-card">
            <div class="login-logo">TDFINSUP</div>
            <div class="login-tagline">
                🧠 Talent Demand Forecast & Supply Planning<br>Intelligence Engine
            </div>
        </div>
        """, unsafe_allow_html=True)

        with st.container():
            st.markdown("### 🔐 Sign In")
            email = st.text_input("Email address", placeholder="you@company.com", key="login_email")
            password = st.text_input("Password", type="password", placeholder="••••••••", key="login_password")

            col_a, col_b = st.columns([1, 1])
            with col_a:
                remember = st.checkbox("Remember me", value=True)
            with col_b:
                st.markdown('<p style="text-align:right; color:#60A5FA; cursor:pointer; font-size:0.85rem;">Forgot password?</p>', unsafe_allow_html=True)

            login_btn = st.button("Sign In →", use_container_width=True, type="primary")

            if login_btn:
                if not email or not password:
                    st.error("Please enter email and password.")
                else:
                    with st.spinner("Authenticating..."):
                        auth = AuthManager()
                        user = auth.authenticate(email, password)
                    if user:
                        set_session_user(user)
                        role_info = ROLES.get(user["role"], {})
                        st.success(f"Welcome back, **{user['full_name']}** {role_info.get('icon', '')}!")
                        st.rerun()
                    else:
                        st.error("❌ Invalid credentials. Please try again.")

            st.markdown("---")
            st.markdown('<p style="text-align:center; color:#64748B; font-size:0.8rem;">TDFINSUP v1.0.0 &nbsp;|&nbsp; Powered by Anthropic Claude &amp; Google BigQuery<br>© 2025 TDFINSUP. Enterprise-grade Talent Intelligence.</p>', unsafe_allow_html=True)
