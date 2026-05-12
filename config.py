"""
TDFINSUP — Central Configuration Module
Loads all settings from environment / .env file with validation.
"""

from __future__ import annotations
import os
from functools import lru_cache
from pathlib import Path
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings

BASE_DIR = Path(__file__).parent


class Settings(BaseSettings):
    # ── App ──────────────────────────────────────────────
    APP_NAME: str = "TDFINSUP"
    APP_ENV: str = "development"
    APP_PORT: int = 8501
    APP_SECRET_KEY: str = "change_me_in_production"
    APP_DEBUG: bool = False
    APP_VERSION: str = "1.0.0"

    # ── Security / JWT ───────────────────────────────────
    JWT_SECRET_KEY: str = "change_me_in_production_jwt"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # ── Default Super Admin ──────────────────────────────
    SUPER_ADMIN_EMAIL: str = "admin@tdfinsup.com"
    SUPER_ADMIN_PASSWORD: str = "Admin@TDFINSUP123!"

    # ── GCP ──────────────────────────────────────────────
    GCP_PROJECT_ID: str = "your-gcp-project"
    GCP_REGION: str = "us-central1"
    GOOGLE_APPLICATION_CREDENTIALS: str = ""

    # ── BigQuery ─────────────────────────────────────────
    BQ_DATASET_TDFINSUP: str = "tdfinsup_core"
    BQ_DATASET_FORECAST: str = "tdfinsup_forecasts"
    BQ_DATASET_SUPPLY: str = "tdfinsup_supply"
    BQ_DATASET_AUDIT: str = "tdfinsup_audit"
    BQ_LOCATION: str = "US"

    # ── GCS ──────────────────────────────────────────────
    GCS_BUCKET_UPLOADS: str = "tdfinsup-uploads"
    GCS_BUCKET_EXPORTS: str = "tdfinsup-exports"
    GCS_BUCKET_MODELS: str = "tdfinsup-ml-models"

    # ── Anthropic ────────────────────────────────────────
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-sonnet-4-6"
    ANTHROPIC_MAX_TOKENS: int = 8192

    # ── Redis / Celery ───────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    # ── Feature Flags ────────────────────────────────────
    ENABLE_SELF_LEARNING: bool = True
    ENABLE_AUTO_RETRAIN: bool = True
    ENABLE_EXPLAINABILITY: bool = True
    RETRAIN_SCHEDULE_CRON: str = "0 2 * * 0"

    # ── Paths ────────────────────────────────────────────
    DATA_DIR: Path = BASE_DIR / "data"
    UPLOADS_DIR: Path = BASE_DIR / "data" / "uploads"
    EXPORTS_DIR: Path = BASE_DIR / "data" / "exports"
    MODELS_DIR: Path = BASE_DIR / "data" / "models"

    @field_validator("APP_ENV")
    @classmethod
    def validate_env(cls, v: str) -> str:
        allowed = {"development", "staging", "production"}
        if v not in allowed:
            raise ValueError(f"APP_ENV must be one of {allowed}")
        return v

    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    def is_development(self) -> bool:
        return self.APP_ENV == "development"

    def ensure_dirs(self) -> None:
        """Create local data directories if they don't exist."""
        for path in [self.DATA_DIR, self.UPLOADS_DIR, self.EXPORTS_DIR, self.MODELS_DIR]:
            path.mkdir(parents=True, exist_ok=True)

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = True
        extra = "ignore"


