"""
TDFINSUP — Authentication & Security Engine
JWT tokens, RBAC, password hashing, session management.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import pandas as pd
from jose import JWTError, jwt
from loguru import logger
from passlib.context import CryptContext

from config import get_settings, ROLES

cfg = get_settings()

# ── Password hashing ─────────────────────────────────────────────────────────
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(plain: str) -> str:
    return pwd_context.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


# ── JWT tokens ───────────────────────────────────────────────────────────────
def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    payload = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=cfg.JWT_ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload.update({"exp": expire, "iat": datetime.now(timezone.utc), "type": "access"})
    return jwt.encode(payload, cfg.JWT_SECRET_KEY, algorithm=cfg.JWT_ALGORITHM)


def create_refresh_token(data: Dict[str, Any]) -> str:
    payload = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(days=cfg.JWT_REFRESH_TOKEN_EXPIRE_DAYS)
    payload.update({"exp": expire, "iat": datetime.now(timezone.utc), "type": "refresh"})
    return jwt.encode(payload, cfg.JWT_SECRET_KEY, algorithm=cfg.JWT_ALGORITHM)


def decode_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        return jwt.decode(token, cfg.JWT_SECRET_KEY, algorithms=[cfg.JWT_ALGORITHM])
    except JWTError as exc:
        logger.warning(f"JWT decode failed: {exc}")
        return None


# ── Permission check ─────────────────────────────────────────────────────────
def has_permission(role: str, permission: str) -> bool:
    """Return True if role has the given permission."""
    perms = ROLES.get(role, {}).get("permissions", [])
    return "*" in perms or permission in perms


def require_permission(session_user: Dict, permission: str) -> bool:
    """Streamlit-friendly permission gate — returns bool."""
    return has_permission(session_user.get("role", "viewer"), permission)


# ── User management (BigQuery-backed) ───────────────────────────────────────
class AuthManager:
    def __init__(self) -> None:
        from app.database.bigquery_client import get_bq_client
        self.bq = get_bq_client()

    # ── Authenticate ─────────────────────────────────────────────────────
    def authenticate(self, email: str, password: str) -> Optional[Dict[str, Any]]:
        """Verify credentials and return user dict or None."""
        from config import get_settings
        c = get_settings()
        sql = f"""
        SELECT user_id, org_id, email, full_name, role,
               hashed_password, is_active, preferences_json
        FROM `{c.GCP_PROJECT_ID}.{c.BQ_DATASET_TDFINSUP}.users`
        WHERE LOWER(email) = LOWER(@email)
        LIMIT 1
        """
        try:
            df = self.bq.query_to_df(sql, {"email": email})
            if df.empty:
                return None
            row = df.iloc[0].to_dict()
            if not row.get("is_active"):
                return None
            if not verify_password(password, row["hashed_password"]):
                return None
            # Update last_login
            self._update_last_login(row["user_id"])
            return {
                "user_id":   row["user_id"],
                "org_id":    row["org_id"],
                "email":     row["email"],
                "full_name": row["full_name"],
                "role":      row["role"],
                "prefs":     json.loads(row.get("preferences_json") or "{}"),
            }
        except Exception as exc:
            logger.error(f"Authentication error: {exc}")
            return None

    def _update_last_login(self, user_id: str) -> None:
        try:
            from google.cloud import bigquery as bq
            c = cfg
            sql = f"""
            UPDATE `{c.GCP_PROJECT_ID}.{c.BQ_DATASET_TDFINSUP}.users`
            SET last_login = CURRENT_TIMESTAMP()
            WHERE user_id = @uid
            """
            job_config = bq.QueryJobConfig(
                query_parameters=[bq.ScalarQueryParameter("uid", "STRING", user_id)]
            )
            self.bq.client.query(sql, job_config=job_config).result()
        except Exception:
            pass

    # ── Create user ───────────────────────────────────────────────────────
    def create_user(
        self,
        org_id: str,
        email: str,
        full_name: str,
        role: str,
        password: str,
        created_by: str = "",
    ) -> Dict[str, Any]:
        user_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        row = {
            "user_id":           user_id,
            "org_id":            org_id,
            "email":             email.lower().strip(),
            "full_name":         full_name.strip(),
            "role":              role,
            "hashed_password":   hash_password(password),
            "is_active":         True,
            "last_login":        None,
            "created_at":        now,
            "updated_at":        now,
            "created_by":        created_by,
            "preferences_json":  "{}",
            "mfa_enabled":       False,
            "password_changed_at": now,
        }
        self.bq.insert_rows(cfg.BQ_DATASET_TDFINSUP, "users", [row])
        logger.info(f"Created user: {email} ({role}) in org {org_id}")
        return {"user_id": user_id, "email": email, "role": role}

    # ── List users ────────────────────────────────────────────────────────
    def list_users(self, org_id: str) -> pd.DataFrame:
        sql = f"""
        SELECT user_id, email, full_name, role, is_active, last_login, created_at
        FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.users`
        WHERE org_id = @org_id
        ORDER BY created_at DESC
        """
        return self.bq.query_to_df(sql, {"org_id": org_id})

    # ── Toggle user active ────────────────────────────────────────────────
    def toggle_user_active(self, user_id: str, active: bool) -> None:
        from google.cloud import bigquery as bq
        sql = f"""
        UPDATE `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.users`
        SET is_active = @active, updated_at = CURRENT_TIMESTAMP()
        WHERE user_id = @uid
        """
        job_config = bq.QueryJobConfig(
            query_parameters=[
                bq.ScalarQueryParameter("active", "BOOL", active),
                bq.ScalarQueryParameter("uid", "STRING", user_id),
            ]
        )
        self.bq.client.query(sql, job_config=job_config).result()

    # ── Update role ───────────────────────────────────────────────────────
    def update_user_role(self, user_id: str, new_role: str) -> None:
        from google.cloud import bigquery as bq
        sql = f"""
        UPDATE `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.users`
        SET role = @role, updated_at = CURRENT_TIMESTAMP()
        WHERE user_id = @uid
        """
        job_config = bq.QueryJobConfig(
            query_parameters=[
                bq.ScalarQueryParameter("role", "STRING", new_role),
                bq.ScalarQueryParameter("uid", "STRING", user_id),
            ]
        )
        self.bq.client.query(sql, job_config=job_config).result()

    # ── Reset password ────────────────────────────────────────────────────
    def reset_password(self, user_id: str, new_password: str) -> None:
        from google.cloud import bigquery as bq
        sql = f"""
        UPDATE `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.users`
        SET hashed_password = @hp, password_changed_at = CURRENT_TIMESTAMP(),
            updated_at = CURRENT_TIMESTAMP()
        WHERE user_id = @uid
        """
        job_config = bq.QueryJobConfig(
            query_parameters=[
                bq.ScalarQueryParameter("hp", "STRING", hash_password(new_password)),
                bq.ScalarQueryParameter("uid", "STRING", user_id),
            ]
        )
        self.bq.client.query(sql, job_config=job_config).result()

    # ── Bootstrap super admin ─────────────────────────────────────────────
    def bootstrap_super_admin(self) -> None:
        """Create super-admin org and user on first run if not present."""
        try:
            # Check if super admin exists
            sql = f"""
            SELECT user_id FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.users`
            WHERE role = 'super_admin' LIMIT 1
            """
            df = self.bq.query_to_df(sql)
            if not df.empty:
                return

            # Create system org
            from app.admin.org_management import OrgManager
            org_mgr = OrgManager()
            org = org_mgr.create_org(
                org_name="TDFINSUP System",
                industry="Platform",
                country="Global",
                plan_type="enterprise",
                created_by="system",
            )
            # Create super admin user
            self.create_user(
                org_id=org["org_id"],
                email=cfg.SUPER_ADMIN_EMAIL,
                full_name="Super Administrator",
                role="super_admin",
                password=cfg.SUPER_ADMIN_PASSWORD,
                created_by="system",
            )
            logger.success(f"Super admin bootstrapped: {cfg.SUPER_ADMIN_EMAIL}")
        except Exception as exc:
            logger.error(f"Bootstrap failed: {exc}")


# ── Streamlit session helpers ────────────────────────────────────────────────
def get_session_user() -> Optional[Dict[str, Any]]:
    """Return the current user from Streamlit session state."""
    import streamlit as st
    return st.session_state.get("user")


def set_session_user(user: Dict[str, Any]) -> None:
    import streamlit as st
    st.session_state["user"] = user
    st.session_state["access_token"] = create_access_token({
        "sub": user["user_id"],
        "email": user["email"],
        "role": user["role"],
        "org_id": user["org_id"],
    })


def clear_session() -> None:
    import streamlit as st
    for key in ["user", "access_token", "refresh_token", "chat_history"]:
        st.session_state.pop(key, None)


def login_required(permission: str = "") -> bool:
    """
    Streamlit guard. Returns True if user is logged in (and has permission).
    Renders a redirect message if not.
    """
    import streamlit as st
    user = get_session_user()
    if not user:
        st.warning("🔐 Please log in to access this page.")
        st.stop()
        return False
    if permission and not require_permission(user, permission):
        st.error(f"🚫 You don't have permission: `{permission}`")
        st.stop()
        return False
    return True
