"""
TDFINSUP — Admin Panel
Organisation management, user management, source system integrations.
"""

from __future__ import annotations
import json
import pandas as pd
import streamlit as st

from app.auth.auth_manager import get_session_user, login_required, AuthManager
from app.ui.styles import inject_styles, hero_banner, section_header, status_badge
from app.admin.org_management import OrgManager
from app.admin.source_systems import SourceSystemManager
from config import ROLES, SOURCE_SYSTEMS


def render_admin_panel() -> None:
    inject_styles()
    login_required("org:read")
    user = get_session_user()

    hero_banner(
        "Administration Panel",
        "Manage organisations, users, integrations and system configuration",
        "⚙️",
    )

    is_super = user["role"] == "super_admin"
    tabs = st.tabs(["🏢 Organisations", "👥 Users", "🔗 Source Systems", "📋 Audit Logs"])

    # ─────────────────────────────────────────────────────────────────────
    # TAB 1: Organisations
    # ─────────────────────────────────────────────────────────────────────
    with tabs[0]:
        col_l, col_r = st.columns([3, 1])
        with col_r:
            if is_super:
                with st.expander("➕ Onboard New Organisation"):
                    org_name   = st.text_input("Organisation Name *")
                    industry   = st.text_input("Industry")
                    country    = st.text_input("Country")
                    plan_type  = st.selectbox("Plan", ["starter", "standard", "professional", "enterprise"])
                    max_users  = st.number_input("Max Users", 10, 10000, 50)
                    if st.button("Create Organisation", type="primary", use_container_width=True):
                        if org_name:
                            mgr = OrgManager()
                            org = mgr.create_org(org_name, industry, country, plan_type=plan_type,
                                                  max_users=int(max_users), created_by=user["user_id"])
                            st.success(f"✅ Organisation '{org_name}' created! ID: `{org['org_id']}`")
                            st.rerun()
                        else:
                            st.error("Organisation name is required.")

        with col_l:
            section_header("Registered Organisations", "🏢")
            try:
                mgr = OrgManager()
                orgs_df = mgr.list_orgs()
                if orgs_df.empty:
                    st.info("No organisations found. Create the first one →")
                else:
                    orgs_df["Status"] = orgs_df["is_active"].map({True: "🟢 Active", False: "🔴 Inactive"})
                    orgs_df["created_at"] = pd.to_datetime(orgs_df["created_at"]).dt.strftime("%Y-%m-%d")
                    display_cols = ["org_name", "industry", "country", "plan_type", "max_users", "Status", "created_at"]
                    st.dataframe(
                        orgs_df[[c for c in display_cols if c in orgs_df.columns]],
                        use_container_width=True, height=350,
                    )
                    # Select org to manage
                    if is_super and not orgs_df.empty:
                        selected_org = st.selectbox("Select Org to Manage", orgs_df["org_id"].tolist(),
                                                     format_func=lambda x: orgs_df[orgs_df["org_id"]==x]["org_name"].iloc[0])
                        act_col1, act_col2 = st.columns(2)
                        with act_col1:
                            if st.button("🟢 Activate", use_container_width=True):
                                mgr.toggle_org_active(selected_org, True); st.rerun()
                        with act_col2:
                            if st.button("🔴 Deactivate", use_container_width=True):
                                mgr.toggle_org_active(selected_org, False); st.rerun()
            except Exception as exc:
                st.warning(f"Could not load organisations (BigQuery not connected): {exc}")
                _demo_org_table()

    # ─────────────────────────────────────────────────────────────────────
    # TAB 2: Users
    # ─────────────────────────────────────────────────────────────────────
    with tabs[1]:
        col_u_l, col_u_r = st.columns([3, 1])
        with col_u_r:
            with st.expander("➕ Add New User"):
                new_email    = st.text_input("Email *", key="nu_email")
                new_name     = st.text_input("Full Name *", key="nu_name")
                new_role     = st.selectbox("Role", list(ROLES.keys()),
                                             format_func=lambda r: f"{ROLES[r]['icon']} {ROLES[r]['label']}")
                new_password = st.text_input("Temporary Password *", type="password", key="nu_pw")
                new_org_id   = st.text_input("Org ID", value=user["org_id"], key="nu_org",
                                              disabled=not is_super)
                if st.button("Create User", type="primary", use_container_width=True):
                    if new_email and new_name and new_password:
                        auth = AuthManager()
                        try:
                            created = auth.create_user(
                                org_id=new_org_id, email=new_email, full_name=new_name,
                                role=new_role, password=new_password, created_by=user["user_id"],
                            )
                            st.success(f"✅ User '{new_name}' created with role {new_role}.")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Error: {exc}")
                    else:
                        st.error("Email, name and password are required.")

        with col_u_l:
            section_header("User Management", "👥")
            try:
                auth = AuthManager()
                users_df = auth.list_users(user["org_id"])
                if users_df.empty:
                    st.info("No users found. Add the first user →")
                else:
                    users_df["Role"] = users_df["role"].map(lambda r: f"{ROLES.get(r,{}).get('icon','')} {ROLES.get(r,{}).get('label', r)}")
                    users_df["Status"] = users_df["is_active"].map({True: "🟢 Active", False: "🔴 Inactive"})
                    display = ["email", "full_name", "Role", "Status", "last_login"]
                    st.dataframe(users_df[[c for c in display if c in users_df.columns]], use_container_width=True, height=350)

                    # User actions
                    section_header("User Actions", "🔧")
                    sel_user = st.selectbox("Select User", users_df["user_id"].tolist(),
                                             format_func=lambda x: users_df[users_df["user_id"]==x]["email"].iloc[0])
                    act1, act2, act3 = st.columns(3)
                    with act1:
                        new_r = st.selectbox("Change Role To", list(ROLES.keys()),
                                              format_func=lambda r: ROLES[r]["label"], key="change_role")
                        if st.button("✏️ Update Role", use_container_width=True):
                            auth.update_user_role(sel_user, new_r)
                            st.success("Role updated."); st.rerun()
                    with act2:
                        if st.button("🟢 Activate User", use_container_width=True):
                            auth.toggle_user_active(sel_user, True); st.rerun()
                    with act3:
                        if st.button("🔴 Deactivate User", use_container_width=True):
                            auth.toggle_user_active(sel_user, False); st.rerun()

                    # Password reset
                    with st.expander("🔑 Reset Password"):
                        new_pw = st.text_input("New Password", type="password", key="reset_pw")
                        if st.button("Reset Password", type="primary"):
                            if new_pw and len(new_pw) >= 8:
                                auth.reset_password(sel_user, new_pw)
                                st.success("Password reset successfully.")
                            else:
                                st.error("Password must be at least 8 characters.")

            except Exception as exc:
                st.warning(f"Could not load users (BigQuery not connected): {exc}")
                _demo_user_table()

    # ─────────────────────────────────────────────────────────────────────
    # TAB 3: Source Systems
    # ─────────────────────────────────────────────────────────────────────
    with tabs[2]:
        col_s_l, col_s_r = st.columns([3, 1])
        with col_s_r:
            with st.expander("➕ Add Source System"):
                sys_name = st.text_input("Connection Name *")
                sys_type = st.selectbox(
                    "System Type",
                    list(SOURCE_SYSTEMS.keys()),
                    format_func=lambda k: f"{SOURCE_SYSTEMS[k]['icon']} {SOURCE_SYSTEMS[k]['label']}",
                )
                inc_key  = st.text_input("Incremental Key Column", value="updated_at",
                                          help="Timestamp field used for incremental loads")
                sync_freq = st.selectbox("Sync Frequency", ["hourly", "daily", "weekly", "manual"])
                st.markdown("**Connection Config (JSON)**")
                config_json = st.text_area("Connection JSON", value='{"host":"","database":"","username":"","password":""}', height=120)

                if st.button("Test Connection", use_container_width=True):
                    try:
                        cfg_dict = json.loads(config_json)
                        sm = SourceSystemManager()
                        result = sm.test_connection(sys_type, cfg_dict)
                        if result["success"]:
                            st.success(f"✅ {result['message']}")
                        else:
                            st.error(f"❌ {result['message']}")
                    except json.JSONDecodeError:
                        st.error("Invalid JSON config.")

                if st.button("Register Source System", type="primary", use_container_width=True):
                    if sys_name:
                        try:
                            cfg_dict = json.loads(config_json)
                            sm = SourceSystemManager()
                            sm.register_system(
                                org_id=user["org_id"], system_name=sys_name,
                                system_type=sys_type, connection_config=cfg_dict,
                                sync_frequency=sync_freq, incremental_key=inc_key,
                                created_by=user["user_id"],
                            )
                            st.success(f"✅ Source system '{sys_name}' registered!")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Error: {exc}")
                    else:
                        st.error("Connection name is required.")

        with col_s_l:
            section_header("Registered Source Systems", "🔗")
            try:
                sm = SourceSystemManager()
                systems_df = sm.list_systems(user["org_id"])
                if systems_df.empty:
                    st.info("No source systems registered. Add one →")
                else:
                    systems_df["Type"] = systems_df["system_type"].map(
                        lambda k: f"{SOURCE_SYSTEMS.get(k,{}).get('icon','🔌')} {SOURCE_SYSTEMS.get(k,{}).get('label', k)}"
                    )
                    systems_df["Sync Status"] = systems_df["last_sync_status"].map({
                        "success": "🟢 Success", "error": "🔴 Error", "pending": "🟡 Pending",
                        "success_no_change": "🟢 No Change",
                    })
                    display_cols = ["system_name", "Type", "sync_frequency", "Sync Status",
                                    "last_sync_at", "total_records_loaded", "incremental_key"]
                    st.dataframe(systems_df[[c for c in display_cols if c in systems_df.columns]],
                                 use_container_width=True, height=300)

                    # Manual sync
                    section_header("Manual Data Sync", "🔄")
                    sel_sys = st.selectbox("Select System", systems_df["system_id"].tolist(),
                                           format_func=lambda x: systems_df[systems_df["system_id"]==x]["system_name"].iloc[0])
                    if st.button("▶️ Run Incremental Load Now", type="primary", use_container_width=True):
                        with st.spinner("Running incremental load..."):
                            import numpy as np
                            from datetime import datetime, timezone
                            # Demo: generate sample source data
                            n = 50
                            demo_data = pd.DataFrame({
                                "employee_id":     [f"EMP{i:05d}" for i in range(n)],
                                "full_name":       [f"Employee {i}" for i in range(n)],
                                "job_family":      np.random.choice(["Engineering", "Sales", "HR"], n),
                                "job_level":       np.random.choice(["L3","L4","L5"], n),
                                "department":      np.random.choice(["Tech","Commercial"], n),
                                "location":        np.random.choice(["NY","London"], n),
                                "tenure_months":   np.random.randint(1, 120, n),
                                "employment_type": ["Full-Time"] * n,
                                "status":          ["Active"] * n,
                                "performance_rating": np.random.uniform(2, 5, n).round(1),
                                "flight_risk_score":  np.random.uniform(0, 1, n).round(3),
                                "salary_band":     np.random.choice(["B2","B3","B4"], n),
                                "as_of_date":      [datetime.now().date()] * n,
                                "updated_at":      [datetime.now(timezone.utc)] * n,
                            })
                            log = sm.run_incremental_load(sel_sys, user["org_id"], demo_data)
                            if log["status"] == "success":
                                st.success(f"✅ Loaded {log['records_inserted']} records in {log['duration_seconds']:.1f}s")
                            else:
                                st.error(f"Load failed: {log.get('error_message')}")

                    # Ingestion logs
                    section_header("Ingestion History", "📋")
                    logs_df = sm.get_ingestion_logs(user["org_id"], sel_sys, limit=20)
                    if not logs_df.empty:
                        st.dataframe(logs_df, use_container_width=True, height=200)

            except Exception as exc:
                st.warning(f"Could not load source systems: {exc}")
                _demo_source_systems()

    # ─────────────────────────────────────────────────────────────────────
    # TAB 4: Audit Logs
    # ─────────────────────────────────────────────────────────────────────
    with tabs[3]:
        section_header("Security & Audit Logs", "🔒")
        try:
            from app.database.bigquery_client import get_bq_client
            from config import get_settings
            c = get_settings()
            bq = get_bq_client()
            sql = f"""
            SELECT audit_id, user_id, action, resource_type, status, timestamp, ip_address
            FROM `{c.GCP_PROJECT_ID}.{c.BQ_DATASET_AUDIT}.audit_logs`
            WHERE org_id = @oid
            ORDER BY timestamp DESC LIMIT 100
            """
            audit_df = bq.query_to_df(sql, {"oid": user["org_id"]})
            if not audit_df.empty:
                st.dataframe(audit_df, use_container_width=True, height=400)
            else:
                st.info("No audit logs found yet.")
        except Exception:
            _demo_audit_logs()