# ── Role definitions ──────────────────────────────────────────────────────────
ROLES = {
    "super_admin": {
        "label": "Super Admin",
        "permissions": ["*"],
        "description": "Full platform access — manages all organisations",
        "color": "#FF4B4B",
        "icon": "👑",
    },
    "org_admin": {
        "label": "Org Admin",
        "permissions": [
            "org:read", "org:write",
            "user:read", "user:write",
            "forecast:read", "forecast:write",
            "supply:read", "supply:write",
            "integration:read", "integration:write",
            "chat:read",
            "report:read", "report:write",
        ],
        "description": "Admin within their organisation",
        "color": "#FF8C00",
        "icon": "🔑",
    },
    "analyst": {
        "label": "Analyst",
        "permissions": [
            "forecast:read", "forecast:write",
            "supply:read", "supply:write",
            "chat:read",
            "report:read", "report:write",
        ],
        "description": "Can run forecasts, supply analysis and export reports",
        "color": "#1E90FF",
        "icon": "📊",
    },
    "viewer": {
        "label": "Viewer",
        "permissions": [
            "forecast:read",
            "supply:read",
            "chat:read",
            "report:read",
        ],
        "description": "Read-only access to dashboards and reports",
        "color": "#32CD32",
        "icon": "👁️",
    },
}

# ── Forecast algorithm catalogue ─────────────────────────────────────────────
FORECAST_ALGORITHMS = {
    "prophet":   {"label": "Facebook Prophet",     "icon": "🔮", "best_for": "seasonality + holidays"},
    "arima":     {"label": "ARIMA",                "icon": "📈", "best_for": "stationary time series"},
    "sarima":    {"label": "SARIMA",               "icon": "🌊", "best_for": "seasonal ARIMA"},
    "xgboost":   {"label": "XGBoost",              "icon": "⚡", "best_for": "tabular + feature-rich"},
    "lightgbm":  {"label": "LightGBM",             "icon": "💡", "best_for": "large datasets, fast"},
    "lstm":      {"label": "LSTM Neural Network",  "icon": "🧠", "best_for": "complex long-range patterns"},
    "ensemble":  {"label": "Ensemble (Weighted)",  "icon": "🏆", "best_for": "highest accuracy"},
    "auto":      {"label": "AutoML Select",        "icon": "🤖", "best_for": "automatic best-fit"},
}

# ── Demand reason categories ──────────────────────────────────────────────────
DEMAND_REASONS = [
    "Attrition / Turnover",
    "Business Growth",
    "New Project / Program",
    "Skill Gap / Upskilling",
    "Retirement / Succession",
    "Restructuring / Reorganisation",
    "Regulatory / Compliance",
    "Seasonal Demand",
    "Contractor to FTE Conversion",
    "M&A / Expansion",
    "Other",
]

# ── Source system connectors ──────────────────────────────────────────────────
SOURCE_SYSTEMS = {
    "workday":        {"label": "Workday HCM",          "icon": "🟡", "type": "api"},
    "sap_sf":         {"label": "SAP SuccessFactors",   "icon": "🔵", "type": "api"},
    "oracle_hcm":     {"label": "Oracle HCM Cloud",     "icon": "🔴", "type": "api"},
    "servicenow":     {"label": "ServiceNow",           "icon": "⚙️",  "type": "api"},
    "bamboohr":       {"label": "BambooHR",             "icon": "🎋", "type": "api"},
    "adp":            {"label": "ADP Workforce Now",    "icon": "🏢", "type": "api"},
    "greenhouse":     {"label": "Greenhouse ATS",       "icon": "🌿", "type": "api"},
    "lever":          {"label": "Lever ATS",            "icon": "🔧", "type": "api"},
    "bigquery":       {"label": "Google BigQuery",      "icon": "🔷", "type": "database"},
    "postgresql":     {"label": "PostgreSQL",           "icon": "🐘", "type": "database"},
    "mysql":          {"label": "MySQL / MariaDB",      "icon": "🐬", "type": "database"},
    "mssql":          {"label": "SQL Server",           "icon": "🪟", "type": "database"},
    "snowflake":      {"label": "Snowflake",            "icon": "❄️",  "type": "database"},
    "csv_upload":     {"label": "CSV / Excel Upload",   "icon": "📄", "type": "file"},
    "rest_generic":   {"label": "Generic REST API",     "icon": "🌐", "type": "api"},
}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    settings = Settings()
    settings.ensure_dirs()
    return settings