# ─────────────────────────────────────────────────────────────────────────────
# Demo fallbacks (when BigQuery is not connected)
# ─────────────────────────────────────────────────────────────────────────────
def _demo_org_table() -> None:
    demo = pd.DataFrame([
        {"Organisation": "Acme Corp", "Industry": "Technology", "Country": "USA", "Plan": "Enterprise", "Users": 250, "Status": "🟢 Active"},
        {"Organisation": "GlobalTech", "Industry": "Finance", "Country": "UK",  "Plan": "Professional", "Users": 80,  "Status": "🟢 Active"},
    ])
    st.dataframe(demo, use_container_width=True)

def _demo_user_table() -> None:
    demo = pd.DataFrame([
        {"Email": "admin@acme.com",   "Name": "Alice Admin",   "Role": "👑 Super Admin",  "Status": "🟢 Active"},
        {"Email": "analyst@acme.com", "Name": "Bob Analyst",   "Role": "📊 Analyst",       "Status": "🟢 Active"},
        {"Email": "viewer@acme.com",  "Name": "Carol Viewer",  "Role": "👁️ Viewer",         "Status": "🟢 Active"},
    ])
    st.dataframe(demo, use_container_width=True)

def _demo_source_systems() -> None:
    demo = pd.DataFrame([
        {"System": "Workday HCM",    "Type": "🟡 API",      "Freq": "Daily",  "Status": "🟢 Success", "Records": 12000},
        {"System": "BigQuery DW",    "Type": "🔷 Database", "Freq": "Hourly", "Status": "🟢 Success", "Records": 89000},
        {"System": "Greenhouse ATS", "Type": "🌿 API",      "Freq": "Daily",  "Status": "🟡 Pending", "Records": 3200},
    ])
    st.dataframe(demo, use_container_width=True)

def _demo_audit_logs() -> None:
    demo = pd.DataFrame([
        {"Action": "user.login",    "User": "admin@acme.com", "Status": "success", "Time": "2025-05-11 09:00"},
        {"Action": "forecast.run",  "User": "analyst@acme.com","Status": "success", "Time": "2025-05-11 09:15"},
        {"Action": "export.excel",  "User": "analyst@acme.com","Status": "success", "Time": "2025-05-11 09:20"},
    ])
    st.dataframe(demo, use_container_width=True)
